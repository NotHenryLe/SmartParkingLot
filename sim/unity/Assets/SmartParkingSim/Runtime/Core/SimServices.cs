using System;
using System.Collections.Generic;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// The seam between the simulation and MQTT. Sensors, gates and heartbeats
    /// publish through ISimBridge; SimBridge (Task 8) is the MQTT one, and
    /// RecordingBridge stands in until then and in tests.
    /// </summary>
    public interface ISimBridge
    {
        void Publish(string nodeId, string topic, object payload, int qos = 1, bool retain = false);

        /// <summary>Handle messages matching a topic filter, on Unity's main thread.</summary>
        void On(string topicFilter, Action<string, string> handler);

        /// <summary>False while a node is in a simulated dropout.</summary>
        bool IsNodeUp(string nodeId);
    }

    public sealed class RecordingBridge : ISimBridge
    {
        public readonly struct Message
        {
            public readonly string NodeId;
            public readonly string Topic;
            public readonly object Payload;
            public readonly int Qos;
            public readonly bool Retain;

            public Message(string nodeId, string topic, object payload, int qos, bool retain)
            {
                NodeId = nodeId; Topic = topic; Payload = payload; Qos = qos; Retain = retain;
            }
        }

        public readonly List<Message> Published = new List<Message>();
        public readonly HashSet<string> DownNodes = new HashSet<string>();
        private readonly List<(string filter, Action<string, string> handler)> _handlers =
            new List<(string, Action<string, string>)>();

        public void Publish(string nodeId, string topic, object payload, int qos = 1, bool retain = false) =>
            Published.Add(new Message(nodeId, topic, payload, qos, retain));

        public void On(string topicFilter, Action<string, string> handler) =>
            _handlers.Add((topicFilter, handler));

        public bool IsNodeUp(string nodeId) => !DownNodes.Contains(nodeId);

        /// <summary>Deliver a message as the broker would, for tests.</summary>
        public void Deliver(string topic, string payload)
        {
            foreach (var (filter, handler) in _handlers)
            {
                if (MqttTopics.Matches(filter, topic)) handler(topic, payload);
            }
        }
    }

    public static class SimServices
    {
        public static ISimBridge Bridge { get; set; } = new RecordingBridge();
        public static SimConfig Config { get; set; } = new SimConfig();

        /// <summary>UTC now: the only clock the platform stores.</summary>
        public static DateTime Now => DateTime.UtcNow;
    }
}
