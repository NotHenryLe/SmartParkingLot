using System;
using SmartParkingSim.Generated;
using UnityEngine;

namespace SmartParkingSim.Core
{
    /// <summary>What hangs over the bays: a box each, or six nodes of ten sensors as before 2026-12-28.</summary>
    public enum SonarModel { Boxes, TenSensorNodes }

    /// <summary>
    /// Every tunable, with the rule each implements. The traffic defaults are the
    /// generated mix (journeys.py); the obstacle and dropout timings are the
    /// mock's (mock_publisher.py); the sensor figures are doc 04's.
    /// Addresses come from LocalSettings, never from here, on a real run.
    /// </summary>
    [Serializable]
    public sealed class SimConfig
    {
        [Header("Run")]
        public int randomSeed = 20261005;

        [Header("Traffic (journeys.py)")]
        public float motorbikeArrivalMeanS = LotData.Mix.MotorbikeArrivalMeanS;
        public float carArrivalMeanS = LotData.Mix.CarArrivalMeanS;
        public float fleetShare = LotData.Mix.FleetShare;
        public float entryReadFailure = LotData.Mix.EntryReadFailure;
        public float tagOnOtherVehicle = LotData.Mix.TagOnOtherVehicle;
        public float exitPlateMismatch = LotData.Mix.ExitPlateMismatch;
        public float swappedVehicle = LotData.Mix.SwappedVehicle;
        public float copiedPlate = LotData.Mix.CopiedPlate;

        [Header("Driving")]
        public float carRoadSpeed = 4f;
        public float carAisleSpeed = 1.5f;
        public float motorbikeRoadSpeed = 3.5f;
        public float motorbikeAisleSpeed = 1.5f;
        /// <summary>Walking pace for the last 2 m into a motorbike bay (parent spec section 9).</summary>
        public float pushSpeed = 1.2f;
        public float carGap = 2f;
        public float motorbikeGap = 1f;
        /// <summary>FR-1.1: presence stable this long before the capture.</summary>
        public float presenceStableS = 0.3f;

        [Header("Obstacles and dropouts (mock_publisher.py)")]
        public bool enableObstacles = true;
        public float obstacleEveryMinS = 300f;
        public float obstacleEveryMaxS = 600f;
        public float obstacleForMinS = 120f;
        public float obstacleForMaxS = 300f;
        public bool enableDropouts = true;
        public float dropoutEveryMinS = 240f;
        public float dropoutEveryMaxS = 420f;
        public float dropoutForMinS = 40f;
        public float dropoutForMaxS = 70f;

        [Header("Ceiling boxes (edge/ceiling_box/bridge)")]
        public SonarModel sonarModel = SonarModel.Boxes;
        public int boxPings = 5;
        public float boxPeriodS = 2f;
        /// <summary>Fewer echoes than this in one measurement is a vote for unknown.</summary>
        public int boxMinEchoes = 3;
        /// <summary>A box that is not heard for this long is lost, and its bay unknown.</summary>
        public float boxSilenceLimitS = 10f;
        /// <summary>
        /// ASSUMED, not measured: the share of the time in which a box is silent, 1.43 %. It is
        /// what a bay had to bear with the ten-sensor nodes, 55 s of silence every 385 s on one
        /// of ten nodes, so that only the size of a failure differs from the earlier runs.
        /// </summary>
        public float boxSilentShare = 1f / 70f;
        public float boxSilentForMinS = 40f;
        public float boxSilentForMaxS = 70f;

        [Header("Sonar (doc 04 sections 4.4-4.5)")]
        public float sonarBeamAngleDeg = 30f;
        public float sonarPingIntervalS = 0.06f;
        /// <summary>Of a node of ten sensors; a box sends boxPings.</summary>
        public int sonarPingsPerSensor = 3;
        public float sonarMinRange = 0.05f;
        public float sonarMaxRange = 4.0f;
        public float sonarNoiseSigma = 0.008f;
        public float sonarDropoutProbability = 0.02f;
        public float sonarScatterAngleDeg = 30f;
        public float sonarScatterProbability = 0.5f;
        public float sonarMountHeight = 2.4f;
        public float sonarOccupiedMargin = 0.5f;
        public float sonarFreeMargin = 0.5f;
        /// <summary>Publish every sweep instead of on change plus keep-alive (short experiments).</summary>
        public bool sonarPublishEverySweep = false;

        [Header("Camera (FR-5.3, FR-5.4)")]
        public float tOccupied = 0.45f;
        public float tFree = 0.25f;
        public float zoneTickS = 2f;
        public int confirmN = 2;
        public int confirmM = 3;
        public float frameHealthMinBrightness = 0.05f;
        /// <summary>A zone whose lens is "covered", to exercise frame health; 0 for none.</summary>
        public int coveredZoneId = 0;

        [Header("Publishing (doc 06 sections 4.3, 5)")]
        public float keepAliveS = 60f;
        public float heartbeatS = 5f;

        [Header("Platform")]
        public string mqttHost = "localhost";
        public int mqttPort = 1883;
        public string apiUrl = "http://localhost:8000";
        public int snapshotPort = 8099;
        public float guardListenS = 8f;
        public float seedCheckS = 10f;

        /// <summary>
        /// The acceptance run's profile (spec section 9.2): cars every 20 s so the
        /// car class fills and a LOT_FULL refusal happens, a 10 % exit mismatch
        /// rate so a hold happens within the run, and a 25 % tag-on-another-vehicle
        /// rate among fleet arrivals so a tag_vehicle_mismatch alert does too (at
        /// the demo's 5 % one is missing from about one 20-minute run in ten).
        /// </summary>
        public static SimConfig Acceptance()
        {
            var config = new SimConfig { carArrivalMeanS = 20f, exitPlateMismatch = 0.10f, tagOnOtherVehicle = 0.25f };
            return config;
        }
    }
}
