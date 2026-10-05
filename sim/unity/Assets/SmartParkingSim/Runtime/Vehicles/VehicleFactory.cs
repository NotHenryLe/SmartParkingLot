using System.Collections.Generic;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// Vehicles and obstacles from Unity primitives at their catalog sizes.
    /// Plain to look at and exact in size: dimensions are what the sensors
    /// respond to, and nothing needs an asset licence (CON-3). Colliders sit on
    /// the parts a sonar's echo can return from; wheels have none.
    /// </summary>
    public static class VehicleFactory
    {
        public const string VehicleLayerName = "SplVehicle";
        public const string ObstacleLayerName = "SplObstacle";

        private static readonly Dictionary<Color, Material> Materials = new Dictionary<Color, Material>();

        public static int VehicleLayer => RequireLayer(VehicleLayerName);
        public static int ObstacleLayer => RequireLayer(ObstacleLayerName);

        public static GameObject Build(VehicleSpec spec, Color colour, string name)
        {
            var root = new GameObject(name) { layer = VehicleLayer };
            if (spec.IsMotorbike) BuildMotorbike(root, spec, colour);
            else BuildCar(root, spec, colour);
            // Moved by its transform every frame: a kinematic body is how PhysX
            // expects moving colliders to be declared.
            var body = root.AddComponent<Rigidbody>();
            body.isKinematic = true;
            body.useGravity = false;
            return root;
        }

        public static GameObject BuildObstacle(string name)
        {
            var root = new GameObject(name) { layer = ObstacleLayer };
            AddBox(root, "Bin", MaterialFor(new Color(0.25f, 0.45f, 0.30f)), root.layer,
                new Vector3(0f, 0.55f, 0f), new Vector3(0.6f, 1.1f, 0.6f), collider: true);
            return root;
        }

        private static void BuildCar(GameObject root, VehicleSpec spec, Color colour)
        {
            int layer = root.layer;
            float wheelRadius = 0.32f;
            float bonnet = spec.Height * 0.55f;
            AddBox(root, "Hull", MaterialFor(colour), layer,
                new Vector3(0f, (wheelRadius + bonnet) / 2f, 0f),
                new Vector3(spec.Width, bonnet - wheelRadius, spec.Length), collider: true);
            AddBox(root, "Cabin", MaterialFor(new Color(0.10f, 0.12f, 0.15f)), layer,
                new Vector3(0f, (bonnet + spec.Height) / 2f, -spec.Length * 0.05f),
                new Vector3(spec.Width * 0.88f, spec.Height - bonnet, spec.Length * 0.6f), collider: true);
            Material tyre = MaterialFor(new Color(0.06f, 0.06f, 0.07f));
            float axleZ = spec.Length * 0.32f;
            float axleX = spec.Width * 0.5f - wheelRadius * 0.35f;
            AddWheel(root, "WheelFL", tyre, layer, new Vector3(-axleX, wheelRadius, axleZ), wheelRadius, 0.22f);
            AddWheel(root, "WheelFR", tyre, layer, new Vector3(axleX, wheelRadius, axleZ), wheelRadius, 0.22f);
            AddWheel(root, "WheelRL", tyre, layer, new Vector3(-axleX, wheelRadius, -axleZ), wheelRadius, 0.22f);
            AddWheel(root, "WheelRR", tyre, layer, new Vector3(axleX, wheelRadius, -axleZ), wheelRadius, 0.22f);
        }

        private static void BuildMotorbike(GameObject root, VehicleSpec spec, Color colour)
        {
            int layer = root.layer;
            float wheelRadius = 0.30f;
            Material paint = MaterialFor(colour);
            Material dark = MaterialFor(new Color(0.08f, 0.08f, 0.09f));
            // Wide and long enough that the nadir camera's mask fills about half
            // the 1.0 x 2.2 m bay (0.51 at worst, plan 3's projection check),
            // as a scooter's body and floorboard do; its top stays under the saddle.
            AddBox(root, "Body", paint, layer, new Vector3(0f, 0.495f, 0f),
                new Vector3(spec.Width * 0.85f, 0.49f, spec.Length * 0.8f), collider: true);
            AddBox(root, "Saddle", paint, layer,
                new Vector3(0f, VehicleCatalog.SaddleHeight - 0.03f, -spec.Length * 0.12f),
                new Vector3(0.30f, 0.06f, 0.60f), collider: true);
            AddBox(root, "Fork", dark, layer,
                new Vector3(0f, (spec.Height + wheelRadius) / 2f, spec.Length * 0.32f),
                new Vector3(0.06f, spec.Height - wheelRadius, 0.06f), collider: false);
            AddBox(root, "Handlebar", dark, layer,
                new Vector3(0f, spec.Height - 0.02f, spec.Length * 0.32f),
                new Vector3(spec.Width, 0.04f, 0.06f), collider: true);
            AddWheel(root, "WheelF", dark, layer, new Vector3(0f, wheelRadius, spec.HalfLength - wheelRadius), wheelRadius, 0.10f);
            AddWheel(root, "WheelR", dark, layer, new Vector3(0f, wheelRadius, -(spec.HalfLength - wheelRadius)), wheelRadius, 0.10f);
        }

        private static void AddBox(GameObject parent, string name, Material material, int layer,
                                   Vector3 localPosition, Vector3 size, bool collider)
        {
            var box = GameObject.CreatePrimitive(PrimitiveType.Cube);
            box.name = name;
            box.layer = layer;
            box.transform.SetParent(parent.transform, false);
            box.transform.localPosition = localPosition;
            box.transform.localScale = size;
            box.GetComponent<Renderer>().sharedMaterial = material;
            if (!collider) RemoveCollider(box);
        }

        private static void AddWheel(GameObject parent, string name, Material material, int layer,
                                     Vector3 localPosition, float radius, float thickness)
        {
            var wheel = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            wheel.name = name;
            wheel.layer = layer;
            wheel.transform.SetParent(parent.transform, false);
            wheel.transform.localPosition = localPosition;
            // A cylinder stands on its end; roll it so its axle runs along x.
            wheel.transform.localRotation = Quaternion.Euler(0f, 0f, 90f);
            wheel.transform.localScale = new Vector3(radius * 2f, thickness / 2f, radius * 2f);
            wheel.GetComponent<Renderer>().sharedMaterial = material;
            RemoveCollider(wheel);
        }

        /// <summary>One material per colour, shared, so a long run does not leak materials.</summary>
        public static Material MaterialFor(Color colour)
        {
            if (Materials.TryGetValue(colour, out Material cached) && cached != null) return cached;
            Shader shader = Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Standard");
            var material = new Material(shader);
            if (material.HasProperty("_BaseColor")) material.SetColor("_BaseColor", colour);
            if (material.HasProperty("_Color")) material.SetColor("_Color", colour);
            Materials[colour] = material;
            return material;
        }

        public static Color ParseHex(string hex) =>
            ColorUtility.TryParseHtmlString(hex, out Color colour) ? colour : Color.grey;

        /// <summary>Destroy now in edit mode (tests, the preview), at frame end in play mode.</summary>
        public static void DestroyNow(Object target)
        {
            if (target == null) return;
            if (Application.isPlaying) Object.Destroy(target);
            else Object.DestroyImmediate(target);
        }

        /// <summary>
        /// Removes a freshly created primitive's collider at once, in Play mode too: a
        /// deferred Destroy would leave the part echoing for the rest of the frame.
        /// </summary>
        public static void RemoveCollider(GameObject primitive)
        {
            Collider collider = primitive.GetComponent<Collider>();
            if (collider != null) Object.DestroyImmediate(collider);
        }

        private static int RequireLayer(string layerName)
        {
            int layer = LayerMask.NameToLayer(layerName);
            if (layer < 0)
                throw new System.InvalidOperationException(
                    $"Layer '{layerName}' is missing from ProjectSettings/TagManager.asset (plan 3 task 1).");
            return layer;
        }
    }
}
