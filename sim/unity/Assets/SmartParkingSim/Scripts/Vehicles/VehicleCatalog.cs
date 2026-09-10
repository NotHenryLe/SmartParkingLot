using System.Collections.Generic;
using SmartParkingSim.Bridge;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// The seven vehicle classes of doc 02 §4.1, with real dimensions.
    ///
    /// Dimensions are the point, not appearance. An overhead ultrasonic reads
    /// the roof, so roof height is what decides whether a class clears doc 04
    /// §4.4's threshold, and body footprint is what decides how much of a slot
    /// polygon a camera sees filled. A photoreal model with invented dimensions
    /// would look better and measure worse.
    ///
    /// The "reads at" column below is what an overhead sensor at H = 2.4 m
    /// returns for that class, and every car sits at least 0.6 m clear of the
    /// 1.90 m occupied threshold — the signal-to-noise margin that makes
    /// overhead mounting the recommended geometry.
    /// </summary>
    public static class VehicleCatalog
    {
        public struct Spec
        {
            /// <summary>Value from doc 02 §4.1's fixed taxonomy.</summary>
            public string TypeName;
            public float Length;
            public float Width;
            /// <summary>Overall height, i.e. roof.</summary>
            public float Height;
            /// <summary>Height of the bonnet/boot deck, below the cabin.</summary>
            public float BonnetHeight;
            /// <summary>Share of the length taken by the cabin.</summary>
            public float CabinLengthFraction;
            /// <summary>Relative frequency in the simulated fleet.</summary>
            public float Weight;
        }

        public static readonly Spec[] Specs =
        {
            //            type              L     W      H     bonnet cabin  weight   reads at H=2.4
            Make("sedan",                   4.6f, 1.80f, 1.45f, 1.10f, 0.45f, 0.40f), // 0.95 m
            Make("suv_crossover",           4.7f, 1.90f, 1.75f, 1.25f, 0.50f, 0.25f), // 0.65 m
            Make("hatchback",               4.0f, 1.75f, 1.50f, 1.10f, 0.45f, 0.13f), // 0.90 m
            Make("van_minibus",             5.2f, 1.95f, 2.10f, 1.40f, 0.70f, 0.08f), // 0.30 m
            Make("pickup",                  5.3f, 1.90f, 1.85f, 1.30f, 0.38f, 0.06f), // 0.55 m
            // Taller than the 2.4 m mount, so the sensor sits INSIDE the
            // vehicle's collider. Unity does not report a hit for a collider a
            // ray starts inside, so the beam passes through the roof, reaches
            // the ground, and the slot reads FREE while a lorry is standing in
            // it. That is not a simulation artefact to be worked around: a real
            // transducer buried in a vehicle's roofline behaves the same way,
            // and a slot that reports empty while occupied is the worst kind of
            // error a parking system can make. Kept deliberately, and rare, as a
            // failure mode the report is better for having characterised
            // (FR-6.7) than for having excluded.
            Make("truck",                   6.5f, 2.20f, 2.60f, 1.60f, 0.30f, 0.04f),
            Make("other",                   4.4f, 1.85f, 1.60f, 1.15f, 0.45f, 0.04f),
        };

        private static Spec Make(string type, float length, float width, float height,
                                 float bonnet, float cabinFraction, float weight) =>
            new Spec
            {
                TypeName = type,
                Length = length,
                Width = width,
                Height = height,
                BonnetHeight = bonnet,
                CabinLengthFraction = cabinFraction,
                Weight = weight,
            };

        public static readonly float[] Weights = BuildWeights();

        private static float[] BuildWeights()
        {
            var weights = new float[Specs.Length];
            for (int i = 0; i < Specs.Length; i++) weights[i] = Specs[i].Weight;
            return weights;
        }

        public struct Paint
        {
            /// <summary>Value from doc 02 §4.2's fixed eleven-class taxonomy.</summary>
            public string ColorName;
            public string Hex;
            public Color Rgb;
            public float Weight;
        }

        /// <summary>
        /// Doc 03 §5: white, silver, grey and black are roughly 75 % of
        /// Vietnamese cars, and they are also the hardest pairs to separate,
        /// which is why doc 02 §4.2 keeps them as distinct classes rather than
        /// merging them into "light" and "dark".
        /// </summary>
        public static readonly Paint[] Paints =
        {
            MakePaint("white",       "#F2F4F7", 0.30f),
            MakePaint("silver",      "#B7BCC0", 0.18f),
            MakePaint("black",       "#15181D", 0.17f),
            MakePaint("grey",        "#6B7280", 0.10f),
            MakePaint("blue",        "#2563EB", 0.08f),
            MakePaint("red",         "#DC2626", 0.07f),
            MakePaint("brown_beige", "#A47551", 0.04f),
            MakePaint("green",       "#16A34A", 0.03f),
            MakePaint("yellow",      "#FACC15", 0.02f),
            MakePaint("orange",      "#F97316", 0.005f),
            MakePaint("other",       "#94A3B8", 0.005f),
        };

        public static readonly float[] PaintWeights = BuildPaintWeights();

        private static float[] BuildPaintWeights()
        {
            var weights = new float[Paints.Length];
            for (int i = 0; i < Paints.Length; i++) weights[i] = Paints[i].Weight;
            return weights;
        }

        private static Paint MakePaint(string name, string hex, float weight)
        {
            ColorUtility.TryParseHtmlString(hex, out Color rgb);
            return new Paint { ColorName = name, Hex = hex, Rgb = rgb, Weight = weight };
        }

        /// <summary>Province codes in current use — doc 03 §2 / CON-1.</summary>
        public static readonly string[] ProvinceCodes =
        {
            "51", "50", "59", "29", "30", "43", "60", "61", "72", "77", "92",
        };

        /// <summary>Series letters that appear on civilian plates.</summary>
        public const string SeriesLetters = "ABCDEFGHKLMNPSTVXZ";

        /// <summary>
        /// A plate in normalised form: NNL NNNNN, e.g. 51K12345.
        ///
        /// The display form with separators is reconstructed by the platform,
        /// because real plates print them inconsistently (doc 03 §2).
        /// </summary>
        public static string RandomPlate(Core.SimRandom random)
        {
            string province = ProvinceCodes[random.Range(0, ProvinceCodes.Length)];
            char series = SeriesLetters[random.Range(0, SeriesLetters.Length)];
            int digits = random.Range(10000, 100000);
            return $"{province}{series}{digits}";
        }

        /// <summary>Display form: 51K12345 → 51K-123.45.</summary>
        public static string FormatPlate(string normalised)
        {
            if (string.IsNullOrEmpty(normalised) || normalised.Length < 8) return normalised;
            string head = normalised.Substring(0, 3);
            string tail = normalised.Substring(3);
            return tail.Length == 5 ? $"{head}-{tail.Substring(0, 3)}.{tail.Substring(3)}"
                                    : $"{head}-{tail}";
        }
    }
}
