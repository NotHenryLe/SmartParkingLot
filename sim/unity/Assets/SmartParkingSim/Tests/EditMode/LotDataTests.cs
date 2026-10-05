using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Generated;

namespace SmartParkingSim.Tests
{
    public class LotDataTests
    {
        [Test]
        public void The_lot_is_sixty_bays_in_seven_zones()
        {
            Assert.AreEqual(60, LotData.Bays.Length);
            Assert.AreEqual(50, LotData.Bays.Count(b => b.Accepts == "motorbike"));
            Assert.AreEqual(10, LotData.Bays.Count(b => b.Accepts == "car"));
            Assert.AreEqual(7, LotData.Zones.Length);
            Assert.AreEqual(7, LotData.Cameras.Length);
            Assert.AreEqual(4, LotData.Gates.Length);
        }

        [Test]
        public void Fourteen_of_the_fifteen_nodes_are_simulated()
        {
            Assert.AreEqual(15, LotData.Nodes.Length);
            Assert.AreEqual(14, LotData.Nodes.Count(n => n.Kind != "board"));
        }

        [Test]
        public void Every_bay_has_one_sonar_inside_it()
        {
            Assert.AreEqual(60, LotData.SonarMounts.Length);
            foreach (var bay in LotData.Bays)
            {
                var mount = LotData.SonarMounts.Single(m => m.BayCode == bay.Code);
                Assert.AreEqual(bay.SonarNodeId, mount.NodeId, bay.Code);
                Assert.AreEqual(bay.SonarIndex, mount.Index, bay.Code);
                Assert.That(mount.Position.x, Is.InRange(bay.MinX, bay.MaxX), bay.Code);
                Assert.That(mount.Position.z, Is.InRange(bay.MinZ, bay.MaxZ), bay.Code);
                Assert.AreEqual(2.4f, mount.Position.y, 1e-4f, bay.Code);
            }
        }

        [Test]
        public void The_cars_are_light_vehicles_only()
        {
            Assert.IsFalse(LotData.CarTypeMix.Any(w => w.Value == "truck"));
            Assert.IsFalse(LotData.Fleet.Any(v => v.VehicleType == "truck"));
        }

        [Test]
        public void Topic_templates_carry_their_placeholders()
        {
            StringAssert.Contains("{gate_id}", LotData.Topics.GateEvent);
            StringAssert.Contains("{zone_id}", LotData.Topics.ZoneSlots);
            StringAssert.Contains("{node_id}", LotData.Topics.NodeHealth);
        }
    }
}
