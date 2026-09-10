using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using MQTTnet;
using MQTTnet.Client;
using MQTTnet.Formatter;
using Newtonsoft.Json;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>
    /// The simulation's connection to the real broker.
    ///
    /// One MQTT connection per simulated node, not one for the whole
    /// simulation. That costs four sockets and buys the thing the single
    /// connection cannot: a per-node Last Will. Stopping play, or killing the
    /// editor, then looks to the platform exactly like four devices losing
    /// power — each node's own `{"online": false}` is published by the broker,
    /// and FR-5.7's "slots go UNKNOWN within 30 s" is exercised for real
    /// instead of being asserted.
    ///
    /// Threading: MQTTnet raises callbacks on background threads and the Unity
    /// API is main-thread only, so inbound messages are queued and drained in
    /// Update(). Publishing is fire-and-forget from the main thread.
    /// </summary>
    public class SimBridge : MonoBehaviour
    {
        public SimConfig config;

        public static SimBridge Instance { get; private set; }

        /// <summary>True once every node connection is up.</summary>
        public bool Connected { get; private set; }

        private readonly Dictionary<string, IMqttClient> _clients = new();
        private readonly ConcurrentQueue<(string topic, string payload)> _inbound = new();
        private readonly List<(string filter, Action<string, string> handler)> _handlers = new();
        private CancellationTokenSource _cancellation;

        private static readonly JsonSerializerSettings JsonSettings = new()
        {
            // Every optional field in sp_schemas has a default, so omitting an
            // unset field lets Pydantic apply it. Sending an explicit null
            // instead would fail validation on fields like `sim: bool = False`,
            // which accept false but not null.
            NullValueHandling = NullValueHandling.Ignore,
            DateTimeZoneHandling = DateTimeZoneHandling.Utc,
            DateFormatString = "yyyy-MM-dd'T'HH:mm:ss.fff'Z'",
        };

        private void Awake()
        {
            Instance = this;
            config = SimConfig.Resolve(config);
        }

        private void OnEnable()
        {
            _cancellation = new CancellationTokenSource();
            foreach (string nodeId in NodeIds()) _ = RunNodeAsync(nodeId, _cancellation.Token);
        }

        private void OnDisable()
        {
            _cancellation?.Cancel();
            foreach (var client in _clients.Values)
            {
                try { client.Dispose(); }
                catch (Exception exc) { Debug.LogWarning($"mqtt dispose failed: {exc.Message}"); }
            }
            _clients.Clear();
            Connected = false;
        }

        private IEnumerable<string> NodeIds()
        {
            yield return config.entryGateId;
            yield return config.exitGateId;
            yield return config.zoneNodeId;
            yield return config.sonarNodeId;
        }

        private void Update()
        {
            // Drain on the main thread so handlers may touch Unity objects.
            while (_inbound.TryDequeue(out var message))
            {
                foreach (var (filter, handler) in _handlers)
                {
                    if (!TopicMatches(filter, message.topic)) continue;
                    try { handler(message.topic, message.payload); }
                    catch (Exception exc) { Debug.LogError($"handler for {message.topic} threw: {exc}"); }
                }
            }
        }

        // ── connection ──────────────────────────────────────────────────────

        private async Task RunNodeAsync(string nodeId, CancellationToken token)
        {
            var factory = new MqttFactory();
            var client = factory.CreateMqttClient();
            _clients[nodeId] = client;

            client.ApplicationMessageReceivedAsync += args =>
            {
                _inbound.Enqueue((
                    args.ApplicationMessage.Topic,
                    args.ApplicationMessage.ConvertPayloadToString()));
                return Task.CompletedTask;
            };

            var options = new MqttClientOptionsBuilder()
                .WithProtocolVersion(MqttProtocolVersion.V311)
                .WithTcpServer(config.mqttHost, config.mqttPort)
                .WithCredentials(config.mqttUsername, config.mqttPassword)
                .WithClientId($"spl-unity-{nodeId}")
                .WithKeepAlivePeriod(TimeSpan.FromSeconds(15))
                .WithCleanSession()
                // Doc 06 §5: every node registers an LWT of {"online": false}.
                // The broker publishes it if this connection drops ungracefully.
                .WithWillTopic(MqttTopics.NodeHealth(nodeId))
                .WithWillPayload(Encoding.UTF8.GetBytes("{\"online\": false}"))
                .WithWillQualityOfServiceLevel(MQTTnet.Protocol.MqttQualityOfServiceLevel.AtLeastOnce)
                .WithWillRetain(true)
                .Build();

            float backoff = 1f;
            while (!token.IsCancellationRequested)
            {
                try
                {
                    await client.ConnectAsync(options, token);
                    Debug.Log($"[SimBridge] {nodeId} connected to {config.mqttHost}:{config.mqttPort}");
                    backoff = 1f;
                    Connected = true;

                    await SubscribeForNodeAsync(client, nodeId, token);

                    while (client.IsConnected && !token.IsCancellationRequested)
                        await Task.Delay(500, token);
                }
                catch (OperationCanceledException) { return; }
                catch (Exception exc)
                {
                    Debug.LogWarning($"[SimBridge] {nodeId}: {exc.Message}; retrying in {backoff:0.#} s");
                }

                Connected = false;
                try { await Task.Delay(TimeSpan.FromSeconds(backoff), token); }
                catch (OperationCanceledException) { return; }
                backoff = Mathf.Min(backoff * 2f, 30f);
            }
        }

        private async Task SubscribeForNodeAsync(IMqttClient client, string nodeId, CancellationToken token)
        {
            var filters = new List<string> { MqttTopics.NodeCmd(nodeId) };

            if (nodeId == config.entryGateId || nodeId == config.exitGateId)
                filters.Add(MqttTopics.GateCmd(nodeId));

            if (nodeId == config.zoneNodeId)
            {
                // FR-5.2: polygons saved in the dashboard reach the node here,
                // retained, so the simulated camera recalibrates without a restart.
                filters.Add(MqttTopics.ZoneConfig(config.rowAZoneId));
                filters.Add(MqttTopics.ZoneConfig(config.rowBZoneId));
            }

            foreach (string filter in filters)
            {
                await client.SubscribeAsync(
                    new MqttTopicFilterBuilder()
                        .WithTopic(filter)
                        .WithQualityOfServiceLevel(MQTTnet.Protocol.MqttQualityOfServiceLevel.AtLeastOnce)
                        .Build(),
                    token);
            }
        }

        // ── publishing ──────────────────────────────────────────────────────

        /// <summary>
        /// Publish a generated DTO on behalf of one node.
        ///
        /// Fire-and-forget: a barrier command or a slot event that cannot reach
        /// the broker must not stall the simulation loop, and the platform's own
        /// reconnect and idempotency handling covers the gap.
        /// </summary>
        public void Publish(string nodeId, string topic, object payload, int qos = 1, bool retain = false)
        {
            if (!_clients.TryGetValue(nodeId, out var client) || !client.IsConnected)
            {
                Debug.LogWarning($"[SimBridge] dropped publish to {topic}: {nodeId} not connected");
                return;
            }

            string json = JsonConvert.SerializeObject(payload, JsonSettings);
            var message = new MqttApplicationMessageBuilder()
                .WithTopic(topic)
                .WithPayload(Encoding.UTF8.GetBytes(json))
                .WithQualityOfServiceLevel((MQTTnet.Protocol.MqttQualityOfServiceLevel)qos)
                .WithRetainFlag(retain)
                .Build();

            _ = PublishSafelyAsync(client, message, topic);
        }

        private static async Task PublishSafelyAsync(
            IMqttClient client, MqttApplicationMessage message, string topic)
        {
            try { await client.PublishAsync(message, CancellationToken.None); }
            catch (Exception exc) { Debug.LogWarning($"[SimBridge] publish to {topic} failed: {exc.Message}"); }
        }

        /// <summary>Register a handler for a topic filter (single-level + wildcards supported).</summary>
        public void On(string topicFilter, Action<string, string> handler) =>
            _handlers.Add((topicFilter, handler));

        public T Deserialize<T>(string json) => JsonConvert.DeserializeObject<T>(json);

        /// <summary>MQTT topic matching, for dispatching to local handlers.</summary>
        internal static bool TopicMatches(string filter, string topic)
        {
            if (filter == topic) return true;

            string[] f = filter.Split('/');
            string[] t = topic.Split('/');

            for (int i = 0; i < f.Length; i++)
            {
                if (f[i] == "#") return true;
                if (i >= t.Length) return false;
                if (f[i] == "+") continue;
                if (f[i] != t[i]) return false;
            }
            return f.Length == t.Length;
        }

        /// <summary>UTC now, which is the only clock the platform stores (doc 06 rule 6).</summary>
        public static DateTime Now => DateTime.UtcNow;
    }
}
