using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Vehicles;
using UnityEngine;
using UnityEngine.Rendering.Universal;

namespace SmartParkingSim.Lot
{
    public sealed class LotScene
    {
        public Transform Root;
        public GameObject Ground;
        public readonly Dictionary<string, Transform> BarrierArms = new Dictionary<string, Transform>();
        public readonly Dictionary<int, Camera> Cameras = new Dictionary<int, Camera>();
        public readonly Dictionary<string, Transform> SonarMounts = new Dictionary<string, Transform>();
    }

    /// <summary>
    /// Builds the whole lot from LotData under one root, at Play or for the
    /// editor preview (spec 2026-10-05 section 4.1). Only the ground has a
    /// collider: the sonar's echo from an empty bay is the ground at 2.40 m, and
    /// nothing decorative may return one.
    /// </summary>
    public static class LotBuilder
    {
        public const string RootName = "Lot";
        public const float OpenArmAngle = 80f;
        /// <summary>The z of the central road's centre line (the lane), where vehicles drive east.</summary>
        public static float CentralRoadZ => LotData.Features.First(f => f.Kind == "lane").Points[1].y;

        public static LotScene Build(Transform parent = null)
        {
            var scene = new LotScene();
            var root = new GameObject(RootName);
            if (parent != null) root.transform.SetParent(parent, false);
            scene.Root = root.transform;

            BuildGround(scene);
            BuildFeatures(scene);
            BuildBays(scene);
            BuildGates(scene);
            BuildCameras(scene);
            BuildSonars(scene);
            BuildBoard(scene);
            if (Object.FindFirstObjectByType<Light>() == null) BuildSun(scene);
            // A lot built in the editor or a test is in the physics world at once; EditMode runs no physics step.
            Physics.SyncTransforms();
            return scene;
        }

        private static Transform Group(LotScene scene, string name)
        {
            var group = new GameObject(name).transform;
            group.SetParent(scene.Root, false);
            return group;
        }

        private static GameObject Box(Transform parent, string name, Vector3 centre, Vector3 size, Color colour,
                                      Quaternion? rotation = null)
        {
            var box = GameObject.CreatePrimitive(PrimitiveType.Cube);
            box.name = name;
            box.transform.SetParent(parent, false);
            box.transform.localPosition = centre;
            box.transform.localRotation = rotation ?? Quaternion.identity;
            box.transform.localScale = size;
            box.GetComponent<Renderer>().sharedMaterial = VehicleFactory.MaterialFor(colour);
            VehicleFactory.DestroyNow(box.GetComponent<Collider>());
            return box;
        }

        private static void Strip(Transform parent, string name, Vector2 from, Vector2 to, float width, float y, Color colour)
        {
            Vector2 along = to - from;
            Quaternion rotation = Quaternion.LookRotation(LotMath.ToWorld(along.normalized));
            Box(parent, name, LotMath.ToWorld((from + to) / 2f, y), new Vector3(width, 0.004f, along.magnitude),
                colour, rotation);
        }

        private static void BuildGround(LotScene scene)
        {
            IEnumerable<Vector2> points = LotData.Bays.SelectMany(b => b.Polygon)
                .Concat(LotData.Features.SelectMany(f => f.Points));
            float minX = points.Min(p => p.x) - 10f, maxX = points.Max(p => p.x) + 10f;
            float minZ = points.Min(p => p.y) - 10f, maxZ = points.Max(p => p.y) + 10f;
            var ground = GameObject.CreatePrimitive(PrimitiveType.Cube);
            ground.name = "Ground";
            ground.transform.SetParent(scene.Root, false);
            ground.transform.localPosition = new Vector3((minX + maxX) / 2f, -0.05f, (minZ + maxZ) / 2f);
            ground.transform.localScale = new Vector3(maxX - minX, 0.1f, maxZ - minZ);
            ground.GetComponent<Renderer>().sharedMaterial = VehicleFactory.MaterialFor(new Color(0.30f, 0.34f, 0.30f));
            scene.Ground = ground;
        }

        private static void BuildFeatures(LotScene scene)
        {
            Transform features = Group(scene, "Features");
            var colours = new Dictionary<string, Color>
            {
                ["plaza"] = new Color(0.62f, 0.62f, 0.60f),
                ["road"] = new Color(0.22f, 0.23f, 0.25f),
                ["aisle"] = new Color(0.40f, 0.41f, 0.43f),
            };
            var heights = new Dictionary<string, float> { ["plaza"] = 0.002f, ["road"] = 0.004f, ["aisle"] = 0.006f };
            foreach (FeatureData feature in LotData.Features)
            {
                if (feature.Kind == "lane")
                {
                    BuildLane(features, feature);
                    continue;
                }
                float minX = feature.Points.Min(p => p.x), maxX = feature.Points.Max(p => p.x);
                float minZ = feature.Points.Min(p => p.y), maxZ = feature.Points.Max(p => p.y);
                Box(features, feature.Label, new Vector3((minX + maxX) / 2f, heights[feature.Kind], (minZ + maxZ) / 2f),
                    new Vector3(maxX - minX, 0.004f, maxZ - minZ), colours[feature.Kind]);
            }
        }

        /// <summary>The lane's centre line, with a chevron every 6 m pointing the way traffic drives.</summary>
        private static void BuildLane(Transform parent, FeatureData lane)
        {
            var yellow = new Color(0.95f, 0.80f, 0.20f);
            for (int i = 0; i < lane.Points.Length - 1; i++)
            {
                Vector2 from = lane.Points[i], to = lane.Points[i + 1];
                Strip(parent, $"Lane {i}", from, to, 0.12f, 0.010f, yellow);
                Vector2 direction = (to - from).normalized;
                for (float distance = 3f; distance < (to - from).magnitude - 1f; distance += 6f)
                {
                    Vector2 tip = from + direction * distance;
                    foreach (float side in new[] { -1f, 1f })
                    {
                        Vector2 wing = (Vector2)(Quaternion.Euler(0f, 0f, side * 145f) * direction);
                        Strip(parent, $"Chevron {i}", tip, tip + wing * 0.8f, 0.12f, 0.010f, yellow);
                    }
                }
            }
        }

        private static void BuildBays(LotScene scene)
        {
            Transform bays = Group(scene, "Bays");
            foreach (BayData bay in LotData.Bays)
            {
                var marking = new GameObject($"Bay {bay.Code}").transform;
                marking.SetParent(bays, false);
                for (int i = 0; i < 4; i++)
                    Strip(marking, "Line", bay.Polygon[i], bay.Polygon[(i + 1) % 4], 0.06f, 0.012f, Color.white);
            }
        }

        private static void BuildGates(LotScene scene)
        {
            Transform gates = Group(scene, "Gates");
            foreach (GateData gate in LotData.Gates)
            {
                // The arm spans the lane's centre line, where vehicles drive; it
                // rises about the lane's direction (z), tip first.
                float armLength = gate.Accepts == "motorbike" ? 2.0f : 3.5f;
                var housingAt = new Vector3(gate.Barrier.x - armLength / 2f - 0.3f, 0f, gate.Barrier.y);
                Box(gates, $"Barrier housing {gate.NodeId}", housingAt + new Vector3(0f, 0.55f, 0f),
                    new Vector3(0.4f, 1.1f, 0.4f), new Color(0.85f, 0.85f, 0.88f));
                var pivot = new GameObject($"Barrier arm {gate.NodeId}").transform;
                pivot.SetParent(gates, false);
                pivot.localPosition = housingAt + new Vector3(0.2f, 1.0f, 0f);
                Box(pivot, "Arm", new Vector3(armLength / 2f, 0f, 0f), new Vector3(armLength, 0.08f, 0.08f),
                    new Color(0.85f, 0.15f, 0.15f));
                scene.BarrierArms[gate.NodeId] = pivot;
            }
        }

        private static void BuildCameras(LotScene scene)
        {
            Transform cameras = Group(scene, "Cameras");
            var steel = new Color(0.55f, 0.57f, 0.60f);
            foreach (CameraRig rig in LotData.Cameras)
            {
                var cameraObject = new GameObject($"Camera zone {rig.ZoneId}");
                cameraObject.transform.SetParent(cameras, false);
                cameraObject.transform.position = rig.Position;
                cameraObject.transform.rotation = Quaternion.LookRotation(rig.Forward, rig.Up);
                var camera = cameraObject.AddComponent<Camera>();
                camera.enabled = false;
                camera.fieldOfView = rig.VerticalFov;
                camera.aspect = rig.Width / (float)rig.Height;
                camera.nearClipPlane = 0.1f;
                camera.farClipPlane = 80f;
                UniversalAdditionalCameraData data = camera.GetUniversalAdditionalCameraData();
                data.renderPostProcessing = false;
                data.antialiasing = AntialiasingMode.None;
                scene.Cameras[rig.ZoneId] = camera;

                // The pole stands clear of every aisle and outside the camera's
                // view, with an arm out to the camera just above it: beyond the
                // finger's far end for a nadir camera, behind the camera and past
                // the far row's back line for a car-row camera.
                bool nadir = Vector3.Angle(rig.Forward, Vector3.down) < 1f;
                Vector3 away = nadir
                    ? new Vector3(0f, 0f, rig.Position.z < CentralRoadZ ? -3.1f : 3.1f)
                    : -new Vector3(rig.Forward.x, 0f, rig.Forward.z).normalized * 6.5f;
                Vector3 polePlan = rig.Position + away;
                Box(cameras, $"Camera arm {rig.ZoneId}",
                    new Vector3(rig.Position.x + away.x / 2f, rig.Position.y + 0.1f, rig.Position.z + away.z / 2f),
                    new Vector3(0.08f, 0.08f, away.magnitude), steel, Quaternion.LookRotation(away.normalized));
                Box(cameras, $"Camera pole {rig.ZoneId}",
                    new Vector3(polePlan.x, rig.Position.y / 2f, polePlan.z),
                    new Vector3(0.12f, rig.Position.y + 0.2f, 0.12f), steel);
            }
        }

        private static void BuildSonars(LotScene scene)
        {
            Transform sonars = Group(scene, "Sonars");
            foreach (SonarMount mount in LotData.SonarMounts)
            {
                var sensor = new GameObject($"Sonar {mount.BayCode}").transform;
                sensor.SetParent(sonars, false);
                sensor.position = mount.Position;
                Box(sensor, "Body", new Vector3(0f, 0.04f, 0f), new Vector3(0.08f, 0.05f, 0.08f), new Color(0.2f, 0.4f, 0.8f));
                // The overhead frame the sensor hangs from, along the row (doc 07 U7).
                Box(sensor, "Frame", new Vector3(0f, 0.09f, 0f), new Vector3(0.05f, 0.05f, 1.0f), new Color(0.7f, 0.7f, 0.7f));
                scene.SonarMounts[mount.BayCode] = sensor;
            }
        }

        private static void BuildBoard(LotScene scene)
        {
            // On the entry plaza's west edge, facing the arriving traffic.
            GateData entry = LotData.Gates.First(g => g.NodeId == "gate-moto-in");
            Box(scene.Root, "LED board", new Vector3(entry.LaneX0 - 0.6f, 2.5f, entry.Barrier.y + 1.0f),
                new Vector3(0.1f, 1.0f, 2.0f), new Color(0.05f, 0.05f, 0.06f));
        }

        private static void BuildSun(LotScene scene)
        {
            var sun = new GameObject("Sun").AddComponent<Light>();
            sun.type = LightType.Directional;
            sun.intensity = 1.2f;
            sun.transform.SetParent(scene.Root, false);
            sun.transform.rotation = Quaternion.Euler(55f, -30f, 0f);
        }
    }
}
