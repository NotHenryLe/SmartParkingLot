using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// Builds a vehicle from primitives at the catalogue's real dimensions.
    ///
    /// Deliberately not an imported model. Three reasons, in order of weight:
    /// the sensors respond to dimensions and silhouette, not to polish; every
    /// downloaded asset needs a licence check under CON-3; and a scene that
    /// builds itself from code has nothing to go missing when the project moves
    /// between machines.
    ///
    /// The body is two boxes — a lower hull to the bonnet line and a narrower
    /// cabin above it — plus four wheels. That profile matters: an overhead
    /// sonar aimed 2.25 m behind the front line reads the cabin on a saloon and
    /// the bonnet on a car parked well forward, which is exactly the spread doc
    /// 04 §4.4 lists when it argues the threshold has margin.
    /// </summary>
    public static class VehicleFactory
    {
        public const string VehicleLayerName = "SplVehicle";
        public const string ObstacleLayerName = "SplObstacle";

        public static GameObject Build(
            VehicleCatalog.Spec spec, VehicleCatalog.Paint paint, string name, int layer)
        {
            var root = new GameObject(name);
            root.layer = layer;

            float cabinLength = spec.Length * spec.CabinLengthFraction;
            float cabinWidth = spec.Width * 0.88f;
            float hullHeight = spec.BonnetHeight;
            float cabinHeight = spec.Height - spec.BonnetHeight;
            float wheelRadius = Mathf.Min(0.34f, hullHeight * 0.42f);

            Material paintMaterial = MakeMaterial(paint.Rgb);
            Material glassMaterial = MakeMaterial(new Color(0.10f, 0.12f, 0.15f));
            Material tyreMaterial = MakeMaterial(new Color(0.06f, 0.06f, 0.07f));

            // Lower hull: sits on the wheels, its top is the bonnet line.
            AddBox(root, "Hull", paintMaterial, layer,
                new Vector3(0f, wheelRadius + (hullHeight - wheelRadius) * 0.5f, 0f),
                new Vector3(spec.Width, hullHeight - wheelRadius, spec.Length));

            // Cabin: narrower and shorter, set slightly back, so the silhouette
            // from an elevated camera is a car rather than a brick.
            AddBox(root, "Cabin", glassMaterial, layer,
                new Vector3(0f, hullHeight + cabinHeight * 0.5f, -spec.Length * 0.05f),
                new Vector3(cabinWidth, cabinHeight, cabinLength));

            float axleZ = spec.Length * 0.32f;
            float axleX = spec.Width * 0.5f - wheelRadius * 0.35f;
            AddWheel(root, "WheelFL", tyreMaterial, layer, new Vector3(-axleX, wheelRadius, axleZ), wheelRadius);
            AddWheel(root, "WheelFR", tyreMaterial, layer, new Vector3(axleX, wheelRadius, axleZ), wheelRadius);
            AddWheel(root, "WheelRL", tyreMaterial, layer, new Vector3(-axleX, wheelRadius, -axleZ), wheelRadius);
            AddWheel(root, "WheelRR", tyreMaterial, layer, new Vector3(axleX, wheelRadius, -axleZ), wheelRadius);

            return root;
        }

        /// <summary>
        /// A non-vehicle obstacle: a bin or a motorbike left in a slot.
        ///
        /// Built on the obstacle layer, so the camera's vehicle-only culling
        /// mask never sees it and it contributes nothing to the mask — precisely
        /// as a vehicle-class segmentation model produces no mask for a bin. The
        /// sonar, which measures geometry and cannot tell what it is looking at,
        /// reports the slot occupied.
        ///
        /// That is the disagreement doc 01 §7 says belongs in the comparison
        /// chapter, and neither sensor is malfunctioning when it happens.
        /// </summary>
        public static GameObject BuildObstacle(string name, int layer)
        {
            var root = new GameObject(name) { layer = layer };
            Material material = MakeMaterial(new Color(0.25f, 0.45f, 0.30f));
            AddBox(root, "Body", material, layer,
                new Vector3(0f, 0.55f, 0f), new Vector3(0.7f, 1.1f, 0.7f));
            return root;
        }

        private static void AddBox(
            GameObject parent, string name, Material material, int layer,
            Vector3 localPosition, Vector3 size)
        {
            var box = GameObject.CreatePrimitive(PrimitiveType.Cube);
            box.name = name;
            box.layer = layer;
            box.transform.SetParent(parent.transform, false);
            box.transform.localPosition = localPosition;
            box.transform.localScale = size;
            box.GetComponent<Renderer>().sharedMaterial = material;
            // Colliders are what the sonar rays hit, so they must be present and
            // must match the visible geometry.
            box.GetComponent<BoxCollider>().enabled = true;
        }

        private static void AddWheel(
            GameObject parent, string name, Material material, int layer,
            Vector3 localPosition, float radius)
        {
            var wheel = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            wheel.name = name;
            wheel.layer = layer;
            wheel.transform.SetParent(parent.transform, false);
            wheel.transform.localPosition = localPosition;
            // Unity's cylinder stands on its end; roll it onto the x axis.
            wheel.transform.localRotation = Quaternion.Euler(0f, 0f, 90f);
            wheel.transform.localScale = new Vector3(radius * 2f, 0.11f, radius * 2f);
            wheel.GetComponent<Renderer>().sharedMaterial = material;
            // A capsule/cylinder collider on each wheel adds nothing the hull
            // does not already give the sonar, and costs four contacts per car.
            Object.Destroy(wheel.GetComponent<Collider>());
        }

        /// <summary>
        /// A material that works in both render pipelines.
        ///
        /// URP's Lit shader and the Built-in Standard shader use different
        /// property names for the base colour, so both are set; whichever the
        /// active pipeline understands takes effect.
        /// </summary>
        public static Material MakeMaterial(Color color)
        {
            Shader shader = Shader.Find("Universal Render Pipeline/Lit")
                            ?? Shader.Find("Standard")
                            ?? Shader.Find("SmartParkingSim/MaskUnlit");

            var material = new Material(shader);
            if (material.HasProperty("_BaseColor")) material.SetColor("_BaseColor", color);
            if (material.HasProperty("_Color")) material.SetColor("_Color", color);
            return material;
        }

        /// <summary>
        /// Layers cannot be created at runtime, so this reports what is missing
        /// rather than silently putting vehicles on Default — where the camera's
        /// culling mask would catch the ground plane too and every fill ratio
        /// would read 1.0.
        /// </summary>
        public static int RequireLayer(string layerName)
        {
            int layer = LayerMask.NameToLayer(layerName);
            if (layer < 0)
            {
                Debug.LogError(
                    $"Layer '{layerName}' does not exist. Add it in " +
                    "Project Settings → Tags and Layers, or run Smart Parking → Build Scene, " +
                    "which checks for it.");
                return 0;
            }
            return layer;
        }
    }
}
