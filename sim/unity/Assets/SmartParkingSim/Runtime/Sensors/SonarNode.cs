using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// One sonar node and its ten sensors (doc 04 section 4.5, spec section 5.1):
    /// the sweep, the median of three, the 0.05-4.00 m reject range, the 1.90 m
    /// threshold and SlotFilter's 2-of-3. Each decision is its own SensorReadings
    /// message, stamped at that sensor's last ping, with raw_state the filtered
    /// state; batching ten under one timestamp would claim they were simultaneous.
    /// A bay goes out when its state changes or its keep-alive is due (doc 06
    /// section 4.3), or every sweep with sonarPublishEverySweep.
    /// This was the only model until 2026-12-28. The base system is a box over every bay
    /// (CeilingBoxes); this one stays selectable to repeat earlier runs.
    /// </summary>
    public sealed class SonarNode : ISonarSource
    {
        public readonly string NodeId;

        private readonly List<SonarMount> _mounts;
        private readonly Func<int, float?> _ping;
        private readonly SimConfig _config;
        private readonly ISimBridge _bridge;
        private readonly SonarSweep _sweep;
        private readonly SlotFilter[] _filters;
        private readonly List<float>[] _samples;
        private EmissionPolicy _policy;
        private bool _wasUp = true;

        public SonarNode(string nodeId, IEnumerable<SonarMount> mounts, Func<int, float?> ping, SimConfig config,
                         ISimBridge bridge, double start)
        {
            NodeId = nodeId;
            _mounts = mounts.OrderBy(m => m.Index).ToList();
            _ping = ping;
            _config = config;
            _bridge = bridge;
            _sweep = new SonarSweep(_mounts.Count, config.sonarPingsPerSensor, config.sonarPingIntervalS, start);
            _filters = _mounts.Select(_ => new SlotFilter(config.confirmN, config.confirmM)).ToArray();
            _samples = _mounts.Select(_ => new List<float>()).ToArray();
            _policy = new EmissionPolicy(config.keepAliveS);
        }

        public string StateOf(int index) => _filters[index].State;

        /// <summary>Fire every ping due by now and decide each sensor whose turn ended.</summary>
        public void Tick(double now, Func<double, DateTime> utcAt)
        {
            bool up = _bridge.IsNodeUp(NodeId);
            // Back from a dropout: every bay goes out again, as after a reconnect.
            if (up && !_wasUp) _policy = new EmissionPolicy(_config.keepAliveS);
            _wasUp = up;
            foreach (SonarPing ping in _sweep.Due(now))
            {
                float? distance = _ping(ping.Sensor);
                if (distance.HasValue && distance.Value >= _config.sonarMinRange && distance.Value <= _config.sonarMaxRange)
                    _samples[ping.Sensor].Add(distance.Value);
                if (ping.Number == _config.sonarPingsPerSensor - 1) Decide(ping.Sensor, ping.At, utcAt, up);
            }
        }

        private void Decide(int sensor, double at, Func<double, DateTime> utcAt, bool up)
        {
            float? median = Median(_samples[sensor]);
            _samples[sensor].Clear();
            string candidate = SlotFilter.CandidateFromDistance(
                median, _config.sonarMountHeight, _config.sonarOccupiedMargin, _config.sonarFreeMargin);
            SlotFilter filter = _filters[sensor];
            bool changed = filter.Offer(candidate);
            if (!up || filter.State == SlotState.Unknown) return;
            SonarMount mount = _mounts[sensor];
            if (!_config.sonarPublishEverySweep && !_policy.ShouldPublish(mount.BayCode, changed, at)) return;
            var message = new SensorReadings
            {
                event_id = Uuid7.NewString(),
                node_id = NodeId,
                ts = utcAt(at),
                sim = true,
                readings = new List<SensorReading>
                {
                    new SensorReading
                    {
                        slot_id = mount.BayCode,
                        sensor_index = mount.Index,
                        distance_mm = (int)Math.Round((median ?? _config.sonarMaxRange) * 1000f),
                        raw_state = filter.State,
                    },
                },
            };
            _bridge.Publish(NodeId, MqttTopics.SensorReadings(NodeId), message);
        }

        private static float? Median(List<float> samples)
        {
            if (samples.Count == 0) return null;
            List<float> sorted = samples.OrderBy(s => s).ToList();
            int middle = sorted.Count / 2;
            return sorted.Count % 2 == 1 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2f;
        }
    }
}
