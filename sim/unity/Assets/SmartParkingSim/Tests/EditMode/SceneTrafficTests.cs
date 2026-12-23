using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Gates;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Vehicles moving in the scene, the barrier arms, the bins, and one whole trip.</summary>
    public class SceneTrafficTests
    {
        private static Vehicle Sedan(string name) =>
            new Vehicle(VehicleCatalog.For("car", "sedan", new SimRandom(1)), new Journey(), Color.white, name);

        [Test]
        public void A_vehicle_follows_its_leg_at_its_speed_and_turns_to_face_its_way()
        {
            Vehicle vehicle = Sedan("Sedan");
            try
            {
                vehicle.Place(Vector2.zero, Vector2.up);
                vehicle.Follow("test", new[] { new PathPoint(new Vector2(10f, 0f), 2f) });
                vehicle.Step(1f, 1.0);
                Assert.AreEqual(2f, vehicle.Travelled, 1e-4f);
                Assert.AreEqual(2f, vehicle.Position.x, 1e-4f);
                Assert.Less(Vector2.Angle(Vector2.right, vehicle.Facing), 0.5f);
                Assert.IsFalse(vehicle.Arrived);
                for (int i = 0; i < 50; i++) vehicle.Step(0.1f, 2.0 + i * 0.1);
                Assert.IsTrue(vehicle.Arrived);
            }
            finally
            {
                vehicle.Despawn();
            }
        }

        [Test]
        public void Backing_out_keeps_the_nose_away_from_the_way_it_moves()
        {
            Vehicle vehicle = Sedan("Sedan");
            try
            {
                vehicle.Place(Vector2.zero, Vector2.left);
                vehicle.Follow("test", new[] { new PathPoint(new Vector2(5f, 0f), 1.5f, reverse: true) });
                for (int i = 0; i < 10; i++) vehicle.Step(0.1f, i * 0.1);
                Assert.AreEqual(1.5f, vehicle.Position.x, 1e-3f);
                Assert.Less(Vector2.Angle(Vector2.left, vehicle.Facing), 0.5f);
            }
            finally
            {
                vehicle.Despawn();
            }
        }

        [Test]
        public void A_queue_keeps_its_gap_and_the_head_stands_at_the_line()
        {
            var config = new SimConfig();
            var rng = new SimRandom(1);
            var lane = new FollowLane();
            var first = new Vehicle(VehicleCatalog.For("car", "sedan", rng), new Journey(), Color.white, "First");
            var second = new Vehicle(VehicleCatalog.For("car", "pickup", rng), new Journey(), Color.white, "Second");
            try
            {
                foreach (Vehicle vehicle in new[] { first, second })
                {
                    vehicle.Place(Paths.SpawnPoint("gate-car-in"), Vector2.down);
                    vehicle.Follow("approach", Paths.EntryApproach("gate-car-in", Speeds.For(vehicle.Spec, config)));
                    lane.Vehicles.Add(vehicle);
                }
                for (int i = 0; i < 200; i++)
                {
                    lane.Constrain(config.carGap, config.motorbikeGap);
                    first.Step(0.05f, i * 0.05);
                    second.Step(0.05f, i * 0.05);
                }
                float line = Paths.Gate("gate-car-in").Barrier.y;
                Assert.AreEqual(line + Paths.StopShort, first.Position.y - first.Spec.HalfLength, 1e-3f,
                    "its front stands half a metre from the barrier");
                float gap = (second.Position.y - second.Spec.HalfLength) - (first.Position.y + first.Spec.HalfLength);
                Assert.AreEqual(config.carGap, gap, 1e-3f);
                Assert.IsTrue(lane.AtLine(first));
                Assert.IsFalse(double.IsNaN(first.StoppedSince));
            }
            finally
            {
                first.Despawn();
                second.Despawn();
            }
        }

        [Test]
        public void An_arm_rises_on_open_closes_on_close_and_every_move_is_published_retained()
        {
            var bridge = new RecordingBridge();
            Transform arm = new GameObject("Arm").transform;
            try
            {
                var barriers = new Barriers(new Dictionary<string, Transform> { ["gate-car-in"] = arm }, bridge);
                barriers.Apply(new BarrierAction("gate-car-in", true, GateAction.Open, "entry"));
                Assert.IsFalse(barriers.IsUp("gate-car-in"), "an arm takes time to rise");
                barriers.Step(1f);
                Assert.IsTrue(barriers.IsUp("gate-car-in"));
                barriers.Apply(new BarrierAction("gate-car-in", false, GateAction.Close, "passed_through"));
                barriers.Step(1f);
                Assert.IsFalse(barriers.IsUp("gate-car-in"));
                CollectionAssert.AreEqual(
                    new[] { BarrierState.Open, BarrierState.Closed },
                    bridge.Published.Select(m => ((GateStatus)m.Payload).barrier));
                Assert.IsTrue(bridge.Published.All(m => m.Retain && m.Topic == "spl/v1/gate/gate-car-in/status"));
            }
            finally
            {
                VehicleFactory.DestroyNow(arm.gameObject);
            }
        }

        [Test]
        public void An_obstacle_goes_only_in_a_free_bay_on_its_own_layer_and_leaves()
        {
            List<Bay> bays = LotData.Bays.Where(b => b.ZoneId == 1).Select(b => new Bay(b)).ToList();
            foreach (Bay bay in bays) bay.Occupied = bay.Code != "M1-03";
            var config = new SimConfig
            {
                obstacleEveryMinS = 10f, obstacleEveryMaxS = 10f, obstacleForMinS = 5f, obstacleForMaxS = 5f,
            };
            var obstacles = new Obstacles(bays, config, new SimRandom(2));
            try
            {
                obstacles.Start(0.0);
                obstacles.Update(9.0);
                Assert.IsNull(obstacles.Current);
                obstacles.Update(10.0);
                Assert.AreEqual("M1-03", obstacles.Current.Code);
                Assert.IsTrue(obstacles.Current.Obstacle);
                Assert.AreEqual(VehicleFactory.ObstacleLayer, GameObject.Find("Bin M1-03").layer);
                obstacles.Update(15.0);
                Assert.IsNull(obstacles.Current);
                Assert.IsFalse(bays.Single(b => b.Code == "M1-03").Obstacle);
            }
            finally
            {
                obstacles.Clear();
            }
        }

        [Test]
        public void A_motorbike_drives_in_parks_and_leaves_through_both_barriers()
        {
            var bridge = new RecordingBridge();
            LotScene scene = LotBuilder.Build();
            var config = new SimConfig
            {
                fleetShare = 0f, entryReadFailure = 0f, tagOnOtherVehicle = 0f, exitPlateMismatch = 0f,
                swappedVehicle = 0f, copiedPlate = 0f,
            };
            var traffic = new Traffic(LotData.Bays.Where(b => b.Code == "M1-03"), new FleetVehicle[0], config,
                new SimRandom(3));
            var director = new TrafficDirector(traffic, new Barriers(scene.BarrierArms, bridge), config,
                new SimRandom(4), bridge) { ArrivalsOn = false };
            try
            {
                Journey journey = director.ArriveNow("motorbike", 0.0);
                int answered = 0;
                bool parked = false;
                double now = 0.0;
                for (int frame = 0; frame < 40000; frame++)
                {
                    now += 0.05;
                    director.Update(now, 0.05f);
                    parked |= journey.Phase == Phase.Parked;
                    // The platform: every card tap is answered with an OPEN for session 1.
                    List<RecordingBridge.Message> taps = bridge.Published.Where(m => m.Payload is CardEvent).ToList();
                    for (; answered < taps.Count; answered++)
                    {
                        var open = new GateCommand { action = GateAction.Open, session_id = 1, auto_close_s = 15, reason = "test" };
                        director.OnCommand(taps[answered].NodeId, open, now);
                    }
                    if (journey.Phase == Phase.Done && !director.Vehicles.Any()) break;
                }
                Assert.AreEqual(Outcome.Left, journey.Outcome);
                Assert.IsTrue(parked);
                Assert.IsEmpty(director.Vehicles);
                Assert.AreEqual(2, bridge.Published.Count(m => m.Payload is GateEvent));
                CollectionAssert.AreEquivalent(
                    new[] { "gate-moto-in", "gate-moto-out" },
                    bridge.Published.Where(m => m.Payload is GateStatus status && status.barrier == BarrierState.Open)
                        .Select(m => m.NodeId));
                Assert.IsTrue(bridge.Published.Where(m => m.Payload is GateStatus).All(m => m.Retain));
            }
            finally
            {
                director.Clear();
                VehicleFactory.DestroyNow(scene.Root.gameObject);
            }
        }
    }
}
