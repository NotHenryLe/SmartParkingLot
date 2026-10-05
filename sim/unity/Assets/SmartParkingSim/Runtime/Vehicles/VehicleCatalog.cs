using System.Collections.Generic;
using SmartParkingSim.Core;

namespace SmartParkingSim.Vehicles
{
    public sealed class VehicleSpec
    {
        public readonly string Type;
        public readonly string Class;
        public readonly float Length;
        public readonly float Width;
        public readonly float Height;

        public VehicleSpec(string type, string vehicleClass, float length, float width, float height)
        {
            Type = type; Class = vehicleClass; Length = length; Width = width; Height = height;
        }

        public float HalfLength => Length / 2f;
        public bool IsMotorbike => Class == "motorbike";
    }

    /// <summary>
    /// Real sizes, L x W x H in metres. Motorbikes are the parent spec's section 9;
    /// cars are light vehicles only, for the one 2.5 x 5.0 m bay size (plan 3).
    /// A pickup like the Ford Ranger overhangs its bay by about 0.37 m.
    /// </summary>
    public static class VehicleCatalog
    {
        public const float SaddleHeight = 0.78f;

        private static readonly Dictionary<string, (float length, float width, float height)> Sizes =
            new Dictionary<string, (float, float, float)>
            {
                ["scooter"] = (1.87f, 0.68f, 1.10f),
                ["underbone"] = (1.92f, 0.70f, 1.08f),
                ["manual_moto"] = (2.00f, 0.72f, 1.09f),
                ["big_bike"] = (2.10f, 0.80f, 1.15f),
                ["electric_moto"] = (1.85f, 0.68f, 1.09f),
                ["sedan"] = (4.60f, 1.80f, 1.45f),
                ["hatchback"] = (4.00f, 1.75f, 1.50f),
                ["suv_crossover"] = (4.70f, 1.90f, 1.75f),
                ["van_minibus"] = (4.90f, 1.90f, 1.80f),
                ["pickup"] = (5.37f, 1.92f, 1.88f),
            };

        public static VehicleSpec For(string vehicleClass, string vehicleType, SimRandom rng)
        {
            if (Sizes.TryGetValue(vehicleType, out var size))
                return new VehicleSpec(vehicleType, vehicleClass, size.length, size.width, size.height);
            if (vehicleClass == "motorbike")
            {
                var scooter = Sizes["scooter"];
                return new VehicleSpec(vehicleType, vehicleClass, scooter.length, scooter.width, scooter.height);
            }
            // "other": a light vehicle of no listed shape, drawn per vehicle.
            return new VehicleSpec(vehicleType, vehicleClass,
                rng.Range(3.8f, 4.8f), rng.Range(1.70f, 1.90f), rng.Range(1.45f, 1.85f));
        }
    }
}
