using System;
using System.Globalization;
using System.IO;
using Newtonsoft.Json;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// The machine-local settings: the broker and API addresses and the
    /// secrets. Read from sim/unity/UserSettings/SplLocal.json (git-ignored),
    /// with SPL_* environment variables winning. Never logged: ToString masks
    /// every secret.
    /// </summary>
    public sealed class LocalSettings
    {
        public string MqttHost;
        public int? MqttPort;
        public string ApiUrl;
        public string MqttPassword;
        public string SimControlToken;
        /// <summary>"acceptance" picks SimConfig.Acceptance(); anything else, the scene's config.</summary>
        public string Profile;
        /// <summary>Another random seed than the config's, so that two runs do not have the same traffic.</summary>
        public int? RandomSeed;
        /// <summary>"boxes" or "nodes" (SonarModel); null keeps the config's.</summary>
        public string Sonar;
        /// <summary>Another share of the time in which each box is silent than the config's.</summary>
        public float? BoxSilentShare;
        /// <summary>What is wrong with a setting, or null. The run must not start with it.</summary>
        public string Problem;

        private sealed class FileShape
        {
            [JsonProperty("mqtt_host")] public string MqttHost = null;
            [JsonProperty("mqtt_port")] public int? MqttPort = null;
            [JsonProperty("api_url")] public string ApiUrl = null;
            [JsonProperty("mqtt_password")] public string MqttPassword = null;
            [JsonProperty("sim_control_token")] public string SimControlToken = null;
            [JsonProperty("profile")] public string Profile = null;
            [JsonProperty("random_seed")] public int? RandomSeed = null;
            [JsonProperty("sonar")] public string Sonar = null;
            [JsonProperty("box_silent_share")] public float? BoxSilentShare = null;
        }

        public static LocalSettings Load(string projectRoot)
        {
            string path = Path.Combine(projectRoot, "UserSettings", "SplLocal.json");
            string json = File.Exists(path) ? File.ReadAllText(path) : "{}";
            return Parse(json, Environment.GetEnvironmentVariable);
        }

        public static LocalSettings Parse(string json, Func<string, string> environment)
        {
            FileShape file = JsonConvert.DeserializeObject<FileShape>(json) ?? new FileShape();
            var settings = new LocalSettings
            {
                MqttHost = environment("SPL_MQTT_HOST") ?? file.MqttHost,
                MqttPort = int.TryParse(environment("SPL_MQTT_PORT"), out int port) ? port : file.MqttPort,
                ApiUrl = environment("SPL_API_URL") ?? file.ApiUrl,
                MqttPassword = environment("SPL_MQTT_PASSWORD") ?? file.MqttPassword,
                SimControlToken = environment("SPL_SIM_CONTROL_TOKEN") ?? file.SimControlToken,
                Profile = environment("SPL_PROFILE") ?? file.Profile,
                RandomSeed = int.TryParse(environment("SPL_RANDOM_SEED"), out int seed) ? seed : file.RandomSeed,
                Sonar = environment("SPL_SONAR") ?? file.Sonar,
                BoxSilentShare = file.BoxSilentShare,
            };
            string share = environment("SPL_BOX_SILENT_SHARE");
            if (share != null)
            {
                settings.BoxSilentShare = float.TryParse(share, NumberStyles.Float, CultureInfo.InvariantCulture, out float value)
                    ? value : float.NaN;
            }
            if (settings.Sonar != null && settings.Sonar != "boxes" && settings.Sonar != "nodes")
                settings.Problem = "the setting sonar (SPL_SONAR) must be boxes or nodes";
            else if (settings.BoxSilentShare.HasValue && !(settings.BoxSilentShare >= 0f && settings.BoxSilentShare < 1f))
                settings.Problem = "the setting box_silent_share (SPL_BOX_SILENT_SHARE) must be a number from 0 to below 1";
            return settings;
        }

        public void ApplyTo(SimConfig config)
        {
            if (!string.IsNullOrEmpty(MqttHost)) config.mqttHost = MqttHost;
            if (MqttPort.HasValue) config.mqttPort = MqttPort.Value;
            if (!string.IsNullOrEmpty(ApiUrl)) config.apiUrl = ApiUrl;
            if (RandomSeed.HasValue) config.randomSeed = RandomSeed.Value;
            if (Sonar == "boxes") config.sonarModel = SonarModel.Boxes;
            if (Sonar == "nodes") config.sonarModel = SonarModel.TenSensorNodes;
            if (BoxSilentShare.HasValue) config.boxSilentShare = BoxSilentShare.Value;
        }

        public override string ToString() =>
            $"broker {MqttHost ?? "(config)"}:{MqttPort?.ToString() ?? "(config)"}, api {ApiUrl ?? "(config)"}, " +
            $"mqtt password {(string.IsNullOrEmpty(MqttPassword) ? "missing" : "set")}, " +
            $"sim token {(string.IsNullOrEmpty(SimControlToken) ? "missing" : "set")}, " +
            $"profile {Profile ?? "(scene)"}, seed {RandomSeed?.ToString() ?? "(config)"}, " +
            $"sonar {Sonar ?? "(config)"}";
    }
}
