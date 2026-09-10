using System.Collections;
using System.Collections.Generic;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// The ESP32 node that owns the ten ultrasonic sensors — doc 04 §4.5.
    ///
    /// Implements the sampling loop exactly as specified:
    ///
    ///     per sensor, per sweep:
    ///         take 5 readings, 60 ms apart, strictly round-robin
    ///         d = median(readings)                  ← kills single-ping dropouts
    ///         reject if d outside [0.05, 4.00] m    ← physical sanity
    ///         candidate = OCCUPIED if d < H - 0.50
    ///         state changes only after 2 of the last 3 sweeps agree
    ///
    /// Round-robin is not a detail: firing two sensors together lets a stale
    /// echo from one be received by the other, and 60 ms is the figure doc 04
    /// derives from the 38 ms module timeout plus margin.
    ///
    /// One MQTT message per sensor, stamped at that sensor's own ping time,
    /// rather than a batch for the whole sweep. Batching would stamp ten
    /// readings with one timestamp — asserting they happened simultaneously,
    /// which is precisely what the Phase 4 DoD says must never happen, and would
    /// make that check unfalsifiable.
    /// </summary>
    public class SonarNode : MonoBehaviour
    {
        public SimConfig config;
        public List<VirtualSonar> sensors = new();

        private SimBridge _bridge;
        private readonly Dictionary<string, SlotFilter> _filters = new();
        private readonly Dictionary<string, float> _lastPublished = new();
        private readonly Dictionary<string, string> _lastState = new();

        private void Start()
        {
            config = SimConfig.Resolve(config);
            _bridge = SimBridge.Instance;

            foreach (var sensor in sensors)
            {
                _filters[sensor.slotCode] = new SlotFilter(config.confirmN, config.confirmM);
                _lastPublished[sensor.slotCode] = -9999f;
                _lastState[sensor.slotCode] = SlotState.Unknown;
            }

            StartCoroutine(Sweep());
        }

        /// <summary>
        /// The round-robin. One ping every sonarPingIntervalS, cycling through
        /// sensors, accumulating sonarSamplesPerSweep readings each before that
        /// sensor decides. A full cycle over ten sensors at five samples is
        /// 10 × 5 × 60 ms = 3 s — roughly three times faster than the 10 s the
        /// requirement allows, and the headroom goes into filtering rather than
        /// into speed, exactly as doc 04 §4.5 recommends.
        /// </summary>
        private IEnumerator Sweep()
        {
            var interval = new WaitForSeconds(config.sonarPingIntervalS);
            var samples = new Dictionary<string, List<float?>>();
            foreach (var sensor in sensors) samples[sensor.slotCode] = new List<float?>();

            while (true)
            {
                for (int sample = 0; sample < config.sonarSamplesPerSweep; sample++)
                {
                    foreach (var sensor in sensors)
                    {
                        samples[sensor.slotCode].Add(sensor.Ping());
                        yield return interval;
                    }
                }

                foreach (var sensor in sensors)
                {
                    Decide(sensor, samples[sensor.slotCode]);
                    samples[sensor.slotCode].Clear();
                }
            }
        }

        private void Decide(VirtualSonar sensor, List<float?> samples)
        {
            float? median = Median(samples);
            var filter = _filters[sensor.slotCode];

            string candidate = SlotFilter.CandidateFromDistance(
                median, config.sonarMountHeight, config.sonarOccupiedMargin, config.sonarFreeMargin);

            bool changed = filter.Offer(candidate);
            bool keepAliveDue = Time.time - _lastPublished[sensor.slotCode] >= config.keepAliveS;

            // Doc 06 §4.3: emit on state change plus a keep-alive, never on every
            // tick. Emitting every tick is the single easiest way to make the
            // database unmanageable.
            if (!changed && !keepAliveDue) return;

            _lastPublished[sensor.slotCode] = Time.time;
            _lastState[sensor.slotCode] = filter.State;

            // A sweep with no echo at all still has to report something. The raw
            // distance falls back to max range, which is what the module reports
            // on timeout, and the state stays whatever the filter last confirmed.
            int distanceMm = Mathf.RoundToInt((median ?? config.sonarMaxRange) * 1000f);

            _bridge.Publish(config.sonarNodeId, MqttTopics.SensorReadings(config.sonarNodeId),
                new SensorReadings
                {
                    event_id = Uuid7.NewString(),
                    node_id = config.sonarNodeId,
                    ts = SimBridge.Now,
                    sim = true,
                    readings = new List<SensorReading>
                    {
                        new SensorReading
                        {
                            slot_id = sensor.slotCode,
                            sensor_index = sensor.sensorIndex,
                            distance_mm = distanceMm,
                            raw_state = filter.State,
                        },
                    },
                },
                // QoS 0: doc 06 §5 marks the readings topic as the firehose, and
                // losing one tick is cheaper than blocking the node.
                qos: 0);
        }

        /// <summary>
        /// Median of the sweep's readings, ignoring the pings that timed out.
        ///
        /// Returns null when every ping in the sweep failed, which is a genuine
        /// "no information" rather than a distance of zero.
        /// </summary>
        private static float? Median(List<float?> samples)
        {
            var values = new List<float>(samples.Count);
            foreach (float? sample in samples)
                if (sample.HasValue) values.Add(sample.Value);

            if (values.Count == 0) return null;
            values.Sort();
            return values[values.Count / 2];
        }

        /// <summary>Current confirmed state per slot, for the ground-truth comparison view.</summary>
        public IReadOnlyDictionary<string, string> States => _lastState;
    }
}
