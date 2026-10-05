using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    public class VehicleTests
    {
        private static Bounds BoundsOf(GameObject vehicle)
        {
            Renderer[] renderers = vehicle.GetComponentsInChildren<Renderer>();
            Bounds bounds = renderers[0].bounds;
            foreach (Renderer renderer in renderers) bounds.Encapsulate(renderer.bounds);
            return bounds;
        }

        [Test]
        public void Every_car_type_in_the_mix_is_a_light_vehicle_under_the_sonar()
        {
            var rng = new SimRandom(3);
            foreach (Weighted entry in LotData.CarTypeMix)
            {
                VehicleSpec spec = VehicleCatalog.For("car", entry.Value, rng);
                Assert.LessOrEqual(spec.Length, 5.4f, entry.Value);
                Assert.LessOrEqual(spec.Width, 2.0f, entry.Value);
                Assert.Less(spec.Height, 2.4f - 0.05f, $"{entry.Value} must pass under the sonar frame");
            }
        }

        [Test]
        public void A_built_car_has_its_catalog_size()
        {
            VehicleSpec spec = VehicleCatalog.For("car", "pickup", new SimRandom(1));
            GameObject car = VehicleFactory.Build(spec, Color.white, "Pickup");
            try
            {
                Bounds bounds = BoundsOf(car);
                Assert.AreEqual(spec.Height, bounds.max.y, 0.02f);
                Assert.AreEqual(spec.Length, bounds.size.z, 0.05f);
                Assert.IsTrue(car.GetComponentsInChildren<Transform>().All(t => t.gameObject.layer == VehicleFactory.VehicleLayer));
            }
            finally
            {
                VehicleFactory.DestroyNow(car);
            }
        }

        [Test]
        public void A_built_motorbike_has_its_saddle_and_handlebar_where_the_sonar_expects_them()
        {
            VehicleSpec spec = VehicleCatalog.For("motorbike", "scooter", new SimRandom(1));
            GameObject bike = VehicleFactory.Build(spec, Color.red, "Scooter");
            try
            {
                Collider saddle = bike.GetComponentsInChildren<Collider>().Single(c => c.name == "Saddle");
                Collider handlebar = bike.GetComponentsInChildren<Collider>().Single(c => c.name == "Handlebar");
                Assert.AreEqual(VehicleCatalog.SaddleHeight, saddle.bounds.max.y, 0.01f);
                Assert.AreEqual(spec.Height, handlebar.bounds.max.y, 0.01f);
                Assert.IsFalse(bike.GetComponentsInChildren<Collider>().Any(c => c.name.StartsWith("Wheel")));
            }
            finally
            {
                VehicleFactory.DestroyNow(bike);
            }
        }

        [Test]
        public void An_obstacle_is_on_its_own_layer()
        {
            GameObject bin = VehicleFactory.BuildObstacle("Bin");
            try
            {
                Assert.IsTrue(bin.GetComponentsInChildren<Transform>().All(t => t.gameObject.layer == VehicleFactory.ObstacleLayer));
                Assert.AreNotEqual(VehicleFactory.VehicleLayer, VehicleFactory.ObstacleLayer);
            }
            finally
            {
                VehicleFactory.DestroyNow(bin);
            }
        }

        [Test]
        public void Hex_colours_parse()
        {
            Assert.AreEqual(new Color32(0xF2, 0xF4, 0xF7, 0xFF), (Color32)VehicleFactory.ParseHex("#F2F4F7"));
        }
    }
}
