using System;
using System.Collections.Generic;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// Seeded randomness for the whole simulation.
    ///
    /// Deliberately not UnityEngine.Random: that is a global the editor also
    /// touches, so a run could not be reproduced. A reproducible run is the
    /// difference between a disagreement you can show someone and one you
    /// cannot.
    /// </summary>
    public sealed class SimRandom
    {
        private readonly Random _random;
        private double _spareGaussian;
        private bool _hasSpare;

        public SimRandom(int seed) => _random = new Random(seed);

        public double NextDouble() => _random.NextDouble();

        public float Range(float min, float max) => min + (float)(_random.NextDouble() * (max - min));

        public int Range(int minInclusive, int maxExclusive) => _random.Next(minInclusive, maxExclusive);

        public bool Chance(float probability) => _random.NextDouble() < probability;

        public T Pick<T>(IReadOnlyList<T> items) => items[_random.Next(items.Count)];

        /// <summary>Box-Muller. Returns both draws, so half the transcendentals are saved.</summary>
        public float Gaussian(float mean = 0f, float sigma = 1f)
        {
            if (_hasSpare)
            {
                _hasSpare = false;
                return mean + sigma * (float)_spareGaussian;
            }

            double u1, u2;
            do { u1 = _random.NextDouble(); } while (u1 <= double.Epsilon);
            u2 = _random.NextDouble();

            double magnitude = Math.Sqrt(-2.0 * Math.Log(u1));
            _spareGaussian = magnitude * Math.Sin(2.0 * Math.PI * u2);
            _hasSpare = true;
            return mean + sigma * (float)(magnitude * Math.Cos(2.0 * Math.PI * u2));
        }

        /// <summary>
        /// Inter-arrival time of a Poisson process with the given mean.
        /// Cars arriving independently at a constant average rate is exactly
        /// what a Poisson process describes, so this is the right generator
        /// rather than a uniform gap.
        /// </summary>
        public float Exponential(float mean)
        {
            double u;
            do { u = _random.NextDouble(); } while (u <= double.Epsilon);
            return (float)(-Math.Log(u) * mean);
        }

        /// <summary>Weighted choice; weights need not sum to one.</summary>
        public int WeightedIndex(IReadOnlyList<float> weights)
        {
            float total = 0f;
            for (int i = 0; i < weights.Count; i++) total += weights[i];

            double roll = _random.NextDouble() * total;
            for (int i = 0; i < weights.Count; i++)
            {
                roll -= weights[i];
                if (roll <= 0) return i;
            }
            return weights.Count - 1;
        }
    }
}
