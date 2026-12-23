using UnityEngine;

namespace SmartParkingSim.Core
{
    // The shapes LotData.generated.cs fills. Plan coordinates are (x, z) in
    // metres on the lot plan; LotMath maps them to Unity's (x, 0, z).

    public sealed class ZoneData
    {
        public readonly int Id;
        public readonly string Name;
        public readonly string Accepts;
        public readonly string Label;
        public readonly string NodeId;
        public readonly string SonarNodeId;
        /// <summary>x of the centre line of the aisle the zone's bays open onto.</summary>
        public readonly float AisleX;

        public ZoneData(int id, string name, string accepts, string label, string nodeId,
                        string sonarNodeId, float aisleX)
        {
            Id = id; Name = name; Accepts = accepts; Label = label; NodeId = nodeId;
            SonarNodeId = sonarNodeId; AisleX = aisleX;
        }
    }

    public sealed class BayData
    {
        public readonly string Code;
        public readonly int ZoneId;
        public readonly string Accepts;
        public readonly string SonarNodeId;
        public readonly int SonarIndex;
        /// <summary>Four corners in plan metres.</summary>
        public readonly Vector2[] Polygon;

        public BayData(string code, int zoneId, string accepts, string sonarNodeId, int sonarIndex,
                       Vector2[] polygon)
        {
            Code = code; ZoneId = zoneId; Accepts = accepts; SonarNodeId = sonarNodeId;
            SonarIndex = sonarIndex; Polygon = polygon;
        }

        public float MinX => Mathf.Min(Polygon[0].x, Polygon[1].x, Polygon[2].x, Polygon[3].x);
        public float MaxX => Mathf.Max(Polygon[0].x, Polygon[1].x, Polygon[2].x, Polygon[3].x);
        public float MinZ => Mathf.Min(Polygon[0].y, Polygon[1].y, Polygon[2].y, Polygon[3].y);
        public float MaxZ => Mathf.Max(Polygon[0].y, Polygon[1].y, Polygon[2].y, Polygon[3].y);
        public Vector2 Centre => new Vector2((MinX + MaxX) / 2f, (MinZ + MaxZ) / 2f);
    }

    public sealed class GateData
    {
        public readonly string NodeId;
        public readonly string Direction;
        public readonly string Accepts;
        public readonly string Label;
        public readonly float LaneX0;
        public readonly float LaneX1;
        /// <summary>The barrier, at the middle of its lane on the barrier line.</summary>
        public readonly Vector2 Barrier;

        public GateData(string nodeId, string direction, string accepts, string label,
                        float laneX0, float laneX1, Vector2 barrier)
        {
            NodeId = nodeId; Direction = direction; Accepts = accepts; Label = label;
            LaneX0 = laneX0; LaneX1 = laneX1; Barrier = barrier;
        }

        public float LaneWidth => LaneX1 - LaneX0;
    }

    public sealed class FeatureData
    {
        public readonly string Kind;
        public readonly string Label;
        /// <summary>A closed polygon, or for the lane an open path in driving order.</summary>
        public readonly Vector2[] Points;

        public FeatureData(string kind, string label, Vector2[] points)
        {
            Kind = kind; Label = label; Points = points;
        }
    }

    public sealed class NodeData
    {
        public readonly string Id;
        public readonly string Kind;

        public NodeData(string id, string kind)
        {
            Id = id; Kind = kind;
        }
    }

    public sealed class CameraRig
    {
        public readonly int ZoneId;
        public readonly string NodeId;
        public readonly Vector3 Position;
        public readonly Vector3 Forward;
        /// <summary>The up hint for Quaternion.LookRotation.</summary>
        public readonly Vector3 Up;
        public readonly float VerticalFov;
        public readonly int Width;
        public readonly int Height;

        public CameraRig(int zoneId, string nodeId, Vector3 position, Vector3 forward, Vector3 up,
                         float verticalFov, int width, int height)
        {
            ZoneId = zoneId; NodeId = nodeId; Position = position; Forward = forward; Up = up;
            VerticalFov = verticalFov; Width = width; Height = height;
        }
    }

    public sealed class SonarMount
    {
        public readonly string BayCode;
        public readonly string NodeId;
        public readonly int Index;
        public readonly Vector3 Position;

        public SonarMount(string bayCode, string nodeId, int index, Vector3 position)
        {
            BayCode = bayCode; NodeId = nodeId; Index = index; Position = position;
        }
    }

    public sealed class FleetVehicle
    {
        public readonly string TagUid;
        public readonly string PlateNorm;
        public readonly string VehicleClass;
        public readonly string VehicleType;
        public readonly string ColorName;

        public FleetVehicle(string tagUid, string plateNorm, string vehicleClass, string vehicleType,
                            string colorName)
        {
            TagUid = tagUid; PlateNorm = plateNorm; VehicleClass = vehicleClass;
            VehicleType = vehicleType; ColorName = colorName;
        }
    }

    public sealed class Weighted
    {
        public readonly string Value;
        public readonly float Weight;

        public Weighted(string value, float weight)
        {
            Value = value; Weight = weight;
        }
    }

    /// <summary>Two colours the backend takes for the same vehicle's, either way round.</summary>
    public sealed class ColourPair
    {
        public readonly string A;
        public readonly string B;

        public ColourPair(string a, string b)
        {
            A = a; B = b;
        }
    }

    public sealed class ColorHex
    {
        public readonly string Name;
        public readonly string Hex;

        public ColorHex(string name, string hex)
        {
            Name = name; Hex = hex;
        }
    }
}
