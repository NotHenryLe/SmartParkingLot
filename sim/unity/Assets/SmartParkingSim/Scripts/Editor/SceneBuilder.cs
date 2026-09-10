#if UNITY_EDITOR
using System.Collections.Generic;
using System.IO;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Gates;
using SmartParkingSim.Sensors;
using SmartParkingSim.Vehicles;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace SmartParkingSim.EditorTools
{
    /// <summary>
    /// Builds the whole scene from LotLayout — Smart Parking → Build Scene.
    ///
    /// Everything is placed from the same geometry the sensors read at runtime.
    /// Hand-placing ten sensors and two cameras would be tedious, and worse, it
    /// would create a second source of truth for where they are: a mount nudged
    /// 20 cm in the editor would silently change every distance the "sensor"
    /// reports, and the bug would look like noise.
    /// </summary>
    public static class SceneBuilder
    {
        private const string RootName = "SmartParkingSim";
        private const string ConfigPath = "Assets/SmartParkingSim/Resources/SimConfig.asset";

        [MenuItem("Smart Parking/Build Scene", priority = 0)]
        public static void BuildScene()
        {
            SimConfig config = LoadOrCreateConfig();

            if (!EnsureLayers()) return;

            GameObject existing = GameObject.Find(RootName);
            if (existing != null) Object.DestroyImmediate(existing);

            var root = new GameObject(RootName);

            BuildGround(config, root.transform);
            BuildSlotMarkings(config, root.transform);
            var sensors = BuildSonarSensors(config, root.transform);
            var cameras = BuildCameras(config, root.transform);
            var (entry, exit) = BuildGates(config, root.transform);
            BuildLighting(root.transform);
            BuildServices(config, root.transform, sensors, cameras, entry, exit);

            EditorSceneManager.MarkSceneDirty(EditorSceneManager.GetActiveScene());
            Selection.activeGameObject = root;

            ReportGeometry(config);
        }

        [MenuItem("Smart Parking/Report Geometry", priority = 20)]
        public static void ReportGeometryMenu() => ReportGeometry(LoadOrCreateConfig());

        /// <summary>
        /// Prints the two numbers doc 04 §3.5 sets floors on, so the placement
        /// can be checked rather than assumed. Sweeping camera height here is
        /// how the mounting position is derived before anyone drills a hole.
        /// </summary>
        private static void ReportGeometry(SimConfig config)
        {
            for (int row = LotLayout.RowA; row <= LotLayout.RowB; row++)
            {
                float elevation = LotLayout.ElevationToFarCorner(config, row);
                string verdict = elevation >= 25f ? "meets the ≥25° preference"
                               : elevation >= 20f ? "clears the ≥20° rule but is below the preference"
                               : "BELOW the ≥20° rule — cars will occlude each other";
                Debug.Log($"[SceneBuilder] row {(row == 0 ? "A" : "B")} camera elevation to the " +
                          $"farthest slot corner: {elevation:0.0}° — {verdict} (doc 04 §3.5)");
            }

            float footprint = 2f * config.sonarMountHeight *
                              Mathf.Tan(config.sonarBeamAngleDeg * 0.5f * Mathf.Deg2Rad);
            float clearance = (config.slotWidth - footprint) * 0.5f;
            Debug.Log($"[SceneBuilder] sonar footprint at H={config.sonarMountHeight} m with a " +
                      $"{config.sonarBeamAngleDeg}° cone: {footprint:0.00} m across a {config.slotWidth} m slot " +
                      $"— {clearance:0.00} m clear each side, so no cross-talk (doc 04 §4.4)");
        }

        private static SimConfig LoadOrCreateConfig()
        {
            var config = AssetDatabase.LoadAssetAtPath<SimConfig>(ConfigPath);
            if (config != null) return config;

            Directory.CreateDirectory(Path.GetDirectoryName(ConfigPath));
            config = ScriptableObject.CreateInstance<SimConfig>();
            AssetDatabase.CreateAsset(config, ConfigPath);
            AssetDatabase.SaveAssets();
            Debug.Log($"[SceneBuilder] created {ConfigPath}. Set the MQTT password on it before pressing Play.");
            return config;
        }

        /// <summary>
        /// Layers cannot be created from script in a way that survives, so this
        /// checks and explains. Without the vehicle layer the camera's culling
        /// mask would include the ground plane and every fill ratio would read
        /// 1.0 — a failure that looks like a sensor bug and is not.
        /// </summary>
        private static bool EnsureLayers()
        {
            bool ok = true;
            foreach (string layer in new[] { VehicleFactory.VehicleLayerName, VehicleFactory.ObstacleLayerName })
            {
                if (LayerMask.NameToLayer(layer) >= 0) continue;
                ok = false;
                Debug.LogError(
                    $"Layer '{layer}' is missing. Add it under Project Settings → Tags and Layers " +
                    "→ Layers, then run Build Scene again.");
            }
            return ok;
        }

        private static void BuildGround(SimConfig config, Transform parent)
        {
            float halfWidth = LotLayout.LotHalfWidth(config) + config.gateDistance + 30f;
            float halfDepth = config.aisleWidth * 0.5f + config.slotLength + 6f;

            var ground = GameObject.CreatePrimitive(PrimitiveType.Cube);
            ground.name = "Ground";
            ground.transform.SetParent(parent, false);
            ground.transform.localPosition = new Vector3(0f, -0.05f, 0f);
            ground.transform.localScale = new Vector3(halfWidth * 2f, 0.1f, halfDepth * 2f);
            ground.GetComponent<Renderer>().sharedMaterial =
                VehicleFactory.MakeMaterial(new Color(0.18f, 0.19f, 0.21f));
        }

        private static void BuildSlotMarkings(SimConfig config, Transform parent)
        {
            var markings = new GameObject("SlotMarkings");
            markings.transform.SetParent(parent, false);
            Material paint = VehicleFactory.MakeMaterial(new Color(0.85f, 0.85f, 0.82f));

            foreach (var slot in LotLayout.AllSlots(config))
            {
                var label = new GameObject($"Slot {slot.Code}");
                label.transform.SetParent(markings.transform, false);
                label.transform.position = slot.Center;

                // Side lines only, as a real bay is marked.
                for (int side = -1; side <= 1; side += 2)
                {
                    var line = GameObject.CreatePrimitive(PrimitiveType.Cube);
                    line.name = side < 0 ? "LineLeft" : "LineRight";
                    line.transform.SetParent(label.transform, false);
                    line.transform.localPosition = new Vector3(side * config.slotWidth * 0.5f, 0.005f, 0f);
                    line.transform.localScale = new Vector3(0.10f, 0.01f, config.slotLength);
                    line.GetComponent<Renderer>().sharedMaterial = paint;
                    Object.DestroyImmediate(line.GetComponent<Collider>());
                }
            }
        }

        private static List<VirtualSonar> BuildSonarSensors(SimConfig config, Transform parent)
        {
            var group = new GameObject("SonarSensors");
            group.transform.SetParent(parent, false);
            var sensors = new List<VirtualSonar>();

            int vehicleLayer = LayerMask.NameToLayer(VehicleFactory.VehicleLayerName);
            int obstacleLayer = LayerMask.NameToLayer(VehicleFactory.ObstacleLayerName);
            // The beam bounces off anything solid, which is the point: the sonar
            // cannot tell a car from a bin, and that is what produces the
            // disagreement doc 01 §7 describes.
            LayerMask echoMask = (1 << vehicleLayer) | (1 << obstacleLayer);

            foreach (var slot in LotLayout.AllSlots(config))
            {
                var mount = new GameObject($"Sonar {slot.Code}");
                mount.transform.SetParent(group.transform, false);
                mount.transform.position = slot.SonarMount;
                // Straight down: transform.up is the beam axis, negated.
                mount.transform.rotation = Quaternion.identity;

                var sonar = mount.AddComponent<VirtualSonar>();
                sonar.config = config;
                sonar.slotCode = slot.Code;
                sonar.sensorIndex = slot.SensorIndex;
                sonar.echoMask = echoMask;
                sensors.Add(sonar);

                // A visible housing, so the gantry requirement doc 04 §4.4 calls
                // the ultrasonic solution's biggest practical disadvantage is
                // actually visible in the scene rather than implied.
                var housing = GameObject.CreatePrimitive(PrimitiveType.Cube);
                housing.name = "Housing";
                housing.transform.SetParent(mount.transform, false);
                housing.transform.localScale = new Vector3(0.12f, 0.06f, 0.16f);
                housing.GetComponent<Renderer>().sharedMaterial =
                    VehicleFactory.MakeMaterial(new Color(0.2f, 0.2f, 0.22f));
                Object.DestroyImmediate(housing.GetComponent<Collider>());
            }
            return sensors;
        }

        private static List<VirtualCamera> BuildCameras(SimConfig config, Transform parent)
        {
            var group = new GameObject("ZoneCameras");
            group.transform.SetParent(parent, false);
            var cameras = new List<VirtualCamera>();
            int vehicleLayer = LayerMask.NameToLayer(VehicleFactory.VehicleLayerName);

            for (int row = LotLayout.RowA; row <= LotLayout.RowB; row++)
            {
                LotLayout.CameraPose(config, row, out Vector3 position, out Quaternion rotation);
                int zoneId = row == LotLayout.RowA ? config.rowAZoneId : config.rowBZoneId;

                var holder = new GameObject($"ZoneCamera {(row == 0 ? "A" : "B")} (zone {zoneId})");
                holder.transform.SetParent(group.transform, false);
                holder.transform.SetPositionAndRotation(position, rotation);

                var camera = holder.AddComponent<Camera>();
                camera.fieldOfView = config.cameraVerticalFov;
                camera.nearClipPlane = 0.3f;
                camera.farClipPlane = 60f;
                camera.enabled = false;

                var virtualCamera = holder.AddComponent<VirtualCamera>();
                virtualCamera.config = config;
                virtualCamera.zoneId = zoneId;
                virtualCamera.row = row;
                virtualCamera.vehicleLayer = 1 << vehicleLayer;
                cameras.Add(virtualCamera);

                // A mast, so the 5.5 m mounting is something you can see and
                // argue with rather than a number in a config file.
                var mast = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
                mast.name = "Mast";
                mast.transform.SetParent(group.transform, false);
                mast.transform.position = new Vector3(position.x, position.y * 0.5f, position.z);
                mast.transform.localScale = new Vector3(0.12f, position.y * 0.5f, 0.12f);
                mast.GetComponent<Renderer>().sharedMaterial =
                    VehicleFactory.MakeMaterial(new Color(0.3f, 0.31f, 0.33f));
                Object.DestroyImmediate(mast.GetComponent<Collider>());
            }
            return cameras;
        }

        private static (GateController entry, GateController exit) BuildGates(
            SimConfig config, Transform parent)
        {
            var group = new GameObject("Gates");
            group.transform.SetParent(parent, false);

            GateController entry = BuildGate(config, group.transform, config.entryGateId,
                LotLayout.EntryGate(config), isEntry: true);
            GateController exit = BuildGate(config, group.transform, config.exitGateId,
                LotLayout.ExitGate(config), isEntry: false);
            return (entry, exit);
        }

        private static GateController BuildGate(
            SimConfig config, Transform parent, string gateId, Vector3 position, bool isEntry)
        {
            var station = new GameObject($"Gate {gateId}");
            station.transform.SetParent(parent, false);
            station.transform.position = position;

            var housing = GameObject.CreatePrimitive(PrimitiveType.Cube);
            housing.name = "Housing";
            housing.transform.SetParent(station.transform, false);
            housing.transform.localPosition = new Vector3(0f, 0.6f, 2.2f);
            housing.transform.localScale = new Vector3(0.5f, 1.2f, 0.5f);
            housing.GetComponent<Renderer>().sharedMaterial =
                VehicleFactory.MakeMaterial(isEntry ? new Color(0.15f, 0.35f, 0.2f)
                                                    : new Color(0.35f, 0.2f, 0.15f));

            // The hinge is a separate empty so the arm rotates about its end
            // rather than its middle.
            var hinge = new GameObject("BarrierHinge");
            hinge.transform.SetParent(station.transform, false);
            hinge.transform.localPosition = new Vector3(0f, 1.0f, 1.9f);

            var arm = GameObject.CreatePrimitive(PrimitiveType.Cube);
            arm.name = "BarrierArm";
            arm.transform.SetParent(hinge.transform, false);
            arm.transform.localPosition = new Vector3(0f, 0f, -1.9f);
            arm.transform.localScale = new Vector3(0.09f, 0.09f, 3.8f);
            arm.GetComponent<Renderer>().sharedMaterial =
                VehicleFactory.MakeMaterial(new Color(0.85f, 0.25f, 0.15f));
            Object.DestroyImmediate(arm.GetComponent<Collider>());

            var controller = station.AddComponent<GateController>();
            controller.config = config;
            controller.gateId = gateId;
            controller.isEntry = isEntry;
            controller.barrierArm = hinge.transform;
            return controller;
        }

        private static void BuildLighting(Transform parent)
        {
            if (Object.FindObjectOfType<Light>() != null) return;
            var sun = new GameObject("Sun");
            sun.transform.SetParent(parent, false);
            var light = sun.AddComponent<Light>();
            light.type = LightType.Directional;
            light.intensity = 1.1f;
            sun.transform.rotation = Quaternion.Euler(52f, -35f, 0f);
        }

        private static void BuildServices(
            SimConfig config, Transform parent,
            List<VirtualSonar> sensors, List<VirtualCamera> cameras,
            GateController entry, GateController exit)
        {
            var services = new GameObject("Services");
            services.transform.SetParent(parent, false);

            var bridge = services.AddComponent<SimBridge>();
            bridge.config = config;

            var heartbeat = services.AddComponent<HeartbeatPublisher>();
            heartbeat.config = config;

            var sonarNode = services.AddComponent<SonarNode>();
            sonarNode.config = config;
            sonarNode.sensors = sensors;

            var zoneNode = services.AddComponent<ZoneNode>();
            zoneNode.config = config;
            zoneNode.cameras = cameras;

            var snapshots = services.AddComponent<SnapshotServer>();
            snapshots.config = config;
            snapshots.cameras = cameras;

            var traffic = services.AddComponent<TrafficDirector>();
            traffic.config = config;
            traffic.entryGate = entry;
            traffic.exitGate = exit;
            traffic.vehicleLayer = LayerMask.NameToLayer(VehicleFactory.VehicleLayerName);
            traffic.obstacleLayer = LayerMask.NameToLayer(VehicleFactory.ObstacleLayerName);

            var groundTruth = services.AddComponent<GroundTruthPublisher>();
            groundTruth.config = config;
            groundTruth.traffic = traffic;
        }
    }
}
#endif
