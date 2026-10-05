using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using MQTTnet;
using MQTTnet.Client;
using MQTTnet.Formatter;
using MQTTnet.Protocol;
using Newtonsoft.Json;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>
    /// The simulation's link to the real broker (spec section 6.2): one MQTTnet
    /// connection per simulated node, 14 in all, each logging in as `simulator`
    /// with client id spl-unity-{node}, each with its own last will
    /// ({"online": false}, retained, on its health topic), each reconnecting with
    /// back-off. MQTTnet calls back on background threads, so inbound messages
    /// are queued and handled on Unity's main thread in Pump. Publishing is
    /// fire-and-forget: a message that cannot reach the broker must not stall the
    /// simulation, and the platform's idempotency covers the gap.
    /// </summary>
    public sealed class SimBridge : ISimBridge, IDisposable
    {
        public const string Username = "simulator";
        public const string OfflinePayload = "{\"online\": false}";

        public static readonly JsonSerializerSettings Json = new JsonSerializerSettings
        {
            // Every optional sp_schemas field has a default, so an unset field is
            // left out for Pydantic to fill; an explicit null would fail on fields
            // such as `sim: bool = False`.
            NullValueHandling = NullValueHandling.Ignore,
            DateTimeZoneHandling = DateTimeZoneHandling.Utc,
            DateFormatString = "yyyy-MM-dd'T'HH:mm:ss.fff'Z'",
        };

        private readonly SimConfig _config;
        private readonly string _password;
        private readonly MqttFactory _factory = new MqttFactory();
        private readonly ConcurrentDictionary<string, IMqttClient> _clients = new ConcurrentDictionary<string, IMqttClient>();
        private readonly ConcurrentDictionary<string, CancellationTokenSource> _loops =
            new ConcurrentDictionary<string, CancellationTokenSource>();
        private readonly ConcurrentDictionary<string, bool> _everConnected = new ConcurrentDictionary<string, bool>();
        private readonly ConcurrentQueue<(string topic, string payload)> _inbound = new ConcurrentQueue<(string, string)>();
        private readonly List<(string filter, Action<string, string> handler)> _handlers =
            new List<(string, Action<string, string>)>();
        private readonly HashSet<string> _down = new HashSet<string>();
        private int _expected;
        private int _published;

        public SimBridge(SimConfig config, string password)
        {
            _config = config;
            _password = password;
        }

        public bool AllConnected => _expected > 0 && _clients.Count == _expected && _clients.Values.All(c => c.IsConnected);
        public int NodesConnectedEver => _everConnected.Count;
        public int PublishedCount => _published;

        public static string Serialize(object payload) => JsonConvert.SerializeObject(payload, Json);

        /// <summary>A node's subscriptions: its commands, a gate's barrier commands, a zone node's zone configs.</summary>
        public static List<string> SubscriptionsFor(string nodeId)
        {
            var filters = new List<string> { MqttTopics.NodeCmd(nodeId) };
            string kind = LotData.Nodes.First(n => n.Id == nodeId).Kind;
            if (kind == "gate") filters.Add(MqttTopics.GateCmd(nodeId));
            if (kind == "zone")
                filters.AddRange(LotData.Zones.Where(z => z.NodeId == nodeId).Select(z => MqttTopics.ZoneConfig(z.Id)));
            return filters;
        }

        public void Connect(IEnumerable<string> nodeIds)
        {
            List<string> nodes = nodeIds.ToList();
            _expected = nodes.Count;
            foreach (string nodeId in nodes) StartLoop(nodeId, TimeSpan.Zero);
        }

        public void On(string topicFilter, Action<string, string> handler) => _handlers.Add((topicFilter, handler));

        /// <summary>Handle the queued inbound messages, on the main thread.</summary>
        public void Pump()
        {
            while (_inbound.TryDequeue(out (string topic, string payload) message))
            {
                foreach ((string filter, Action<string, string> handler) in _handlers)
                {
                    if (!MqttTopics.Matches(filter, message.topic)) continue;
                    try
                    {
                        handler(message.topic, message.payload);
                    }
                    catch (Exception exc)
                    {
                        Debug.LogWarning($"[sim] handling {message.topic} failed: {exc.Message}");
                    }
                }
            }
        }

        public bool IsNodeUp(string nodeId) => !_down.Contains(nodeId);

        /// <summary>A simulated dropout: the node publishes nothing while it is down.</summary>
        public void SetDown(string nodeId, bool down)
        {
            if (down) _down.Add(nodeId);
            else _down.Remove(nodeId);
        }

        public void Publish(string nodeId, string topic, object payload, int qos = 1, bool retain = false)
        {
            if (_down.Contains(nodeId)) return;
            if (!_clients.TryGetValue(nodeId, out IMqttClient client) || !client.IsConnected) return;
            MqttApplicationMessage message = new MqttApplicationMessageBuilder()
                .WithTopic(topic)
                .WithPayload(Encoding.UTF8.GetBytes(Serialize(payload)))
                .WithQualityOfServiceLevel((MqttQualityOfServiceLevel)qos)
                .WithRetainFlag(retain)
                .Build();
            Interlocked.Increment(ref _published);
            _ = PublishSafelyAsync(client, message);
        }

        /// <summary>The restart node command: drop the connection, reconnect after three seconds.</summary>
        public void Restart(string nodeId)
        {
            if (_loops.TryRemove(nodeId, out CancellationTokenSource loop)) loop.Cancel();
            if (_clients.TryRemove(nodeId, out IMqttClient client))
            {
                _ = Task.Run(async () =>
                {
                    try
                    {
                        await client.DisconnectAsync().ConfigureAwait(false);
                    }
                    catch (Exception)
                    {
                        // already gone
                    }
                    client.Dispose();
                });
            }
            StartLoop(nodeId, TimeSpan.FromSeconds(3));
        }

        /// <summary>
        /// Play stopped: every node says it is offline, retained, then disconnects,
        /// so the dashboard shows them offline at once rather than after the 18 s
        /// window. Runs off the main thread and waits at most five seconds.
        /// </summary>
        public void GoOffline()
        {
            foreach (CancellationTokenSource loop in _loops.Values) loop.Cancel();
            Task.Run(async () =>
            {
                foreach (KeyValuePair<string, IMqttClient> node in _clients)
                {
                    if (!node.Value.IsConnected) continue;
                    try
                    {
                        await node.Value.PublishAsync(new MqttApplicationMessageBuilder()
                            .WithTopic(MqttTopics.NodeHealth(node.Key))
                            .WithPayload(Encoding.UTF8.GetBytes(OfflinePayload))
                            .WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce)
                            .WithRetainFlag(true)
                            .Build()).ConfigureAwait(false);
                        await node.Value.DisconnectAsync().ConfigureAwait(false);
                    }
                    catch (Exception exc)
                    {
                        Debug.LogWarning($"[sim] {node.Key} could not say goodbye: {exc.Message}");
                    }
                }
            }).Wait(TimeSpan.FromSeconds(5));
        }

        public void Dispose()
        {
            foreach (CancellationTokenSource loop in _loops.Values) loop.Cancel();
            foreach (IMqttClient client in _clients.Values) client.Dispose();
            _loops.Clear();
            _clients.Clear();
        }

        private void StartLoop(string nodeId, TimeSpan delay)
        {
            var cancel = new CancellationTokenSource();
            _loops[nodeId] = cancel;
            _ = Task.Run(() => RunNodeAsync(nodeId, delay, cancel.Token));
        }

        private async Task RunNodeAsync(string nodeId, TimeSpan delay, CancellationToken token)
        {
            try
            {
                if (delay > TimeSpan.Zero) await Task.Delay(delay, token).ConfigureAwait(false);
            }
            catch (OperationCanceledException)
            {
                return;
            }
            IMqttClient client = _factory.CreateMqttClient();
            _clients[nodeId] = client;
            client.ApplicationMessageReceivedAsync += args =>
            {
                _inbound.Enqueue((args.ApplicationMessage.Topic, args.ApplicationMessage.ConvertPayloadToString()));
                return Task.CompletedTask;
            };
            MqttClientOptions options = new MqttClientOptionsBuilder()
                .WithProtocolVersion(MqttProtocolVersion.V311)
                .WithTcpServer(_config.mqttHost, _config.mqttPort)
                .WithCredentials(Username, _password)
                .WithClientId($"spl-unity-{nodeId}")
                .WithKeepAlivePeriod(TimeSpan.FromSeconds(15))
                .WithCleanSession()
                .WithWillTopic(MqttTopics.NodeHealth(nodeId))
                .WithWillPayload(Encoding.UTF8.GetBytes(OfflinePayload))
                .WithWillQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce)
                .WithWillRetain(true)
                .Build();
            double backoff = 1.0;
            while (!token.IsCancellationRequested)
            {
                try
                {
                    await client.ConnectAsync(options, token).ConfigureAwait(false);
                    foreach (string filter in SubscriptionsFor(nodeId))
                    {
                        await client.SubscribeAsync(_factory.CreateSubscribeOptionsBuilder()
                            .WithTopicFilter(f => f.WithTopic(filter).WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce))
                            .Build(), token).ConfigureAwait(false);
                    }
                    _everConnected[nodeId] = true;
                    Debug.Log($"[sim] {nodeId} connected to {_config.mqttHost}:{_config.mqttPort}");
                    backoff = 1.0;
                    while (client.IsConnected && !token.IsCancellationRequested)
                        await Task.Delay(500, token).ConfigureAwait(false);
                    if (!token.IsCancellationRequested) Debug.LogWarning($"[sim] {nodeId} lost its connection; reconnecting");
                }
                catch (OperationCanceledException)
                {
                    return;
                }
                catch (Exception exc)
                {
                    Debug.LogWarning($"[sim] {nodeId}: {exc.Message}; retrying in {backoff:0} s");
                }
                try
                {
                    await Task.Delay(TimeSpan.FromSeconds(backoff), token).ConfigureAwait(false);
                }
                catch (OperationCanceledException)
                {
                    return;
                }
                backoff = Math.Min(backoff * 2.0, 30.0);
            }
        }

        private static async Task PublishSafelyAsync(IMqttClient client, MqttApplicationMessage message)
        {
            try
            {
                await client.PublishAsync(message, CancellationToken.None).ConfigureAwait(false);
            }
            catch (Exception exc)
            {
                Debug.LogWarning($"[sim] publishing to {message.Topic} failed: {exc.Message}");
            }
        }
    }
}
