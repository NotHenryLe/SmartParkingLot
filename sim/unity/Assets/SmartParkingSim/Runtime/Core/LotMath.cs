using UnityEngine;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// The lot plan's (x, z) in metres is Unity's world (x, 0, z), with +y up
    /// (spec 2026-10-05 section 3.2). This is the one place that says so.
    /// </summary>
    public static class LotMath
    {
        public static Vector3 ToWorld(Vector2 plan, float y = 0f) => new Vector3(plan.x, y, plan.y);

        public static Vector2 ToPlan(Vector3 world) => new Vector2(world.x, world.z);

        /// <summary>Even-odd test of a point against a closed polygon.</summary>
        public static bool Contains(Vector2[] polygon, Vector2 point)
        {
            bool inside = false;
            for (int i = 0, j = polygon.Length - 1; i < polygon.Length; j = i++)
            {
                Vector2 a = polygon[i], b = polygon[j];
                if (a.y > point.y == b.y > point.y) continue;
                float crossX = (b.x - a.x) * (point.y - a.y) / (b.y - a.y) + a.x;
                if (point.x < crossX) inside = !inside;
            }
            return inside;
        }
    }
}
