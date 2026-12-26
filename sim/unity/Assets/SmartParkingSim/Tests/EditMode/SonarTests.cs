using System;
using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Sensors;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Spec 2026-10-05 sections 5.1 and 8.2; doc 04 sections 4.4 and 4.5.</summary>
    public class SonarTests
    {
        private static readonly DateTime Epoch = new DateTime(2026, 10, 6, 0, 0, 0, DateTimeKind.Utc);
        private readonly List<GameObject> _made = new List<GameObject>();

        private static SimConfig Quiet() => new SimConfig
        {
            sonarNoiseSigma = 0f, sonarDropoutProbability = 0f, sonarScatterProbability = 0f,
        };

        private GameObject Box(Vector3 centre, Vector3 size)
        {
            GameObject box = GameObject.CreatePrimitive(PrimitiveType.Cube);
            box.transform.position = centre;
            box.transform.localScale = size;
            _made.Add(box);
            return box;
        }

        private static float PingAtOrigin()
        {
            Physics.SyncTransforms();
            var mount = new SonarMount("T-01", "sonar-test", 0, new Vector3(0f, 2.4f, 0f));
            return new VirtualSonar(mount, Quiet(), new SimRandom(1)).Ping().Value;
        }

        private static void Run(SonarNode node, double from, double to)
        {
            for (double t = from; t < to; t += 0.05) node.Tick(t, s => Epoch.AddSeconds(s));
        }

        private static List<SonarMount> MountsOfM1() =>
            LotData.SonarMounts.Where(m => m.NodeId == "sonar-m1").ToList();

        [SetUp]
        public void Ground() => Box(new Vector3(0f, -0.05f, 0f), new Vector3(20f, 0.1f, 20f));

        [TearDown]
        public void Clear()
        {
            foreach (GameObject made in _made) VehicleFactory.DestroyNow(made);
            _made.Clear();
        }

        [Test]
        public void The_cone_is_thirteen_rays_with_its_edge_at_half_the_beam_angle()
        {
            List<Vector3> rays = Cone.Directions(Vector3.down, 30f);
            Assert.AreEqual(13, rays.Count);
            List<float> angles = rays.Select(r => Vector3.Angle(Vector3.down, r)).ToList();
            Assert.AreEqual(1, angles.Count(a => a < 0.01f));
            Assert.AreEqual(6, angles.Count(a => Mathf.Abs(a - 7.5f) < 0.01f));
            Assert.AreEqual(6, angles.Count(a => Mathf.Abs(a - 15f) < 0.01f));
        }

        [Test]
        public void A_change_is_confirmed_in_time_for_the_five_second_target()
        {
            var config = new SimConfig();
            double sweep = new SonarSweep(10, config.sonarPingsPerSensor, config.sonarPingIntervalS, 0.0).SweepS;
            Assert.LessOrEqual(sweep, 2.0, "FR-6.8");
            // NFR-1: up to one interval until the change is read, and one more until a second reading agrees.
            Assert.LessOrEqual(2.0 * Math.Max(sweep, config.zoneTickS), 4.0);
        }

        [Test]
        public void The_sweep_is_strict_round_robin_one_sensor_after_another()
        {
            var sweep = new SonarSweep(10, 5, 0.06, 100.0);
            Assert.AreEqual(3.0, sweep.SweepS, 1e-9);
            List<SonarPing> first = sweep.Due(102.999);
            Assert.AreEqual(50, first.Count);
            CollectionAssert.AreEqual(Enumerable.Range(0, 50).Select(k => k / 5), first.Select(p => p.Sensor));
            CollectionAssert.AreEqual(Enumerable.Range(0, 50).Select(k => k % 5), first.Select(p => p.Number));
            Assert.AreEqual(101.14, first[19].At, 1e-9, "sensor 3's last ping");
            SonarPing next = sweep.Due(103.0).Single();
            Assert.AreEqual(0, next.Sensor);
            Assert.AreEqual(103.0, next.At, 1e-9);
        }

        [Test]
        public void A_late_tick_fires_every_missed_ping_once_in_order()
        {
            var sweep = new SonarSweep(10, 5, 0.06, 100.0);
            List<SonarPing> due = sweep.Due(100.5);
            Assert.AreEqual(9, due.Count);
            CollectionAssert.IsOrdered(due.Select(p => p.At));
            Assert.IsEmpty(sweep.Due(100.5));
        }

        [Test]
        public void Over_an_empty_bay_the_sonar_hears_the_floor_at_2_40_m()
        {
            Assert.AreEqual(2.40f, PingAtOrigin(), 1e-3f);
        }

        [Test]
        public void A_box_under_the_sensor_reads_its_top()
        {
            Box(new Vector3(0f, 0.55f, 0f), new Vector3(0.6f, 1.1f, 0.6f));
            Assert.AreEqual(1.30f, PingAtOrigin(), 1e-3f);
        }

        [TestCase(1.10f, TestName = "A handlebar in the next bay stays unseen at 30 degrees")]
        [TestCase(0.78f, TestName = "A saddle in the next bay stays unseen at 30 degrees")]
        [TestCase(0.55f, TestName = "A low scooter in the next bay stays unseen at 30 degrees")]
        public void A_part_in_the_next_bay_stays_unseen(float height)
        {
            // Doc 04 section 4.4: the next bay is along the row (z), and its bike's
            // nearest part is 0.15 m inside its own bay, 0.65 m from this sensor's axis.
            Box(new Vector3(0f, height / 2f, 0.8f), new Vector3(1.0f, height, 0.3f));
            Assert.AreEqual(2.40f, PingAtOrigin(), 1e-3f);
        }

        [Test]
        public void The_cones_outer_ring_hears_a_part_just_inside_its_reach()
        {
            // At the floor the ring at θ/2 reaches 2.4·tan 15° = 0.643 m along the row: a
            // 0.2 m-high face at 0.60 m is inside it, so the nearest echo is that face.
            Box(new Vector3(0f, 0.1f, 0.75f), new Vector3(1.0f, 0.2f, 0.3f));
            Assert.Less(PingAtOrigin(), 2.39f, "the outer ring is cast, not only the axis");
        }

        [Test]
        public void A_node_takes_the_median_rejects_out_of_range_and_confirms_on_two_of_three()
        {
            var bridge = new RecordingBridge();
            var scripted = new[] { new float?[] { 1.5f, 1.7f, 1.55f }, new float?[] { 1.6f, 9.0f, null } };
            var pings = new int[10];
            Func<int, float?> ping = sensor =>
            {
                int number = pings[sensor]++ % 3;
                return sensor < 2 ? scripted[sensor][number] : 2.4f;
            };
            var node = new SonarNode("sonar-m1", MountsOfM1(), ping, Quiet(), bridge, 0.0);
            Run(node, 0.0, 1.8);
            Assert.IsEmpty(bridge.Published, "one sweep confirms nothing");
            Run(node, 1.8, 3.6);
            Assert.AreEqual(SlotState.Occupied, node.StateOf(0));
            List<SensorReadings> messages = bridge.Published.Select(m => (SensorReadings)m.Payload).ToList();
            Assert.AreEqual(10, messages.Count);
            Assert.IsTrue(messages.All(m => m.readings.Count == 1 && m.sim == true));
            SensorReading first = messages[0].readings[0];
            Assert.AreEqual("M1-01", first.slot_id);
            Assert.AreEqual(1550, first.distance_mm, "the median of 1.50, 1.70 and 1.55");
            Assert.AreEqual(SlotState.Occupied, first.raw_state);
            Assert.AreEqual(1600, messages[1].readings[0].distance_mm, "9.0 and the lost echo rejected");
            Assert.AreEqual(1920.0, (messages[0].ts - Epoch).TotalMilliseconds, 1.0, "stamped at its own last ping");
            for (int i = 1; i < messages.Count; i++)
                Assert.AreEqual(180.0, (messages[i].ts - messages[i - 1].ts).TotalMilliseconds, 1.0);
            Assert.IsTrue(bridge.Published.All(m => m.Topic == "spl/v1/sensor/sonar-m1/readings"));
            Assert.IsTrue(bridge.Published.All(m => m.Qos == 1), "a change must outlast a broker restart (NFR-5)");
        }

        [Test]
        public void A_node_publishes_on_change_and_on_its_keep_alive_and_not_while_it_is_down()
        {
            var bridge = new RecordingBridge();
            SimConfig config = Quiet();
            config.keepAliveS = 19f;
            var node = new SonarNode("sonar-m1", MountsOfM1(), _ => 2.4f, config, bridge, 0.0);
            Run(node, 0.0, 23.4);
            Assert.AreEqual(20, bridge.Published.Count, "confirmed at sweep 1, kept alive at sweep 12");
            bridge.DownNodes.Add("sonar-m1");
            Run(node, 23.4, 32.4);
            Assert.AreEqual(20, bridge.Published.Count, "nothing while the node is down");
            bridge.DownNodes.Remove("sonar-m1");
            Run(node, 32.4, 34.2);
            Assert.AreEqual(30, bridge.Published.Count, "every bay again on its first sweep back");
        }
    }
}
