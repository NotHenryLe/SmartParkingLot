using UnityEngine;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// Every tunable in the simulation, in one asset.
    ///
    /// Sensor values are not free parameters: they come from doc 04, and the
    /// tooltips say which rule each one implements. Changing H without changing
    /// the occupied threshold, for example, silently breaks the 0.5 m margin
    /// that makes overhead mounting the right answer.
    /// </summary>
    [CreateAssetMenu(menuName = "Smart Parking/Sim Config", fileName = "SimConfig")]
    public class SimConfig : ScriptableObject
    {
        // ── Broker ──────────────────────────────────────────────────────────
        [Header("MQTT broker")]
        [Tooltip("Host running Mosquitto. 'localhost' when Unity and Docker are on the same machine.")]
        public string mqttHost = "localhost";
        public int mqttPort = 1883;

        [Tooltip("Must match a user in platform/.env MQTT_USERS. The 'simulator' block in mosquitto/acl grants exactly the topics this sim uses.")]
        public string mqttUsername = "simulator";
        public string mqttPassword = "";

        // ── Node identity ───────────────────────────────────────────────────
        [Header("Node ids (must match mosquitto/acl and the seeded nodes table)")]
        public string entryGateId = "gate-in-01";
        public string exitGateId = "gate-out-01";
        public string zoneNodeId = "zone-a-node";
        public string sonarNodeId = "sonar-a";

        [Tooltip("Zone ids as seeded in the platform: row A is zone 1, row B is zone 2.")]
        public int rowAZoneId = 1;
        public int rowBZoneId = 2;

        // ── Lot geometry (doc 04 §4.4) ──────────────────────────────────────
        [Header("Lot geometry")]
        public int slotsPerRow = 5;
        [Tooltip("Doc 04 §4.4: a standard car slot is 2.5 m wide.")]
        public float slotWidth = 2.5f;
        public float slotLength = 5.0f;
        [Tooltip("Gap between the two rows that cars drive along.")]
        public float aisleWidth = 6.0f;
        [Tooltip("Doc 01 §2: the gates sit about 10 m from the lot.")]
        public float gateDistance = 10.0f;

        // ── Ultrasonic (doc 04 §4.1–§4.5) ───────────────────────────────────
        [Header("Ultrasonic sensor")]
        [Tooltip("Doc 04 §4.4: mount height H. Overhead at 2.4 m keeps the worst-case 40° footprint inside the slot.")]
        public float sonarMountHeight = 2.4f;
        [Tooltip("Doc 04 §4.4: sensor sits this far behind the slot's front line, above the bonnet/roof region.")]
        public float sonarSetback = 2.25f;
        [Tooltip("Doc 04 §4.2: full cone angle. 20° is the effective mid-range figure; 40° is the worst case for a large flat target.")]
        public float sonarBeamAngleDeg = 20f;
        [Tooltip("Doc 04 §4.4: occupied when d < H - 0.50 m.")]
        public float sonarOccupiedMargin = 0.50f;
        [Tooltip("Dead band above the occupied threshold, so a roof at exactly the boundary cannot chatter.")]
        public float sonarFreeMargin = 0.30f;
        [Tooltip("Doc 04 §4.5: physical sanity window; readings outside it are discarded.")]
        public float sonarMinRange = 0.05f;
        public float sonarMaxRange = 4.00f;
        [Tooltip("Doc 04 §4.5: 60 ms per sensor, fired strictly round-robin so a stale echo cannot be received by the next sensor.")]
        public float sonarPingIntervalS = 0.060f;
        [Tooltip("Doc 04 §4.5: median-of-5 kills single-ping dropouts.")]
        public int sonarSamplesPerSweep = 5;

        [Header("Ultrasonic fault injection")]
        [Tooltip("Standard deviation of the ranging noise, in metres.")]
        public float sonarNoiseSigma = 0.008f;
        [Tooltip("Probability that a ping returns no echo at all and times out.")]
        [Range(0f, 0.5f)] public float sonarDropoutProbability = 0.02f;
        [Tooltip("FR-6.7: a surface angled away from the sensor scatters the echo. Above this incidence angle the return may be lost.")]
        public float sonarScatterAngleDeg = 30f;
        [Range(0f, 1f)] public float sonarScatterProbability = 0.35f;

        // ── Camera (doc 04 §3.5) ────────────────────────────────────────────
        [Header("Zone camera")]
        [Tooltip("Doc 04 §3.5: 4-6 m. 5.5 m here gives 25° elevation to the farthest slot corner.")]
        public float cameraHeight = 5.5f;
        [Tooltip("Offset from the aisle centre line towards the opposite row.")]
        public float cameraSetback = 2.0f;
        [Tooltip("Vertical FoV. 60° at 16:9 is 91.5° horizontal — the ~90° doc 04 §3.5 specifies for a 2x5 block at 12 m. Do not lower it: a tilted camera covers less of the ground plane than a flat-on calculation suggests, and at 45° the end slots fall outside the frame.")]
        public float cameraVerticalFov = 60f;
        public int cameraWidth = 1280;
        public int cameraHeight_px = 720;
        [Tooltip("Doc 06 §4.3 / doc 01 §6: the slot-monitoring loop ticks every 3 s.")]
        public float zoneTickIntervalS = 3.0f;
        [Tooltip("FR-5.4: occupied at or above this fill ratio.")]
        [Range(0f, 1f)] public float tOccupied = 0.45f;
        [Tooltip("FR-5.4: free at or below this. Between the two the state is held — this is what stops a pedestrian flickering the board.")]
        [Range(0f, 1f)] public float tFree = 0.25f;
        [Tooltip("Doc 04 §3.6: mean frame brightness below this marks the zone's slots UNKNOWN, modelling a covered or failed lens.")]
        [Range(0f, 1f)] public float frameHealthMinBrightness = 0.02f;

        // ── Shared filtering (FR-5.4, doc 01 §5.2) ──────────────────────────
        [Header("State confirmation")]
        [Tooltip("N of the last M ticks must agree before the state changes.")]
        public int confirmN = 2;
        public int confirmM = 3;

        // ── Publishing cadence (doc 06 §4.3) ────────────────────────────────
        [Header("Publishing")]
        [Tooltip("Doc 06 §4.3: emit on state change plus this keep-alive. Emitting every tick is the fastest way to make the database unmanageable.")]
        public float keepAliveS = 60f;
        [Tooltip("Heartbeat interval. The platform's node_offline_after_s is 18 s, sized to tolerate three missed beats at 5 s.")]
        public float heartbeatS = 5f;

        // ── Traffic ─────────────────────────────────────────────────────────
        [Header("Traffic")]
        [Tooltip("Mean seconds between arrivals; inter-arrival times are drawn from an exponential distribution.")]
        public float arrivalMeanS = 45f;
        public float dwellMinS = 90f;
        public float dwellMaxS = 480f;
        [Tooltip("FR-1.5: fraction of captures where the plate cannot be read. The barrier must still open.")]
        [Range(0f, 1f)] public float ocrFailureRate = 0.05f;
        [Tooltip("FR-4.5: fraction of exits where the plate read differs from the entry plate, so the mismatch path is exercised.")]
        [Range(0f, 1f)] public float exitMismatchRate = 0.03f;
        public float vehicleSpeed = 4.0f;
        [Tooltip("FR-1.1: presence must be stable for this long before a capture fires.")]
        public float presenceStableS = 0.3f;
        [Tooltip("Seconds between the capture and the driver reaching the card reader.")]
        public float cardTapDelayMinS = 3f;
        public float cardTapDelayMaxS = 8f;
        [Tooltip("How long a driver waits at a closed barrier before giving up and turning around.")]
        public float barrierWaitTimeoutS = 25f;

        [Header("Obstacles (doc 01 §7)")]
        [Tooltip("A bin or motorbike in an empty slot: the sonar reports occupied, the camera's vehicle mask stays empty. A real disagreement, not a fault.")]
        public bool spawnObstacles = true;
        public float obstacleIntervalMinS = 300f;
        public float obstacleIntervalMaxS = 600f;
        public float obstacleDwellMinS = 120f;
        public float obstacleDwellMaxS = 300f;

        // ── Ground truth ────────────────────────────────────────────────────
        [Header("Ground truth")]
        [Tooltip("The simulator is the only component that knows the true state of every slot. Published as source=ground_truth with sim=true; the evaluation endpoints exclude simulated rows unless asked (include_sim).")]
        public bool publishGroundTruth = true;
        public float groundTruthIntervalS = 20f;

        // ── Snapshot server ─────────────────────────────────────────────────
        [Header("Calibration snapshot server")]
        [Tooltip("Serves the rendered view as JPEG so /admin/zones can draw polygons over the real simulated frame. Set zones.camera_url to http://host.docker.internal:8099/zone/1.jpg when the platform runs in Docker.")]
        public bool serveSnapshots = true;
        public int snapshotPort = 8099;

        // ── Determinism ─────────────────────────────────────────────────────
        [Header("Determinism")]
        [Tooltip("Fixed seed makes a run reproducible, which is the difference between a bug you can show someone and one you cannot.")]
        public int randomSeed = 20260908;

        private static SimConfig _instance;

        /// <summary>
        /// Found in Resources so components work without being wired by hand.
        /// SceneBuilder creates the asset if it is missing.
        /// </summary>
        public static SimConfig Resolve(SimConfig explicitConfig = null)
        {
            if (explicitConfig != null) return explicitConfig;
            if (_instance != null) return _instance;
            _instance = Resources.Load<SimConfig>("SimConfig");
            if (_instance == null)
            {
                Debug.LogWarning(
                    "SimConfig not found in Resources; using defaults. " +
                    "Run Smart Parking → Build Scene to create one.");
                _instance = CreateInstance<SimConfig>();
            }
            return _instance;
        }
    }
}
