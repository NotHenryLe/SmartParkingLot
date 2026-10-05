using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Spec 2026-10-05 sections 4.3 and 8.2: every bay is reachable, and the central road is one-way.</summary>
    public class PathsTests
    {
        private static readonly SimConfig Config = new SimConfig();

        private static VehicleSpec Largest(string vehicleClass) =>
            VehicleCatalog.For(vehicleClass, vehicleClass == "motorbike" ? "big_bike" : "pickup", new SimRandom(1));

        private static string EntryGate(string vehicleClass) =>
            LotData.Gates.First(g => g.Accepts == vehicleClass && g.Direction == "entry").NodeId;

        private static IEnumerable<List<PathPoint>> EveryLeg()
        {
            foreach (BayData bay in LotData.Bays)
            {
                VehicleSpec spec = Largest(bay.Accepts);
                Speeds speeds = Speeds.For(spec, Config);
                yield return Paths.EntryToBay(EntryGate(bay.Accepts), bay, spec, speeds);
                var leaving = new List<PathPoint> { new PathPoint(Paths.Parked(bay, spec), 0f) };
                leaving.AddRange(Paths.BayToExit(bay, speeds));
                yield return leaving;
            }
            foreach (GateData gate in LotData.Gates)
            {
                Speeds speeds = Speeds.For(Largest(gate.Accepts), Config);
                if (gate.Direction == "entry")
                {
                    yield return Paths.EntryApproach(gate.NodeId, speeds);
                    yield return Paths.EntryToExit(gate.NodeId, speeds);
                }
                else
                {
                    yield return Paths.ExitApproach(gate.NodeId, speeds);
                }
            }
        }

        [Test]
        public void Every_bay_is_reached_and_its_vehicle_parks_inside_its_lines()
        {
            foreach (BayData bay in LotData.Bays)
            {
                VehicleSpec spec = Largest(bay.Accepts);
                List<PathPoint> leg = Paths.EntryToBay(EntryGate(bay.Accepts), bay, spec, Speeds.For(spec, Config));
                Vector2 parked = leg[leg.Count - 1].At;
                Assert.IsTrue(LotMath.Contains(bay.Polygon, parked), bay.Code);
                float aisleX = Paths.AisleX(bay);
                float back = Mathf.Abs(bay.MinX - aisleX) > Mathf.Abs(bay.MaxX - aisleX) ? bay.MinX : bay.MaxX;
                Assert.AreEqual(Paths.BackMargin + spec.HalfLength, Mathf.Abs(parked.x - back), 1e-4f, bay.Code);
            }
        }

        [Test]
        public void A_motorbike_is_pushed_the_last_two_metres()
        {
            VehicleSpec spec = Largest("motorbike");
            foreach (BayData bay in LotData.Bays.Where(b => b.Accepts == "motorbike"))
            {
                List<PathPoint> leg = Paths.EntryToBay(EntryGate("motorbike"), bay, spec, Speeds.For(spec, Config));
                PathPoint last = leg[leg.Count - 1];
                Assert.AreEqual(Paths.PushDistance, Vector2.Distance(leg[leg.Count - 2].At, last.At), 1e-4f, bay.Code);
                Assert.AreEqual(Config.pushSpeed, last.Speed, bay.Code);
            }
        }

        [Test]
        public void The_central_road_is_only_driven_west_to_east()
        {
            foreach (List<PathPoint> leg in EveryLeg())
            {
                for (int i = 1; i < leg.Count; i++)
                {
                    Vector2 from = leg[i - 1].At, to = leg[i].At;
                    bool alongTheRoad = Mathf.Approximately(from.y, Paths.CentralZ)
                        && Mathf.Approximately(to.y, Paths.CentralZ);
                    if (alongTheRoad) Assert.GreaterOrEqual(to.x, from.x, $"{from} -> {to}");
                }
            }
        }

        [Test]
        public void Every_vehicle_stops_half_a_metre_short_of_its_barrier_and_square_to_it()
        {
            VehicleSpec pickup = Largest("car");
            Speeds speeds = Speeds.For(pickup, Config);
            foreach (GateData gate in LotData.Gates)
            {
                List<PathPoint> approach = gate.Direction == "entry"
                    ? Paths.EntryApproach(gate.NodeId, speeds)
                    : Paths.ExitApproach(gate.NodeId, speeds);
                Vector2 end = approach[approach.Count - 1].At;
                float expected = gate.Direction == "entry"
                    ? gate.Barrier.y + Paths.StopShort
                    : gate.Barrier.y - Paths.StopShort;
                Assert.AreEqual(gate.Barrier.x, end.x, 1e-4f, gate.NodeId);
                Assert.AreEqual(expected, end.y, 1e-4f, gate.NodeId);
                Assert.GreaterOrEqual(Vector2.Distance(approach[approach.Count - 2].At, end), pickup.HalfLength,
                    $"{gate.NodeId}: the last run is straight");
            }
        }

        [Test]
        public void Every_way_out_ends_where_the_exit_queue_begins()
        {
            Assert.AreEqual(Paths.CentralZ, Paths.ExitJoin.y, 1e-4f);
            Assert.Greater(Paths.ExitJoin.x, LotData.Zones.Max(z => z.AisleX), "nobody drives west to reach it");
            Speeds speeds = Speeds.For(Largest("car"), Config);
            foreach (BayData bay in LotData.Bays)
            {
                List<PathPoint> leg = Paths.BayToExit(bay, speeds);
                Assert.AreEqual(Paths.ExitJoin, leg[leg.Count - 1].At, bay.Code);
                Assert.IsTrue(leg[0].Reverse, $"{bay.Code}: it backs out");
            }
            foreach (GateData gate in LotData.Gates.Where(g => g.Direction == "exit"))
                Assert.AreEqual(Paths.ExitJoin, Paths.ExitApproach(gate.NodeId, speeds)[0].At, gate.NodeId);
        }
    }
}
