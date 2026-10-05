using System;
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
        public string OperatorUsername;
        public string OperatorPassword;
        /// <summary>"acceptance" picks SimConfig.Acceptance(); anything else, the scene's config.</summary>
        public string Profile;

        private sealed class FileShape
        {
            [JsonProperty("mqtt_host")] public string MqttHost = null;
            [JsonProperty("mqtt_port")] public int? MqttPort = null;
            [JsonProperty("api_url")] public string ApiUrl = null;
            [JsonProperty("mqtt_password")] public string MqttPassword = null;
            [JsonProperty("sim_control_token")] public string SimControlToken = null;
            [JsonProperty("operator_username")] public string OperatorUsername = null;
            [JsonProperty("operator_password")] public string OperatorPassword = null;
            [JsonProperty("profile")] public string Profile = null;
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
                OperatorUsername = environment("SPL_OPERATOR_USERNAME") ?? file.OperatorUsername,
                OperatorPassword = environment("SPL_OPERATOR_PASSWORD") ?? file.OperatorPassword,
                Profile = environment("SPL_PROFILE") ?? file.Profile,
            };
            return settings;
        }

        public void ApplyTo(SimConfig config)
        {
            if (!string.IsNullOrEmpty(MqttHost)) config.mqttHost = MqttHost;
            if (MqttPort.HasValue) config.mqttPort = MqttPort.Value;
            if (!string.IsNullOrEmpty(ApiUrl)) config.apiUrl = ApiUrl;
        }

        public override string ToString() =>
            $"broker {MqttHost ?? "(config)"}:{MqttPort?.ToString() ?? "(config)"}, api {ApiUrl ?? "(config)"}, " +
            $"mqtt password {(string.IsNullOrEmpty(MqttPassword) ? "missing" : "set")}, " +
            $"sim token {(string.IsNullOrEmpty(SimControlToken) ? "missing" : "set")}, " +
            $"operator {(string.IsNullOrEmpty(OperatorPassword) ? "missing" : "set")}, " +
            $"profile {Profile ?? "(scene)"}";
    }
}
