using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Sensors;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Spec 2026-10-05 sections 5.3, 6.2 and 6.3: the guard, liveness, ground truth, the wire format.</summary>
    public class BridgeTests
    {
        private static readonly DateTime Ts = new DateTime(2026, 10, 6, 0, 0, 0, DateTimeKind.Utc);
        private static readonly string[] Own = { "zone-m-1", "sonar-m1" };
        private const string Online = "{\"node_id\": \"zone-m-1\", \"online\": true}";

        [Test]
        public void ReleaseOutcomeMapsTheBackendsAnswers()
        {
            // Spec 6.9 (R11): 200 released, 409 someone released it first, anything else failed.
            Assert.AreEqual("released", PlatformApi.ReleaseOutcome(200));
            Assert.AreEqual("already", PlatformApi.ReleaseOutcome(409));
            Assert.AreEqual("failed", PlatformApi.ReleaseOutcome(401));
            Assert.AreEqual("failed", PlatformApi.ReleaseOutcome(503));
        }

        [Test]
        public void Ground_truth_goes_to_the_simulators_route_stamped_at_the_change()
        {
            // The route's token marks the row simulated, so the body carries no sim field; the
            // stamp is the change itself, which the latency is measured from (doc 05 section 4).
            Assert.AreEqual("/api/internal/sim/ground_truth", PlatformApi.GroundTruthPath);
            var seen = new DateTime(2026, 12, 20, 3, 25, 1, 7, DateTimeKind.Utc);
            Assert.AreEqual("{\"slot_code\":\"M1-01\",\"state\":\"occupied\",\"ts\":\"2026-12-20T03:25:01.007Z\"}",
                            PlatformApi.GroundTruthBody("M1-01", SlotState.Occupied, seen));
        }

        [Test]
        public void A_live_heartbeat_from_one_of_its_own_nodes_is_another_simulator()
        {
            var heard = new[] { new HeardHealth("spl/v1/node/zone-m-1/health", false, Online) };
            Assert.AreEqual("zone-m-1", Guard.LiveImpostor(heard, Own));
        }

        [Test]
        public void A_retained_heartbeat_is_a_replay_not_a_publisher()
        {
            var heard = new[] { new HeardHealth("spl/v1/node/zone-m-1/health", true, Online) };
            Assert.IsNull(Guard.LiveImpostor(heard, Own));
        }

        [Test]
        public void Another_nodes_heartbeat_an_offline_will_or_garbage_do_not_count()
        {
            var heard = new[]
            {
                new HeardHealth("spl/v1/node/board-1/health", false, "{\"online\": true}"),
                new HeardHealth("spl/v1/node/sonar-m1/health", false, "{\"online\": false}"),
                new HeardHealth("spl/v1/node/zone-m-1/health", false, "not json"),
            };
            Assert.IsNull(Guard.LiveImpostor(heard, Own));
        }

        [Test]
        public void Every_node_beats_every_five_seconds_retained_except_one_that_is_down()
        {
            var bridge = new RecordingBridge();
            var heartbeats = new Heartbeats(new[] { "gate-moto-in", "sonar-m1" }, bridge, new SimConfig(), new SimRandom(1), 0.0);
            heartbeats.Update(0.0, Ts);
            heartbeats.Update(4.9, Ts);
            Assert.AreEqual(2, bridge.Published.Count);
            Assert.IsTrue(bridge.Published.All(m => m.Retain && ((NodeHealth)m.Payload).online && ((NodeHealth)m.Payload).sim == true));
            bridge.DownNodes.Add("sonar-m1");
            heartbeats.Update(5.0, Ts);
            Assert.AreEqual(3, bridge.Published.Count);
            Assert.AreEqual("spl/v1/node/gate-moto-in/health", bridge.Published[2].Topic);
        }

        [Test]
        public void A_dropout_publishes_the_last_will_itself_falls_silent_and_comes_back()
        {
            var bridge = new RecordingBridge();
            var config = new SimConfig { dropoutEveryMinS = 10f, dropoutEveryMaxS = 10f, dropoutForMinS = 40f, dropoutForMaxS = 40f };
            Action<string, bool> setDown = (node, down) =>
            {
                if (down) bridge.DownNodes.Add(node);
                else bridge.DownNodes.Remove(node);
            };
            var dropouts = new Dropouts(new[] { "sonar-m2" }, bridge, setDown, config, new SimRandom(1));
            dropouts.Start(0.0);
            dropouts.Update(9.0);
            Assert.IsNull(dropouts.Down);
            dropouts.Update(10.0);
            Assert.AreEqual("sonar-m2", dropouts.Down);
            Assert.IsFalse(bridge.IsNodeUp("sonar-m2"));
            RecordingBridge.Message will = bridge.Published.Single();
            Assert.IsTrue(will.Retain);
            Assert.AreEqual("spl/v1/node/sonar-m2/health", will.Topic);
            Assert.AreEqual("{\"online\":false}", SimBridge.Serialize(will.Payload));
            dropouts.Update(50.0);
            Assert.IsNull(dropouts.Down);
            Assert.IsTrue(bridge.IsNodeUp("sonar-m2"));
        }

        [Test]
        public void A_spared_node_stays_up_and_the_others_fall_silent_at_the_same_seconds()
        {
            string[] nodes = LotData.Nodes.Where(n => n.Kind == "zone" || n.Kind == "sonar").Select(n => n.Id).ToArray();
            List<(double at, string node)> Falls(Func<string, bool> spares)
            {
                var bridge = new RecordingBridge();
                var falls = new List<(double, string)>();
                double now = 0.0;
                var dropouts = new Dropouts(nodes, bridge, (node, down) => { if (down) falls.Add((now, node)); },
                                            new SimConfig(), new SimRandom(20261227 + 5), spares);
                dropouts.Start(0.0);
                for (; now < 20000.0; now += 1.0) dropouts.Update(now);
                Assert.AreEqual(falls.Count, bridge.Published.Count, "a spared node publishes no will");
                return falls;
            }
            List<(double at, string node)> all = Falls(null);
            List<(double at, string node)> zones = Falls(node => node.StartsWith("sonar"));
            Assert.Greater(zones.Count, 5);
            Assert.Less(zones.Count, all.Count);
            CollectionAssert.AreEqual(all.Where(f => f.node.StartsWith("zone")), zones);
        }

        [Test]
        public void Ground_truth_is_a_vehicle_centre_inside_the_bay_and_only_changes_are_posted()
        {
            var posted = new List<(string code, string state)>();
            List<BayData> bays = LotData.Bays.Where(b => b.ZoneId == 1).ToList();
            var publisher = new GroundTruthPublisher(bays, (code, state, ts) =>
            {
                posted.Add((code, state));
                return Task.CompletedTask;
            });
            Vector2 inM101 = bays.Single(b => b.Code == "M1-01").Centre;
            publisher.Update(0.0, Ts, new[] { inM101 });
            Assert.AreEqual(10, posted.Count, "every bay once at the start");
            Assert.AreEqual(("M1-01", SlotState.Occupied), posted.Single(p => p.state == SlotState.Occupied));
            posted.Clear();
            publisher.Update(0.5, Ts, new Vector2[0]);
            Assert.IsEmpty(posted, "at most once a second");
            publisher.Update(1.0, Ts, new Vector2[0]);
            CollectionAssert.AreEqual(new[] { ("M1-01", SlotState.Free) }, posted);
        }

        [Test]
        public void Payloads_leave_out_unset_fields_and_stamp_utc_with_a_z()
        {
            Assert.AreEqual("{\"online\":false}", SimBridge.Serialize(new NodeHealth { online = false }));
            string json = SimBridge.Serialize(new GateStatus
            {
                node_id = "gate-car-in",
                ts = new DateTime(2026, 10, 6, 1, 2, 3, 456, DateTimeKind.Utc),
                barrier = BarrierState.Open,
            });
            StringAssert.Contains("\"ts\":\"2026-10-06T01:02:03.456Z\"", json);
            StringAssert.DoesNotContain("null", json);
        }

        [Test]
        public void Each_node_subscribes_to_its_commands_and_a_zone_node_to_its_zones_configs()
        {
            CollectionAssert.AreEquivalent(
                new[] { "spl/v1/node/gate-car-out/cmd", "spl/v1/gate/gate-car-out/cmd" },
                SimBridge.SubscriptionsFor("gate-car-out"));
            CollectionAssert.AreEquivalent(
                new[] { "spl/v1/node/zone-m-1/cmd", "spl/v1/zone/1/config", "spl/v1/zone/2/config" },
                SimBridge.SubscriptionsFor("zone-m-1"));
            CollectionAssert.AreEquivalent(new[] { "spl/v1/node/sonar-c1/cmd" }, SimBridge.SubscriptionsFor("sonar-c1"));
        }
    }
}
