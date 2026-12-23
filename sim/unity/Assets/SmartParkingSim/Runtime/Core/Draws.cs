using System.Collections.Generic;
using System.Linq;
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

        /// <summary>
        /// What the exit camera sees of a swapped vehicle (journeys.other_look): another
        /// type of the same class and a colour the backend calls incompatible, neither
        /// of them `other`. The type is drawn first, then the colour. Both come from the
        /// demo mixes, so never a truck: light vehicles only (spec 3 section 14).
        /// </summary>
        public static (string type, string colour) OtherLook(string vehicleClass, string type, string colour,
                                                            SimRandom rng)
        {
            Weighted[] ofClass = vehicleClass == "motorbike" ? LotData.MotorbikeTypeMix : LotData.CarTypeMix;
            List<string> types = Seen(ofClass).Where(t => t != type).ToList();
            List<string> colours = Seen(LotData.ColorMix).Where(c => !Compatible(colour, c)).ToList();
            return (rng.Pick(types), rng.Pick(colours));
        }

        private static IEnumerable<string> Seen(Weighted[] mix) => mix.Select(o => o.Value).Where(v => v != "other");

        private static bool Compatible(string a, string b) =>
            a == b || LotData.CompatibleColours.Any(p => (p.A == a && p.B == b) || (p.A == b && p.B == a));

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
