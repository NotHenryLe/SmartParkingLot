using System;
using System.Text;
using System.Threading.Tasks;
using MQTTnet;
using MQTTnet.Client;
using MQTTnet.Formatter;
using MQTTnet.Protocol;
using SmartParkingSim.Core;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace SmartParkingSim.EditorTools
{
    /// <summary>
    /// Batch-mode entry points, run with -executeMethod. Each logs one line
    /// starting "[spike]" and exits the editor with 0 on success, 1 on failure.
    /// </summary>
    public static class BatchTools
    {
        /// <summary>
        /// MQTTnet loads in this editor and does a round trip through a real
        /// broker: connect two clients (each with a last will), subscribe,
        /// publish, receive. Arguments: -mqttPort N (default 1883).
        /// </summary>
        public static void MqttSpike()
        {
            int port = IntArgument("-mqttPort", 1883);
            bool passed = false;
            try
            {
                passed = Task.Run(() => MqttRoundTrip(port)).GetAwaiter().GetResult();
            }
            catch (Exception exc)
            {
                Debug.LogError($"[spike] MQTT failed: {exc}");
            }
            Debug.Log(passed ? "[spike] MQTT round trip passed" : "[spike] MQTT round trip FAILED");
            EditorApplication.Exit(passed ? 0 : 1);
        }

        private static async Task<bool> MqttRoundTrip(int port)
        {
            var factory = new MqttFactory();
            using IMqttClient subscriber = factory.CreateMqttClient();
            using IMqttClient publisher = factory.CreateMqttClient();
            var received = new TaskCompletionSource<string>();
            subscriber.ApplicationMessageReceivedAsync += args =>
            {
                received.TrySetResult(args.ApplicationMessage.ConvertPayloadToString());
                return Task.CompletedTask;
            };

            MqttClientOptions Options(string clientId) => new MqttClientOptionsBuilder()
                .WithProtocolVersion(MqttProtocolVersion.V311)
                .WithTcpServer("localhost", port)
                .WithClientId(clientId)
                .WithWillTopic($"spl-spike/{clientId}/health")
                .WithWillPayload(Encoding.UTF8.GetBytes("{\"online\": false}"))
                .WithWillQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce)
                .WithWillRetain(true)
                .Build();

            await subscriber.ConnectAsync(Options("spl-unity-spike-sub"));
            await subscriber.SubscribeAsync(factory.CreateSubscribeOptionsBuilder()
                .WithTopicFilter(filter => filter
                    .WithTopic("spl-spike/#")
                    .WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce))
                .Build());
            await publisher.ConnectAsync(Options("spl-unity-spike-pub"));
            await publisher.PublishAsync(new MqttApplicationMessageBuilder()
                .WithTopic("spl-spike/hello")
                .WithPayload("unity")
                .WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce)
                .Build());

            Task finished = await Task.WhenAny(received.Task, Task.Delay(5000));
            bool passed = finished == received.Task && received.Task.Result == "unity";
            await publisher.DisconnectAsync();
            await subscriber.DisconnectAsync();
            return passed;
        }

        /// <summary>
        /// The URP render path works here: a white mask-shaded cube in front of
        /// a camera clearing to black renders some white pixels and some black.
        /// Run without -nographics.
        /// </summary>
        public static void RenderSpike()
        {
            bool passed = false;
            try
            {
                passed = RenderOnce();
            }
            catch (Exception exc)
            {
                Debug.LogError($"[spike] render failed: {exc}");
            }
            Debug.Log(passed
                ? $"[spike] render passed via {CameraCapture.LastPath}"
                : "[spike] render FAILED");
            EditorApplication.Exit(passed ? 0 : 1);
        }

        private static bool RenderOnce()
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var camera = new GameObject("SpikeCamera").AddComponent<Camera>();
            camera.enabled = false;
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = Color.black;
            camera.transform.position = new Vector3(0f, 0f, -5f);

            Shader mask = Shader.Find("SmartParkingSim/MaskUnlit");
            if (mask == null)
            {
                Debug.LogError("[spike] the SmartParkingSim/MaskUnlit shader was not found");
                return false;
            }
            var cube = GameObject.CreatePrimitive(PrimitiveType.Cube);
            cube.GetComponent<Renderer>().sharedMaterial = new Material(mask) { color = Color.white };

            var target = new RenderTexture(64, 64, 24);
            target.Create();
            CameraCapture.RenderInto(camera, target);
            Color32[] pixels = CameraCapture.ReadBack(target).GetPixels32();
            int white = 0;
            foreach (Color32 pixel in pixels)
            {
                if (pixel.r > 127) white++;
            }
            Debug.Log($"[spike] {white} of {pixels.Length} pixels are the cube");
            return white > 0 && white < pixels.Length;
        }

        private static int IntArgument(string name, int fallback)
        {
            string[] args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (args[i] == name && int.TryParse(args[i + 1], out int value)) return value;
            }
            return fallback;
        }
    }
}
