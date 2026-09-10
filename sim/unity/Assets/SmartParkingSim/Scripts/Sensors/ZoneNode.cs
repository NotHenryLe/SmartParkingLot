using System.Collections;
using System.Collections.Generic;
using Newtonsoft.Json;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// The Raspberry Pi node that owns the zone cameras — doc 01 §4.6.
    ///
    /// The timer-driven slot-monitoring loop: every tick, grab a frame, check it
    /// is healthy, measure each polygon's fill ratio, run the hysteresis and
    /// N-of-M filter, publish what changed.
    ///
    /// Note what it does NOT do: it is not triggered by a car entering. Doc 01
    /// §4.1 item 3 is explicit that slot monitoring is an independent periodic
    /// loop which must also detect departures and must keep running when nobody
    /// has entered for an hour.
    /// </summary>
    public class ZoneNode : MonoBehaviour
    {
        public SimConfig config;
        public List<VirtualCamera> cameras = new();

        private SimBridge _bridge;
        private readonly Dictionary<string, SlotFilter> _filters = new();
        private readonly Dictionary<string, float> _lastPublished = new();
        private readonly Dictionary<string, float> _lastFillRatio = new();
        private readonly Dictionary<string, string> _lastState = new();

        private void Start()
        {
            config = SimConfig.Resolve(config);
            _bridge = SimBridge.Instance;

            foreach (var slot in LotLayout.AllSlots(config))
            {
                _filters[slot.Code] = new SlotFilter(config.confirmN, config.confirmM);
                _lastPublished[slot.Code] = -9999f;
                _lastState[slot.Code] = SlotState.Unknown;
            }

            // Seed each camera from the scene so the simulation measures
            // something sensible before any calibration has been saved.
            foreach (var camera in cameras)
                camera.SetPolygons(camera.ProjectSlotPolygons());

            // FR-5.2: a polygon saved in the dashboard is republished retained,
            // and the node reloads without restarting.
            _bridge.On($"{MqttTopics.Prefix}/zone/+/config", OnZoneConfig);

            StartCoroutine(Tick());
        }

        private IEnumerator Tick()
        {
            var wait = new WaitForSeconds(config.zoneTickIntervalS);
            // Let the first frame render and the connections settle.
            yield return new WaitForSeconds(1.0f);

            while (true)
            {
                foreach (var camera in cameras) Process(camera);
                yield return wait;
            }
        }

        private void Process(VirtualCamera camera)
        {
            var observations = new List<SlotObservation>();
            var stopwatch = System.Diagnostics.Stopwatch.StartNew();
            Dictionary<string, float> ratios = camera.Measure();
            stopwatch.Stop();

            // Doc 04 §3.6: a dark or covered lens is a known failure, and the
            // honest response is UNKNOWN rather than whatever the last good
            // frame said. Phase 2's DoD checks exactly this.
            bool frameHealthy = camera.LastBrightness >= config.frameHealthMinBrightness;

            foreach (var pair in ratios)
            {
                string code = pair.Key;
                float fill = pair.Value;
                var filter = _filters[code];

                bool changed = frameHealthy
                    ? filter.Offer(SlotFilter.CandidateFromFillRatio(fill, config.tOccupied, config.tFree))
                    : filter.ForceUnknown();

                bool keepAliveDue = Time.time - _lastPublished[code] >= config.keepAliveS;
                if (!changed && !keepAliveDue) continue;

                _lastPublished[code] = Time.time;
                _lastFillRatio[code] = fill;
                _lastState[code] = filter.State;

                observations.Add(new SlotObservation
                {
                    slot_id = code,
                    state = filter.State,
                    // FR-5.3: the ratio is stored on every event, not just the
                    // verdict. That is what makes the threshold sweep on the
                    // comparison page possible with no re-inference at all.
                    fill_ratio = frameHealthy ? Mathf.Clamp01(fill) : (double?)null,
                    confidence = frameHealthy ? 0.95 : (double?)null,
                });
            }

            if (observations.Count == 0) return;

            _bridge.Publish(config.zoneNodeId, MqttTopics.ZoneSlots(camera.zoneId), new ZoneSlots
            {
                event_id = Uuid7.NewString(),
                node_id = config.zoneNodeId,
                ts = SimBridge.Now,
                sim = true,
                source = Source.Camera,
                inference_ms = (int)stopwatch.ElapsedMilliseconds,
                slots = observations,
            });
        }

        private void OnZoneConfig(string topic, string payload)
        {
            ZoneConfig incoming;
            try { incoming = _bridge.Deserialize<ZoneConfig>(payload); }
            catch (JsonException exc)
            {
                Debug.LogWarning($"[ZoneNode] undecodable zone config on {topic}: {exc.Message}");
                return;
            }
            if (incoming?.slots == null) return;

            var camera = cameras.Find(c => c.zoneId == incoming.zone_id);
            if (camera == null) return;

            var polygons = new Dictionary<string, List<Vector2>>();
            foreach (var slot in incoming.slots)
            {
                if (slot.polygon == null || slot.polygon.Count < 3) continue;
                var points = new List<Vector2>(slot.polygon.Count);
                foreach (var point in slot.polygon)
                {
                    if (point.Count < 2) continue;
                    points.Add(new Vector2((float)point[0], (float)point[1]));
                }
                if (points.Count >= 3) polygons[slot.slot_id] = points;
            }

            if (polygons.Count == 0) return;
            camera.SetPolygons(polygons);
            Debug.Log($"[ZoneNode] zone {incoming.zone_id} recalibrated from the platform: " +
                      $"{polygons.Count} polygons, applied without restarting (FR-5.2).");
        }

        public IReadOnlyDictionary<string, string> States => _lastState;
        public IReadOnlyDictionary<string, float> FillRatios => _lastFillRatio;
    }
}
