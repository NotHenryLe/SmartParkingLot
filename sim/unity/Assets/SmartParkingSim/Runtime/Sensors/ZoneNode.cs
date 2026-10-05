using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// One zone camera node and its zones (zone-m-1 runs zones 1 and 2), run as
    /// hardware runs them (spec section 5.2). Each zone's polygons, thresholds,
    /// tick and N-of-M come from its retained spl/v1/zone/{id}/config (FR-5.2);
    /// until one with polygons arrives the node publishes nothing for that zone
    /// and warns once. Each bay runs through SlotFilter; a frame that fails its
    /// health check sends the zone's bays to UNKNOWN; ZoneSlots go out on change
    /// plus the keep-alive.
    /// </summary>
    public sealed class ZoneNode
    {
        public readonly string NodeId;
        public readonly IReadOnlyList<int> ZoneIds;

        private readonly Dictionary<int, CameraRig> _rigs;
        private readonly SimConfig _config;
        private readonly ISimBridge _bridge;
        private readonly Dictionary<int, Calibration> _zones = new Dictionary<int, Calibration>();
        private readonly Dictionary<int, ZoneConfig> _configs = new Dictionary<int, ZoneConfig>();
        private readonly HashSet<int> _warned = new HashSet<int>();
        private EmissionPolicy _policy;
        private bool _wasUp = true;

        private sealed class Calibration
        {
            public SlotIndexMap Map;
            public float TOccupied;
            public float TFree;
            public double TickS;
            public Dictionary<string, SlotFilter> Filters;
        }

        public ZoneNode(string nodeId, IEnumerable<CameraRig> rigs, SimConfig config, ISimBridge bridge)
        {
            NodeId = nodeId;
            _rigs = rigs.ToDictionary(r => r.ZoneId);
            ZoneIds = _rigs.Keys.OrderBy(id => id).ToList();
            _config = config;
            _bridge = bridge;
            _policy = new EmissionPolicy(config.keepAliveS);
        }

        public bool IsCalibrated(int zoneId) => _zones.ContainsKey(zoneId);

        public SlotIndexMap MapFor(int zoneId) => _zones.TryGetValue(zoneId, out Calibration zone) ? zone.Map : null;

        public double TickFor(int zoneId) => _zones.TryGetValue(zoneId, out Calibration zone) ? zone.TickS : _config.zoneTickS;

        /// <summary>A zone's config: rebuild its index map and filters.</summary>
        public void Apply(ZoneConfig config)
        {
            if (!_rigs.TryGetValue(config.zone_id, out CameraRig rig)) return;
            _configs[config.zone_id] = config;
            List<(string code, Vector2[] polygon)> bays = (config.slots ?? new List<SlotConfig>())
                .Where(s => s.is_active != false && s.polygon != null && s.polygon.Count >= 3)
                .OrderBy(s => s.slot_id, StringComparer.Ordinal)
                .Select(s => (code: s.slot_id,
                              polygon: s.polygon.Select(p => new Vector2((float)p[0], (float)p[1])).ToArray()))
                .ToList();
            if (bays.Count == 0)
            {
                _zones.Remove(config.zone_id);
                return;
            }
            bool hasNofM = config.n_of_m != null && config.n_of_m.Count == 2;
            int n = hasNofM ? config.n_of_m[0] : _config.confirmN;
            int m = hasNofM ? config.n_of_m[1] : _config.confirmM;
            _zones[config.zone_id] = new Calibration
            {
                Map = new SlotIndexMap(rig.Width, rig.Height, bays),
                TOccupied = (float)(config.t_occupied ?? _config.tOccupied),
                TFree = (float)(config.t_free ?? _config.tFree),
                TickS = config.tick_interval_s ?? _config.zoneTickS,
                Filters = bays.ToDictionary(b => b.code, b => new SlotFilter(n, m)),
            };
            _warned.Remove(config.zone_id);
            Debug.Log($"[sim] {NodeId}: zone {config.zone_id} calibrated with {bays.Count} polygons");
        }

        /// <summary>The reload_config node command (spec section 6.2): apply each zone's last config again.</summary>
        public void Reload()
        {
            foreach (ZoneConfig config in _configs.Values.ToList()) Apply(config);
        }

        /// <summary>One tick of a zone: each bay's fill ratio (null before calibration) and the frame's health.</summary>
        public void Report(int zoneId, float[] fills, bool frameHealthy, int inferenceMs, double now, DateTime ts)
        {
            if (!_zones.TryGetValue(zoneId, out Calibration zone) || fills == null)
            {
                if (_warned.Add(zoneId))
                {
                    Debug.LogWarning($"[sim] {NodeId}: no polygons for zone {zoneId} yet, so it publishes nothing; " +
                                     "push the calibration (python sim/unity/tools/push_calibration.py)");
                }
                return;
            }
            bool up = _bridge.IsNodeUp(NodeId);
            if (up && !_wasUp) _policy = new EmissionPolicy(_config.keepAliveS);
            _wasUp = up;
            var observations = new List<SlotObservation>();
            for (int bay = 0; bay < zone.Map.Codes.Count; bay++)
            {
                string code = zone.Map.Codes[bay];
                SlotFilter filter = zone.Filters[code];
                bool changed = frameHealthy
                    ? filter.Offer(SlotFilter.CandidateFromFillRatio(fills[bay], zone.TOccupied, zone.TFree))
                    : filter.ForceUnknown();
                if (!up) continue;
                if (filter.State == SlotState.Unknown && !changed) continue;
                if (!_policy.ShouldPublish(code, changed, now)) continue;
                observations.Add(new SlotObservation
                {
                    slot_id = code,
                    state = filter.State,
                    fill_ratio = frameHealthy ? Math.Round(fills[bay], 3) : (double?)null,
                    confidence = frameHealthy ? Confidence(fills[bay], zone) : (double?)null,
                });
            }
            if (observations.Count == 0) return;
            var message = new ZoneSlots
            {
                event_id = Uuid7.NewString(),
                node_id = NodeId,
                ts = ts,
                sim = true,
                inference_ms = inferenceMs,
                slots = observations,
            };
            _bridge.Publish(NodeId, MqttTopics.ZoneSlots(zoneId), message);
        }

        /// <summary>How far the fill sits from the dead band's middle, as a 0.50-0.99 confidence.</summary>
        private static double Confidence(float fill, Calibration zone) =>
            Math.Round(Mathf.Clamp(0.5f + Mathf.Abs(fill - (zone.TOccupied + zone.TFree) / 2f), 0.5f, 0.99f), 3);
    }
}
