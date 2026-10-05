using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>A retained heartbeat from every simulated node every 5 s, as real nodes send (doc 06 section 5).</summary>
    public sealed class Heartbeats
    {
        public const string Firmware = "unity-sim-3";

        private readonly List<string> _nodes;
        private readonly ISimBridge _bridge;
        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private readonly double _start;
        private double _next;

        public Heartbeats(IEnumerable<string> nodes, ISimBridge bridge, SimConfig config, SimRandom rng, double start)
        {
            _nodes = nodes.ToList();
            _bridge = bridge;
            _config = config;
            _rng = rng;
            _start = start;
            _next = start;
        }

        public void Update(double now, DateTime ts)
        {
            if (now < _next) return;
            _next = now + _config.heartbeatS;
            foreach (string nodeId in _nodes)
            {
                if (!_bridge.IsNodeUp(nodeId)) continue;
                var health = new NodeHealth
                {
                    node_id = nodeId,
                    ts = ts,
                    online = true,
                    sim = true,
                    fw_version = Firmware,
                    cpu_pct = Math.Round(_rng.Range(18f, 64f), 1),
                    mem_pct = Math.Round(_rng.Range(35f, 72f), 1),
                    temp_c = Math.Round(_rng.Range(42f, 63f), 1),
                    rssi = _rng.Range(-72, -43),
                    uptime_s = (int)(now - _start),
                };
                _bridge.Publish(nodeId, MqttTopics.NodeHealth(nodeId), health, qos: 1, retain: true);
            }
        }
    }

    /// <summary>
    /// Now and then one zone or sonar node drops out for 40-70 s (spec section
    /// 4.4; the mock's timings). It publishes its last-will payload itself,
    /// retained, then falls silent: no heartbeats, no readings. Closing the
    /// connection instead could send a clean DISCONNECT, which suppresses the
    /// broker's will; the real will stays registered for a crash.
    /// </summary>
    public sealed class Dropouts
    {
        private readonly List<string> _candidates;
        private readonly ISimBridge _bridge;
        private readonly Action<string, bool> _setDown;
        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private double _next = double.MaxValue;
        private double _until;

        public Dropouts(IEnumerable<string> candidates, ISimBridge bridge, Action<string, bool> setDown,
                        SimConfig config, SimRandom rng)
        {
            _candidates = candidates.ToList();
            _bridge = bridge;
            _setDown = setDown;
            _config = config;
            _rng = rng;
        }

        /// <summary>The node in a dropout now, or null.</summary>
        public string Down { get; private set; }

        public void Start(double now) => _next = now + _rng.Range(_config.dropoutEveryMinS, _config.dropoutEveryMaxS);

        public void Update(double now)
        {
            if (Down != null && now >= _until)
            {
                _setDown(Down, false);
                Debug.Log($"[sim] {Down} back online at {SimServices.Now:o}");
                Down = null;
                _next = now + _rng.Range(_config.dropoutEveryMinS, _config.dropoutEveryMaxS);
            }
            if (Down != null || !_config.enableDropouts || now < _next) return;
            Down = _rng.Pick(_candidates);
            float duration = _rng.Range(_config.dropoutForMinS, _config.dropoutForMaxS);
            _until = now + duration;
            _bridge.Publish(Down, MqttTopics.NodeHealth(Down), new NodeHealth { online = false }, qos: 1, retain: true);
            _setDown(Down, true);
            Debug.LogWarning($"[sim] dropout of {Down} from {SimServices.Now:o} for {duration:0} s");
        }

        /// <summary>End any dropout now (Play stopping).</summary>
        public void Clear()
        {
            if (Down == null) return;
            _setDown(Down, false);
            Down = null;
        }
    }
}
