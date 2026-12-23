using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Generated;
// The method VehicleType below hides the class of the same name.
using Types = SmartParkingSim.Bridge.VehicleType;

namespace SmartParkingSim.Core
{
    /// <summary>Weighted draws from the generated demo mixes, as demo_fleet.weighted does them.</summary>
    public static class Draws
    {
        // VEHICLE_TYPE_CLASS and ColorName of sp_schemas.enums, `other` left out, in their
        // order. Not the demo mixes: a swapped vehicle may be seen as a truck.
        private static readonly string[] CarTypes =
        {
            Types.Sedan, Types.SuvCrossover, Types.Hatchback, Types.Pickup, Types.VanMinibus, Types.Truck,
        };

        private static readonly string[] MotorbikeTypes =
        {
            Types.Scooter, Types.Underbone, Types.ManualMoto, Types.BigBike, Types.ElectricMoto,
        };

        private static readonly string[] Colours =
        {
            ColorName.White, ColorName.Black, ColorName.Silver, ColorName.Grey, ColorName.Red,
            ColorName.Blue, ColorName.Green, ColorName.Yellow, ColorName.Orange, ColorName.BrownBeige,
        };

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
        /// of them `other`. The type is drawn first, then the colour.
        /// </summary>
        public static (string type, string colour) OtherLook(string vehicleClass, string type, string colour,
                                                            SimRandom rng)
        {
            string[] ofClass = vehicleClass == "motorbike" ? MotorbikeTypes : CarTypes;
            List<string> types = ofClass.Where(t => t != type).ToList();
            List<string> colours = Colours.Where(c => !Compatible(colour, c)).ToList();
            return (rng.Pick(types), rng.Pick(colours));
        }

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
