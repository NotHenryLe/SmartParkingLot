using System.Collections.Generic;
using SmartParkingSim.Core;
using SmartParkingSim.Lot;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// One vehicle in the scene, moved kinematically along a leg of waypoints
    /// (spec 2026-10-05 section 4.3): no physics, no NavMesh. Its centre follows
    /// the leg; it turns to face along the leg, or against it while backing.
    /// </summary>
    public sealed class Vehicle
    {
        public const float TurnRateDeg = 270f;

        public readonly VehicleSpec Spec;
        public readonly Journey Journey;
        public readonly GameObject Body;
        public readonly Renderer[] Renderers;
        private readonly Material[] _materials;

        public string Leg { get; private set; } = "";
        public float Travelled { get; private set; }
        public float LegLength { get; private set; }
        /// <summary>How far along the leg it may go: its stop line, or its gap behind the vehicle ahead.</summary>
        public float Limit = float.MaxValue;
        /// <summary>When it last came to a stand; NaN while it moves.</summary>
        public double StoppedSince { get; private set; } = double.NaN;
        public bool Arrived { get; private set; }

        private readonly List<PathPoint> _points = new List<PathPoint>();
        private readonly List<float> _distances = new List<float>();

        public Vehicle(VehicleSpec spec, Journey journey, Color colour, string name)
        {
            Spec = spec;
            Journey = journey;
            Body = VehicleFactory.Build(spec, colour, name);
            Renderers = Body.GetComponentsInChildren<Renderer>();
            _materials = new Material[Renderers.Length];
            for (int i = 0; i < Renderers.Length; i++) _materials[i] = Renderers[i].sharedMaterial;
        }

        public Vector2 Position => LotMath.ToPlan(Body.transform.position);

        /// <summary>The way its nose points, on the plan.</summary>
        public Vector2 Facing => new Vector2(Body.transform.forward.x, Body.transform.forward.z).normalized;

        public Vector2 Rear => Position - Facing * Spec.HalfLength;

        public void Place(Vector2 at, Vector2 facing) =>
            Body.transform.SetPositionAndRotation(LotMath.ToWorld(at), Quaternion.LookRotation(LotMath.ToWorld(facing)));

        /// <summary>Start a leg from where the vehicle stands.</summary>
        public void Follow(string leg, IReadOnlyList<PathPoint> points)
        {
            _points.Clear();
            _distances.Clear();
            _points.Add(new PathPoint(Position, 0f));
            foreach (PathPoint point in points) _points.Add(point);
            float total = 0f;
            _distances.Add(0f);
            for (int i = 1; i < _points.Count; i++)
            {
                total += Vector2.Distance(_points[i - 1].At, _points[i].At);
                _distances.Add(total);
            }
            Leg = leg;
            LegLength = total;
            Travelled = 0f;
            Limit = float.MaxValue;
            Arrived = false;
            StoppedSince = double.NaN;
        }

        public void Step(float dt, double now)
        {
            if (_points.Count < 2) return;
            float target = Mathf.Clamp(Limit, Travelled, LegLength);
            float previous = Travelled;
            Travelled = Mathf.MoveTowards(Travelled, target, _points[SegmentAt(Travelled) + 1].Speed * dt);
            if (Travelled > previous + 1e-5f) StoppedSince = double.NaN;
            else if (double.IsNaN(StoppedSince)) StoppedSince = now;

            int at = SegmentAt(Travelled);
            Vector2 from = _points[at].At, to = _points[at + 1].At;
            float length = _distances[at + 1] - _distances[at];
            float t = length > 1e-6f ? (Travelled - _distances[at]) / length : 1f;
            Body.transform.position = LotMath.ToWorld(Vector2.Lerp(from, to, t));
            Vector2 way = to - from;
            if (way.sqrMagnitude > 1e-6f)
            {
                Vector2 facing = _points[at + 1].Reverse ? -way.normalized : way.normalized;
                Quaternion wanted = Quaternion.LookRotation(LotMath.ToWorld(facing));
                Body.transform.rotation = Quaternion.RotateTowards(Body.transform.rotation, wanted, TurnRateDeg * dt);
            }
            if (!Arrived && Travelled >= LegLength - 1e-4f) Arrived = true;
        }

        /// <summary>The segment (points i to i + 1) that holds this distance; zero-length ones are skipped.</summary>
        private int SegmentAt(float distance)
        {
            for (int i = 0; i < _points.Count - 2; i++)
            {
                if (distance < _distances[i + 1]) return i;
            }
            return _points.Count - 2;
        }

        /// <summary>For a mask render: every part in one flat material.</summary>
        public void ShowAs(Material material)
        {
            foreach (Renderer part in Renderers) part.sharedMaterial = material;
        }

        public void Hide()
        {
            foreach (Renderer part in Renderers) part.enabled = false;
        }

        public void Restore()
        {
            for (int i = 0; i < Renderers.Length; i++)
            {
                Renderers[i].sharedMaterial = _materials[i];
                Renderers[i].enabled = true;
            }
        }

        public void Despawn() => VehicleFactory.DestroyNow(Body);
    }

    /// <summary>
    /// The vehicles on one barrier approach, in arrival order. Each keeps its gap
    /// behind the one ahead (2 m, 1 m for a motorbike), and the head stops at the
    /// line, so queues form at a busy barrier. Elsewhere vehicles do not follow:
    /// at one speed in one direction they keep the spacing the barrier gave them,
    /// and two in one aisle may briefly overlap.
    /// </summary>
    public sealed class FollowLane
    {
        public readonly List<Vehicle> Vehicles = new List<Vehicle>();

        public Vehicle Head => Vehicles.Count > 0 ? Vehicles[0] : null;

        /// <summary>Where a vehicle's centre stops, with its front at the line.</summary>
        public static float StopAt(Vehicle vehicle) => vehicle.LegLength - vehicle.Spec.HalfLength;

        public bool AtLine(Vehicle vehicle) => vehicle.Travelled >= StopAt(vehicle) - 0.01f;

        public void Constrain(float carGap, float motorbikeGap)
        {
            for (int i = 0; i < Vehicles.Count; i++)
            {
                Vehicle vehicle = Vehicles[i];
                float limit = StopAt(vehicle);
                if (i > 0)
                {
                    Vehicle ahead = Vehicles[i - 1];
                    float gap = vehicle.Spec.IsMotorbike ? motorbikeGap : carGap;
                    limit = Mathf.Min(limit, ahead.Travelled - ahead.Spec.HalfLength - gap - vehicle.Spec.HalfLength);
                }
                vehicle.Limit = limit;
            }
        }

        /// <summary>Whether a new vehicle fits at the leg's start behind the last one.</summary>
        public bool HasRoom(float halfLength, float gap)
        {
            if (Vehicles.Count == 0) return true;
            Vehicle last = Vehicles[Vehicles.Count - 1];
            return last.Travelled - last.Spec.HalfLength >= halfLength + gap;
        }
    }
}
