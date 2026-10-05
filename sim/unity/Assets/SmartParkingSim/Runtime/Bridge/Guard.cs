using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using MQTTnet;
using MQTTnet.Client;
using MQTTnet.Formatter;
using MQTTnet.Protocol;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using SmartParkingSim.Core;

namespace SmartParkingSim.Bridge
{
    /// <summary>One heartbeat the guard heard.</summary>
    public readonly struct HeardHealth
    {
        public readonly string Topic;
        public readonly bool Retained;
        public readonly string Payload;

        public HeardHealth(string topic, bool retained, string payload)
        {
            Topic = topic;
            Retained = retained;
            Payload = payload;
        }
    }

    /// <summary>
    /// The mock or Unity, never both (spec sections 6.3 and 7). Before it starts
    /// a simulator listens on spl/v1/node/+/health for 8 s. A live heartbeat (the
    /// retain flag clear) from one of its own nodes, saying online, means another
    /// simulator, or real hardware, is publishing as that node. A retained one is
    /// a replay of the past and an offline one is a node going away; neither
    /// counts. platform/sim/sim_guard.py is the mock's twin of this.
    /// </summary>
    public static class Guard
    {
        public static string LiveImpostor(IEnumerable<HeardHealth> heard, ICollection<string> ownNodes)
        {
            foreach (HeardHealth health in heard)
            {
                if (health.Retained) continue;
                string[] parts = health.Topic.Split('/');
                if (parts.Length != 5 || !ownNodes.Contains(parts[3])) continue;
                if (IsOnline(health.Payload)) return parts[3];
            }
            return null;
        }

        public static async Task<string> ProbeAsync(SimConfig config, string password, ICollection<string> ownNodes,
                                                    CancellationToken token)
        {
            var heard = new ConcurrentQueue<HeardHealth>();
            var factory = new MqttFactory();
            using IMqttClient client = factory.CreateMqttClient();
            client.ApplicationMessageReceivedAsync += args =>
            {
                heard.Enqueue(new HeardHealth(args.ApplicationMessage.Topic, args.ApplicationMessage.Retain,
                    args.ApplicationMessage.ConvertPayloadToString()));
                return Task.CompletedTask;
            };
            MqttClientOptions options = new MqttClientOptionsBuilder()
                .WithProtocolVersion(MqttProtocolVersion.V311)
                .WithTcpServer(config.mqttHost, config.mqttPort)
                .WithCredentials(SimBridge.Username, password)
                .WithClientId($"simulator-probe-unity-{Guid.NewGuid():N}".Substring(0, 30))
                .WithCleanSession()
                .Build();
            await client.ConnectAsync(options, token).ConfigureAwait(false);
            await client.SubscribeAsync(factory.CreateSubscribeOptionsBuilder()
                .WithTopicFilter(f => f.WithTopic(MqttTopics.NodeHealth("+")).WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtMostOnce))
                .Build(), token).ConfigureAwait(false);
            await Task.Delay(TimeSpan.FromSeconds(config.guardListenS), token).ConfigureAwait(false);
            await client.DisconnectAsync().ConfigureAwait(false);
            return LiveImpostor(heard, ownNodes);
        }

        private static bool IsOnline(string payload)
        {
            try
            {
                JToken online = JObject.Parse(payload)["online"];
                return online != null && online.Type == JTokenType.Boolean && online.Value<bool>();
            }
            catch (JsonException)
            {
                return false;
            }
        }
    }
}
