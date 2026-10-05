using System.Collections.Generic;
using SmartParkingSim.Generated;

namespace SmartParkingSim.Core
{
    /// <summary>Weighted draws from the generated demo mixes, as demo_fleet.weighted does them.</summary>
    public static class Draws
    {
        public static string Pick(IReadOnlyList<Weighted> options, SimRandom rng)
        {
            float total = 0f;
            foreach (Weighted option in options) total += option.Weight;
            double pick = rng.NextDouble() * total;
            foreach (Weighted option in options)
            {
                pick -= option.Weight;
                if (pick <= 0) return option.Value;
            }
            return options[options.Count - 1].Value;
        }

        public static string VehicleType(string vehicleClass, SimRandom rng) =>
            Pick(vehicleClass == "motorbike" ? LotData.MotorbikeTypeMix : LotData.CarTypeMix, rng);

        public static string Colour(SimRandom rng) => Pick(LotData.ColorMix, rng);

        public static string Hex(string colorName)
        {
            foreach (ColorHex entry in LotData.ColorHexes)
            {
                if (entry.Name == colorName) return entry.Hex;
            }
            return "#94A3B8";
        }
    }
}
