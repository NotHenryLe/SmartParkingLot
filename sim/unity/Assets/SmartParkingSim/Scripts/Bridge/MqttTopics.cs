namespace SmartParkingSim.Bridge
{
    /// <summary>
    /// The topic tree — doc 06 §5.
    ///
    /// Mirrors platform/shared/sp_schemas/sp_schemas/topics.py. Not generated,
    /// because the tree is a handful of stable strings, but
    /// tools/verify_simbridge.py asserts that every topic this simulator
    /// publishes matches one the ingestor subscribes to. A typo in a topic is
    /// otherwise a silent failure: the publish succeeds, nobody is subscribed,
    /// and the event is gone.
    /// </summary>
    public static class MqttTopics
    {
        public const string Prefix = "spl/v1";

        public static string GateEvent(string gateId) => $"{Prefix}/gate/{gateId}/event";
        public static string GateCard(string gateId) => $"{Prefix}/gate/{gateId}/card";
        public static string GateStatus(string gateId) => $"{Prefix}/gate/{gateId}/status";
        public static string GateCmd(string gateId) => $"{Prefix}/gate/{gateId}/cmd";

        public static string ZoneSlots(int zoneId) => $"{Prefix}/zone/{zoneId}/slots";
        public static string ZoneConfig(int zoneId) => $"{Prefix}/zone/{zoneId}/config";

        public static string SensorReadings(string nodeId) => $"{Prefix}/sensor/{nodeId}/readings";
        public static string NodeHealth(string nodeId) => $"{Prefix}/node/{nodeId}/health";
        public static string NodeCmd(string nodeId) => $"{Prefix}/node/{nodeId}/cmd";
        public static string SlotState(string slotCode) => $"{Prefix}/slot/{slotCode}/state";
        public static string BoardDisplay(string boardId) => $"{Prefix}/board/{boardId}/display";
    }
}
