using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    public class LotBuilderTests
    {
        private LotScene _scene;

        [SetUp]
        public void BuildLot() => _scene = LotBuilder.Build();

        [TearDown]
        public void DestroyLot() => VehicleFactory.DestroyNow(_scene.Root.gameObject);

        [Test]
        public void Every_bay_is_marked()
        {
            var bays = _scene.Root.GetComponentsInChildren<Transform>()
                .Where(t => t.name.StartsWith("Bay ")).Select(t => t.name.Substring(4)).ToList();
            CollectionAssert.AreEquivalent(LotData.Bays.Select(b => b.Code), bays);
        }

        [Test]
        public void Every_camera_sits_at_its_generated_rig()
        {
            Assert.AreEqual(7, _scene.Cameras.Count);
            foreach (CameraRig rig in LotData.Cameras)
            {
                Camera camera = _scene.Cameras[rig.ZoneId];
                Assert.Less(Vector3.Distance(rig.Position, camera.transform.position), 1e-3f, $"zone {rig.ZoneId}");
                Assert.Less(Vector3.Angle(rig.Forward, camera.transform.forward), 0.01f, $"zone {rig.ZoneId}");
                Assert.AreEqual(rig.VerticalFov, camera.fieldOfView, 1e-3f);
                Assert.IsFalse(camera.enabled, "cameras render on demand, never every frame");
            }
        }

        [Test]
        public void A_nadir_camera_has_north_at_the_top_of_its_image()
        {
            Camera camera = _scene.Cameras[1];
            Assert.Less(Vector3.Angle(Vector3.forward, camera.transform.up), 0.01f);
        }

        [Test]
        public void Every_sonar_hangs_at_its_mount_and_every_gate_has_an_arm()
        {
            Assert.AreEqual(60, _scene.SonarMounts.Count);
            foreach (SonarMount mount in LotData.SonarMounts)
                Assert.Less(Vector3.Distance(mount.Position, _scene.SonarMounts[mount.BayCode].position), 1e-3f);
            CollectionAssert.AreEquivalent(LotData.Gates.Select(g => g.NodeId), _scene.BarrierArms.Keys);
        }

        [Test]
        public void Only_the_ground_has_a_collider_and_its_top_is_y_0()
        {
            Collider[] colliders = _scene.Root.GetComponentsInChildren<Collider>();
            Assert.AreEqual(1, colliders.Length, string.Join(", ", colliders.Select(c => c.name)));
            Assert.AreEqual(0f, colliders[0].bounds.max.y, 1e-3f);
        }
    }
}
