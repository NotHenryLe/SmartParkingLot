using System.Collections.Generic;
using UnityEngine;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// The lot's geometry, computed once and shared.
    ///
    /// Both the editor scene builder and the runtime sensors read their
    /// positions from here. If the scene were laid out by hand and the sensors
    /// computed their own coordinates, the two would drift and every reading
    /// would be subtly wrong in a way that looks like a sensor bug.
    ///
    /// World axes: +x runs along the rows, +z separates them, +y is up. The
    /// aisle centre line is z = 0, so row A is at positive z and row B at
    /// negative z, and cars drive in along the x axis from the entry gate.
    /// </summary>
    public static class LotLayout
    {
        public const int RowA = 0;
        public const int RowB = 1;

        public struct Slot
        {
            public string Code;
            public int Row;
            public int Index;
            public int ZoneId;
            public int SensorIndex;
            /// <summary>Centre of the slot on the ground.</summary>
            public Vector3 Center;
            /// <summary>Direction a parked car faces: away from the aisle.</summary>
            public Vector3 Facing;
            /// <summary>Ground corners, clockwise from the aisle-side left.</summary>
            public Vector3[] Corners;
            public Vector3 SonarMount;
            /// <summary>Waiting point in the aisle, in front of the slot.</summary>
            public Vector3 AisleApproach;
        }

        public static string SlotCode(int row, int index) =>
            $"{(row == RowA ? 'A' : 'B')}{index + 1}";

        /// <summary>Row A runs along +z, row B along -z.</summary>
        private static float RowSign(int row) => row == RowA ? 1f : -1f;

        /// <summary>Where the slot meets the aisle.</summary>
        public static float FrontLineZ(SimConfig cfg, int row) =>
            RowSign(row) * (cfg.aisleWidth * 0.5f);

        public static float SlotCenterX(SimConfig cfg, int index)
        {
            float span = cfg.slotsPerRow * cfg.slotWidth;
            return -span * 0.5f + cfg.slotWidth * (index + 0.5f);
        }

        public static Slot Describe(SimConfig cfg, int row, int index)
        {
            float sign = RowSign(row);
            float x = SlotCenterX(cfg, index);
            float front = FrontLineZ(cfg, row);
            float back = front + sign * cfg.slotLength;
            float centerZ = front + sign * cfg.slotLength * 0.5f;
            float halfWidth = cfg.slotWidth * 0.5f;

            return new Slot
            {
                Code = SlotCode(row, index),
                Row = row,
                Index = index,
                ZoneId = row == RowA ? cfg.rowAZoneId : cfg.rowBZoneId,
                SensorIndex = row * cfg.slotsPerRow + index,
                Center = new Vector3(x, 0f, centerZ),
                Facing = new Vector3(0f, 0f, sign),
                Corners = new[]
                {
                    new Vector3(x - halfWidth, 0f, front),
                    new Vector3(x + halfWidth, 0f, front),
                    new Vector3(x + halfWidth, 0f, back),
                    new Vector3(x - halfWidth, 0f, back),
                },
                // Doc 04 §4.4: overhead, over the slot centre, set back from the
                // front line so it sits above the bonnet/windscreen/roof region
                // regardless of how far forward the car parks.
                SonarMount = new Vector3(
                    x, cfg.sonarMountHeight, front + sign * cfg.sonarSetback),
                AisleApproach = new Vector3(x, 0f, sign * (cfg.aisleWidth * 0.25f)),
            };
        }

        public static List<Slot> AllSlots(SimConfig cfg)
        {
            var slots = new List<Slot>(cfg.slotsPerRow * 2);
            for (int row = RowA; row <= RowB; row++)
                for (int i = 0; i < cfg.slotsPerRow; i++)
                    slots.Add(Describe(cfg, row, i));
            return slots;
        }

        public static float LotHalfWidth(SimConfig cfg) => cfg.slotsPerRow * cfg.slotWidth * 0.5f;

        public static Vector3 EntryGate(SimConfig cfg) =>
            new Vector3(-(LotHalfWidth(cfg) + cfg.gateDistance), 0f, 0f);

        public static Vector3 ExitGate(SimConfig cfg) =>
            new Vector3(LotHalfWidth(cfg) + cfg.gateDistance, 0f, 0f);

        public static Vector3 SpawnPoint(SimConfig cfg) => EntryGate(cfg) + new Vector3(-25f, 0f, 0f);

        public static Vector3 DespawnPoint(SimConfig cfg) => ExitGate(cfg) + new Vector3(25f, 0f, 0f);

        /// <summary>
        /// Camera pose for one row.
        ///
        /// Placed across the aisle looking back at its own row, which is what
        /// buys the elevation angle: doc 04 §3.5 requires ≥20° to the farthest
        /// monitored slot and prefers ≥25°, because below that cars occlude one
        /// another and the polygon degenerates. Verify with ElevationToFarCorner.
        /// </summary>
        public static void CameraPose(SimConfig cfg, int row, out Vector3 position, out Quaternion rotation)
        {
            float sign = RowSign(row);
            position = new Vector3(0f, cfg.cameraHeight, -sign * cfg.cameraSetback);

            // Aim at the middle of the row it monitors.
            float front = FrontLineZ(cfg, row);
            var target = new Vector3(0f, 0f, front + sign * cfg.slotLength * 0.5f);
            rotation = Quaternion.LookRotation((target - position).normalized, Vector3.up);
        }

        /// <summary>
        /// Elevation angle from a camera down to the farthest corner of its row,
        /// in degrees. This is the number doc 04 §3.5 sets a floor on, so it is
        /// worth being able to print it rather than assume it.
        /// </summary>
        public static float ElevationToFarCorner(SimConfig cfg, int row)
        {
            CameraPose(cfg, row, out Vector3 position, out _);
            float sign = RowSign(row);
            float back = FrontLineZ(cfg, row) + sign * cfg.slotLength;
            var farCorner = new Vector3(LotHalfWidth(cfg), 0f, back);

            var flat = new Vector2(farCorner.x - position.x, farCorner.z - position.z);
            return Mathf.Atan2(position.y, flat.magnitude) * Mathf.Rad2Deg;
        }

        /// <summary>Waypoints from the spawn point to the entry barrier.</summary>
        public static List<Vector3> PathToEntryGate(SimConfig cfg) =>
            new List<Vector3> { SpawnPoint(cfg), EntryGate(cfg) };

        /// <summary>
        /// Waypoints from the entry barrier into a slot.
        ///
        /// The car drives along the aisle to the slot's approach point, then
        /// noses in. Two segments rather than one so the turn happens in the
        /// aisle instead of clipping the neighbouring slot.
        /// </summary>
        public static List<Vector3> PathToSlot(SimConfig cfg, Slot slot) =>
            new List<Vector3>
            {
                EntryGate(cfg),
                new Vector3(slot.AisleApproach.x, 0f, 0f),
                slot.AisleApproach,
                slot.Center,
            };

        /// <summary>Waypoints from a slot back out to the exit barrier.</summary>
        public static List<Vector3> PathToExitGate(SimConfig cfg, Slot slot) =>
            new List<Vector3>
            {
                slot.Center,
                slot.AisleApproach,
                new Vector3(slot.AisleApproach.x, 0f, 0f),
                ExitGate(cfg),
            };

        public static List<Vector3> PathAfterExit(SimConfig cfg) =>
            new List<Vector3> { ExitGate(cfg), DespawnPoint(cfg) };

        /// <summary>Where a refused car turns around and goes back out.</summary>
        public static List<Vector3> PathTurnAround(SimConfig cfg) =>
            new List<Vector3> { EntryGate(cfg), SpawnPoint(cfg) };
    }
}
