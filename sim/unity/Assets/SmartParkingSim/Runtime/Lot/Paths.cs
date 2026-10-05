using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Lot
{
    /// <summary>One waypoint: where the vehicle's centre goes, how fast it travels the
    /// segment that ends here, and whether it backs along that segment.</summary>
    public readonly struct PathPoint
    {
        public readonly Vector2 At;
        public readonly float Speed;
        public readonly bool Reverse;

        public PathPoint(Vector2 at, float speed, bool reverse = false)
        {
            At = at;
            Speed = speed;
            Reverse = reverse;
        }
    }

    /// <summary>A vehicle's speeds, in m/s (spec section 4.3).</summary>
    public sealed class Speeds
    {
        public readonly float Road;
        public readonly float Aisle;
        /// <summary>The last metres into a bay, and the first out of it.</summary>
        public readonly float Push;

        public Speeds(float road, float aisle, float push)
        {
            Road = road;
            Aisle = aisle;
            Push = push;
        }

        public static Speeds For(VehicleSpec spec, SimConfig config) => spec.IsMotorbike
            ? new Speeds(config.motorbikeRoadSpeed, config.motorbikeAisleSpeed, config.pushSpeed)
            : new Speeds(config.carRoadSpeed, config.carAisleSpeed, config.carAisleSpeed);
    }

    /// <summary>
    /// Every leg of a journey as waypoints in plan metres, from LotData (spec
    /// 2026-10-05 section 4.3): the plazas' lanes, the one-way loop's centre line
    /// (entry road, central road west to east, exit road), the aisles and the
    /// bays. A leg's points are where the vehicle's centre goes; a barrier
    /// approach ends at the stop line, which the vehicle's front stops at.
    /// </summary>
    public static class Paths
    {
        /// <summary>How far north of the barrier line vehicles appear and vanish.</summary>
        public const float PlazaReach = 12f;
        /// <summary>A front stops this far short of its barrier.</summary>
        public const float StopShort = 0.5f;
        /// <summary>A parked vehicle's far end sits this far inside the bay's back line.</summary>
        public const float BackMargin = 0.05f;
        /// <summary>A motorbike is pushed the last 2 m into its bay (parent spec section 9).</summary>
        public const float PushDistance = 2f;
        /// <summary>The straight run before an exit stop line, so a vehicle stands square to its barrier.</summary>
        public const float StraightRun = 3f;

        private static Vector2[] Loop => LotData.Features.First(f => f.Kind == "lane").Points;

        /// <summary>The central road's centre line, driven west to east only.</summary>
        public static float CentralZ => LotBuilder.CentralRoadZ;
        public static float EntryRoadX => Loop[0].x;
        public static float EntryRoadTop => Loop[0].y;
        public static float ExitRoadX => Loop[Loop.Length - 1].x;
        public static float ExitRoadTop => Loop[Loop.Length - 1].y;
        /// <summary>The loop's last corner, east of every aisle: where every exit queue begins.</summary>
        public static Vector2 ExitJoin => Loop[Loop.Length - 2];

        public static GateData Gate(string gateId) => LotData.Gates.First(g => g.NodeId == gateId);

        public static float AisleX(BayData bay) => LotData.Zones.First(z => z.Id == bay.ZoneId).AisleX;

        public static Vector2 SpawnPoint(string gateId)
        {
            GateData gate = Gate(gateId);
            return new Vector2(gate.Barrier.x, gate.Barrier.y + PlazaReach);
        }

        /// <summary>Where a parked vehicle's centre stands: across the bay's middle, nose
        /// in, its far end BackMargin inside the back line. A pickup overhangs the
        /// front line by about 0.4 m, as in a real 5 m bay.</summary>
        public static Vector2 Parked(BayData bay, VehicleSpec spec)
        {
            float aisleX = AisleX(bay);
            float back = Mathf.Abs(bay.MinX - aisleX) > Mathf.Abs(bay.MaxX - aisleX) ? bay.MinX : bay.MaxX;
            float toAisle = Mathf.Sign(aisleX - back);
            return new Vector2(back + toAisle * (BackMargin + spec.HalfLength), bay.Centre.y);
        }

        /// <summary>From the spawn point to the entry stop line, heading south.</summary>
        public static List<PathPoint> EntryApproach(string gateId, Speeds speeds)
        {
            GateData gate = Gate(gateId);
            return new List<PathPoint>
            {
                new PathPoint(SpawnPoint(gateId), speeds.Road),
                new PathPoint(new Vector2(gate.Barrier.x, gate.Barrier.y + StopShort), speeds.Road),
            };
        }

        /// <summary>Through the entry barrier, onto the entry road, down to the central road.</summary>
        private static List<PathPoint> IntoLot(string gateId, Speeds speeds)
        {
            GateData gate = Gate(gateId);
            return new List<PathPoint>
            {
                new PathPoint(new Vector2(gate.Barrier.x, gate.Barrier.y - 1f), speeds.Road),
                new PathPoint(new Vector2(EntryRoadX, EntryRoadTop - StraightRun), speeds.Road),
                new PathPoint(new Vector2(EntryRoadX, CentralZ), speeds.Road),
            };
        }

        /// <summary>From the entry barrier into the bay, nose first. A motorbike is pushed the last 2 m.</summary>
        public static List<PathPoint> EntryToBay(string gateId, BayData bay, VehicleSpec spec, Speeds speeds)
        {
            List<PathPoint> points = IntoLot(gateId, speeds);
            float aisleX = AisleX(bay);
            float z = bay.Centre.y;
            Vector2 parked = Parked(bay, spec);
            points.Add(new PathPoint(new Vector2(aisleX, CentralZ), speeds.Road));
            points.Add(new PathPoint(new Vector2(aisleX, z), speeds.Aisle));
            if (spec.IsMotorbike)
            {
                float toAisle = Mathf.Sign(aisleX - parked.x);
                points.Add(new PathPoint(new Vector2(parked.x + toAisle * PushDistance, z), speeds.Aisle));
            }
            points.Add(new PathPoint(parked, speeds.Push));
            return points;
        }

        /// <summary>An admitted vehicle with no bay drives the loop to the exit queue (spec section 4.4).</summary>
        public static List<PathPoint> EntryToExit(string gateId, Speeds speeds)
        {
            List<PathPoint> points = IntoLot(gateId, speeds);
            points.Add(new PathPoint(ExitJoin, speeds.Road));
            return points;
        }

        /// <summary>Back out into the aisle, then out to the central road and east to the exit queue.</summary>
        public static List<PathPoint> BayToExit(BayData bay, Speeds speeds)
        {
            float aisleX = AisleX(bay);
            return new List<PathPoint>
            {
                new PathPoint(new Vector2(aisleX, bay.Centre.y), speeds.Push, reverse: true),
                new PathPoint(new Vector2(aisleX, CentralZ), speeds.Aisle),
                new PathPoint(ExitJoin, speeds.Road),
            };
        }

        /// <summary>Up the exit road to the class's exit stop line, heading north.</summary>
        public static List<PathPoint> ExitApproach(string gateId, Speeds speeds)
        {
            GateData gate = Gate(gateId);
            float line = gate.Barrier.y - StopShort;
            return new List<PathPoint>
            {
                new PathPoint(ExitJoin, speeds.Road),
                new PathPoint(new Vector2(ExitRoadX, ExitRoadTop - StraightRun), speeds.Road),
                new PathPoint(new Vector2(gate.Barrier.x, line - StraightRun), speeds.Road),
                new PathPoint(new Vector2(gate.Barrier.x, line), speeds.Road),
            };
        }

        /// <summary>Through the exit barrier and off the plaza, where the vehicle is removed.</summary>
        public static List<PathPoint> Depart(string gateId, Speeds speeds)
        {
            GateData gate = Gate(gateId);
            return new List<PathPoint>
            {
                new PathPoint(new Vector2(gate.Barrier.x, gate.Barrier.y + PlazaReach), speeds.Road),
            };
        }

        /// <summary>Refused at the entry: it turns round and leaves the way it came.</summary>
        public static List<PathPoint> TurnAway(string gateId, Speeds speeds) =>
            new List<PathPoint> { new PathPoint(SpawnPoint(gateId), speeds.Road) };
    }
}
