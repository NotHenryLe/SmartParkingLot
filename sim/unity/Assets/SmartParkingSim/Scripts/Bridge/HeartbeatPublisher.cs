using System.Collections;
using System.Collections.Generic;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>
    /// Node heartbeats — FR-7.6.
    ///
    /// Retained, so a dashboard that connects late immediately learns each
    /// node's state. The interval is deliberately shorter than the platform's
    /// node_offline_after_s (18 s) by enough to tolerate three missed beats,
    /// which is doc 01 §4.3's anti-flap rule.
    ///
    /// A node can be taken offline from the inspector or by script, which is how
    /// the "unplug the node, watch the slots go UNKNOWN" demonstration is run
    /// without stopping play.
    /// </summary>
    public class HeartbeatPublisher : MonoBehaviour
    {
        public SimConfig config;

        [Tooltip("Nodes toggled off here stop heartbeating, exactly as if they had lost power. Their slots should reach UNKNOWN within node_offline_after_s + the sweep tick.")]
        public List<string> offlineNodes = new();

        private SimBridge _bridge;

        private void Start()
        {
            config = SimConfig.Resolve(config);
            _bridge = SimBridge.Instance;
            StartCoroutine(Beat());
        }

        private IEnumerator Beat()
        {
            var wait = new WaitForSeconds(config.heartbeatS);
            while (true)
            {
                foreach (string nodeId in AllNodes())
                {
                    if (offlineNodes.Contains(nodeId)) continue;

                    _bridge.Publish(nodeId, MqttTopics.NodeHealth(nodeId), new NodeHealth
                    {
                        node_id = nodeId,
                        ts = SimBridge.Now,
                        online = true,
                        sim = true,
                        fw_version = "unity-sim-1.0",
                        cpu_pct = Mathf.Round(Random.Range(18f, 64f) * 10f) / 10f,
                        mem_pct = Mathf.Round(Random.Range(35f, 72f) * 10f) / 10f,
                        temp_c = Mathf.Round(Random.Range(42f, 63f) * 10f) / 10f,
                        rssi = Random.Range(-72, -44),
                        uptime_s = Mathf.RoundToInt(Time.realtimeSinceStartup),
                    }, qos: 1, retain: true);
                }
                yield return wait;
            }
        }

        private IEnumerable<string> AllNodes()
        {
            yield return config.entryGateId;
            yield return config.exitGateId;
            yield return config.zoneNodeId;
            yield return config.sonarNodeId;
        }

        /// <summary>
        /// Take a node offline the way a power cut would: stop heartbeating and
        /// publish the same retained payload its Last Will carries.
        /// </summary>
        public void TakeOffline(string nodeId)
        {
            if (offlineNodes.Contains(nodeId)) return;
            offlineNodes.Add(nodeId);
            _bridge.Publish(nodeId, MqttTopics.NodeHealth(nodeId),
                new NodeHealth { node_id = nodeId, ts = SimBridge.Now, online = false, sim = true },
                qos: 1, retain: true);
            Debug.LogWarning($"[Heartbeat] {nodeId} taken offline; its slots should reach UNKNOWN shortly.");
        }

        public void BringOnline(string nodeId)
        {
            if (offlineNodes.Remove(nodeId))
                Debug.Log($"[Heartbeat] {nodeId} back online.");
        }
    }
}
