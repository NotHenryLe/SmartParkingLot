using System.Text.RegularExpressions;
using SmartParkingSim.Generated;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// Plates as sp_schemas.plate and demo_fleet make them: the display form from
    /// the normalised one, and a random plate in its class's format (a car's
    /// series is one letter, a motorbike's a letter and a digit).
    /// </summary>
    public static class Plates
    {
        private static readonly Regex PlateRe = new Regex(@"^(\d{2})([A-Z][A-Z0-9]??)(\d{4,5})$");

        public static string Format(string plateNorm)
        {
            if (string.IsNullOrEmpty(plateNorm)) return null;
            Match match = PlateRe.Match(plateNorm);
            if (!match.Success) return plateNorm;
            string digits = match.Groups[3].Value;
            string tail = digits.Length == 5 ? $"{digits.Substring(0, 3)}.{digits.Substring(3)}" : digits;
            return $"{match.Groups[1].Value}{match.Groups[2].Value}-{tail}";
        }

        public static string Random(string vehicleClass, SimRandom rng)
        {
            string province = rng.Pick(LotData.Provinces);
            char letter = LotData.Series[rng.Range(0, LotData.Series.Length)];
            int digits = rng.Range(10000, 100000);
            return vehicleClass == "motorbike"
                ? $"{province}{letter}{rng.Range(1, 10)}{digits}"
                : $"{province}{letter}{digits}";
        }
    }
}
