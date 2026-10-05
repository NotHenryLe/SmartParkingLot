using System.Collections.Generic;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// One overhead ultrasonic sensor at its generated mount (doc 04 sections
    /// 4.1-4.4). A transducer radiates a cone and reports the FIRST echo, so the
    /// reading is the nearest hit across the cone's rays: vehicles, bins and the
    /// floor, which reads 2.40 m. Three faults are injected, each named in the
    /// sources: Gaussian noise, a lost echo (a timeout), and curved-surface
    /// scatter, where a hit more than 30 degrees off-axis returns nothing (FR-6.7).
    /// Range rejection is the node's job, as on the hardware.
    /// </summary>
    public sealed class VirtualSonar
    {
        public readonly string BayCode;
        public readonly int Index;
        public readonly Vector3 Position;

        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private readonly List<Vector3> _rays;

        public VirtualSonar(SonarMount mount, SimConfig config, SimRandom rng)
        {
            BayCode = mount.BayCode;
            Index = mount.Index;
            Position = mount.Position;
            _config = config;
            _rng = rng;
            _rays = Cone.Directions(Vector3.down, config.sonarBeamAngleDeg);
        }

        /// <summary>One ping: the nearest echo in metres, or null for a lost echo.</summary>
        public float? Ping()
        {
            if (_rng.Chance(_config.sonarDropoutProbability)) return null;
            float best = float.MaxValue;
            foreach (Vector3 ray in _rays)
            {
                if (!Physics.Raycast(Position, ray, out RaycastHit hit, _config.sonarMaxRange * 1.5f,
                        Physics.DefaultRaycastLayers, QueryTriggerInteraction.Ignore))
                {
                    continue;
                }
                float incidence = Vector3.Angle(-ray, hit.normal);
                if (incidence > _config.sonarScatterAngleDeg && _rng.Chance(_config.sonarScatterProbability)) continue;
                if (hit.distance < best) best = hit.distance;
            }
            if (best == float.MaxValue) return null;
            return best + _rng.Gaussian(0f, _config.sonarNoiseSigma);
        }
    }
}
