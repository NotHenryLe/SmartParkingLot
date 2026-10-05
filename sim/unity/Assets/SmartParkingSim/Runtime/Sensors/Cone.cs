using System.Collections.Generic;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// The rays of an ultrasonic cone (spec section 5.1): the axis, and rings of
    /// six at θ/4 and θ/2. The outer ring is the beam's edge, the boundary doc 04
    /// section 4.1's footprint D(d) = 2·d·tan(θ/2) describes.
    /// </summary>
    public static class Cone
    {
        public const int RingSegments = 6;

        public static List<Vector3> Directions(Vector3 axis, float beamAngleDeg)
        {
            axis = axis.normalized;
            Vector3 helper = Mathf.Abs(axis.y) < 0.99f ? Vector3.up : Vector3.forward;
            Vector3 side = Vector3.Cross(axis, helper).normalized;
            var rays = new List<Vector3> { axis };
            float half = beamAngleDeg / 2f;
            foreach (float tilt in new[] { half / 2f, half })
            {
                Vector3 tilted = Quaternion.AngleAxis(tilt, side) * axis;
                for (int i = 0; i < RingSegments; i++)
                    rays.Add(Quaternion.AngleAxis(360f * i / RingSegments, axis) * tilted);
            }
            return rays;
        }
    }
}
