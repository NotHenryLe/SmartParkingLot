using SmartParkingSim.Generated;

namespace SmartParkingSim.Core
{
    /// <summary>The topic tree, from the generated sp_schemas.topics templates.</summary>
    public static class MqttTopics
    {
        public static string GateEvent(string gateId) => LotData.Topics.GateEvent.Replace("{gate_id}", gateId);
        public static string GateCard(string gateId) => LotData.Topics.GateCard.Replace("{gate_id}", gateId);
        public static string GateStatus(string gateId) => LotData.Topics.GateStatus.Replace("{gate_id}", gateId);
        public static string GateCmd(string gateId) => LotData.Topics.GateCmd.Replace("{gate_id}", gateId);
        public static string ZoneSlots(int zoneId) => LotData.Topics.ZoneSlots.Replace("{zone_id}", zoneId.ToString());
        public static string ZoneConfig(int zoneId) => LotData.Topics.ZoneConfig.Replace("{zone_id}", zoneId.ToString());
        public static string SensorReadings(string nodeId) => LotData.Topics.SensorReadings.Replace("{node_id}", nodeId);
        public static string NodeHealth(string nodeId) => LotData.Topics.NodeHealth.Replace("{node_id}", nodeId);
        public static string NodeCmd(string nodeId) => LotData.Topics.NodeCmd.Replace("{node_id}", nodeId);

        /// <summary>MQTT filter matching: '+' one level, '#' the rest.</summary>
        public static bool Matches(string filter, string topic)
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
    }
}
