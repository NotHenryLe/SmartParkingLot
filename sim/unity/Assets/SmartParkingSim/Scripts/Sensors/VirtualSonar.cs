using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// One overhead ultrasonic sensor — doc 04 §4.1–§4.4.
    ///
    /// A transducer radiates a cone, not a ray, and returns the FIRST echo. So
    /// this casts a fan of rays across the cone and takes the minimum distance,
    /// rather than a single centre ray (which would miss a car parked off-centre)
    /// or an average (which no ultrasonic has ever reported).
    ///
    /// The footprint follows doc 04 §4.1: D(d) = 2·d·tan(θ/2). At H = 2.4 m even
    /// the worst-case 40° cone spans 1.75 m, inside a 2.5 m slot with 0.37 m to
    /// spare — which is why there is no cross-talk into the neighbouring slot and
    /// why overhead is the recommended mounting.
    ///
    /// Four faults are injected. None is invented for colour; each is named in
    /// the source documents, and each exists to test the filtering rather than
    /// to make the numbers look interesting.
    /// </summary>
    public class VirtualSonar : MonoBehaviour
    {
        public SimConfig config;

        [Tooltip("Slot this sensor watches. Set by SceneBuilder.")]
        public string slotCode;
        public int sensorIndex;

        [Tooltip("Everything the beam can bounce off. Vehicles and obstacles; not the trigger volumes.")]
        public LayerMask echoMask = ~0;

        private SimRandom _random;
        private const int RingSegments = 6;

        private void Awake()
        {
            config = SimConfig.Resolve(config);
            // Offset by sensor index so two sensors do not share a noise sequence.
            _random = new SimRandom(config.randomSeed + 1000 + sensorIndex);
        }

        /// <summary>
        /// Fire one ping.
        ///
        /// Returns the measured distance in metres, or null when no echo comes
        /// back — which a real module reports as a timeout, and which the
        /// median-of-5 upstream is there to absorb.
        /// </summary>
        public float? Ping()
        {
            if (_random.Chance(config.sonarDropoutProbability)) return null;

            float best = float.MaxValue;
            bool scattered = false;

            foreach (Vector3 direction in ConeDirections())
            {
                if (!Physics.Raycast(transform.position, direction, out RaycastHit hit,
                                     config.sonarMaxRange * 1.5f, echoMask, QueryTriggerInteraction.Ignore))
                    continue;

                // FR-6.7: a surface angled away from the sensor reflects the
                // pulse off to one side instead of back. A car's curved roof or
                // sloped windscreen does exactly this, and it is the documented
                // false-negative mode of the ultrasonic solution.
                float incidence = Vector3.Angle(-direction, hit.normal);
                if (incidence > config.sonarScatterAngleDeg && _random.Chance(config.sonarScatterProbability))
                {
                    scattered = true;
                    continue;
                }

                // The echo the module reports is the shortest path back, so the
                // ray that hits first wins the whole ping.
                if (hit.distance < best) best = hit.distance;
            }

            if (best == float.MaxValue)
            {
                // Nothing returned. If every candidate echo scattered, that is a
                // false "empty slot" over a car that is really there — the case
                // FR-6.7 asks to be characterised rather than hidden.
                return scattered ? (float?)null : config.sonarMaxRange;
            }

            float measured = best + _random.Gaussian(0f, config.sonarNoiseSigma);
            if (measured < config.sonarMinRange || measured > config.sonarMaxRange) return null;
            return measured;
        }

        /// <summary>
        /// Ray directions covering the cone: the axis, plus two rings at θ/4 and
        /// θ/2. Thirteen rays is enough to catch a car edge without making the
        /// sweep expensive, and the outer ring is exactly the beam boundary the
        /// footprint formula describes.
        /// </summary>
        private System.Collections.Generic.IEnumerable<Vector3> ConeDirections()
        {
            Vector3 axis = -transform.up;   // mounted looking straight down
            yield return axis;

            float half = config.sonarBeamAngleDeg * 0.5f;
            foreach (float tilt in new[] { half * 0.5f, half })
            {
                for (int i = 0; i < RingSegments; i++)
                {
                    float azimuth = 360f * i / RingSegments;
                    Quaternion rotation = Quaternion.AngleAxis(azimuth, axis) *
                                          Quaternion.AngleAxis(tilt, transform.right);
                    yield return rotation * axis;
                }
            }
        }

        /// <summary>Beam footprint diameter at a given range — doc 04 §4.1.</summary>
        public float FootprintDiameter(float distance) =>
            2f * distance * Mathf.Tan(config.sonarBeamAngleDeg * 0.5f * Mathf.Deg2Rad);

        private void OnDrawGizmosSelected()
        {
            if (config == null) config = SimConfig.Resolve();
            Gizmos.color = new Color(1f, 0.6f, 0f, 0.35f);
            float range = config.sonarMountHeight;
            float radius = FootprintDiameter(range) * 0.5f;
            Vector3 floor = transform.position - transform.up * range;
            Gizmos.DrawLine(transform.position, floor);
            DrawCircle(floor, radius);

            // The occupied threshold plane, so the 0.5 m margin is visible.
            Gizmos.color = new Color(1f, 0f, 0f, 0.5f);
            float threshold = config.sonarMountHeight - config.sonarOccupiedMargin;
            DrawCircle(transform.position - transform.up * threshold, FootprintDiameter(threshold) * 0.5f);
        }

        private void DrawCircle(Vector3 center, float radius)
        {
            const int steps = 24;
            Vector3 previous = center + transform.right * radius;
            for (int i = 1; i <= steps; i++)
            {
                float angle = 360f * i / steps;
                Vector3 next = center + Quaternion.AngleAxis(angle, transform.up) * (transform.right * radius);
                Gizmos.DrawLine(previous, next);
                previous = next;
            }
        }
    }
}
