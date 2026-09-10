using System.Collections.Generic;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// One zone camera — doc 04 §3.1 and FR-5.3.
    ///
    /// Renders twice per tick through the same Unity Camera:
    ///
    ///   1. the ordinary view, encoded to JPEG for the calibration editor, and
    ///      used for the frame-health check;
    ///   2. a segmentation mask — vehicles only, every material swapped for flat
    ///      white on black — from which the fill ratio is measured.
    ///
    /// The fill ratio is then
    ///
    ///     fill_ratio = |mask pixels inside polygon| / |polygon pixels|
    ///
    /// which is FR-5.3's area ratio in real pixel space, with real perspective,
    /// real foreshortening and real car-on-car occlusion. That is the whole
    /// reason for rendering rather than intersecting rectangles on the ground
    /// plane: a geometric overlap would be right by construction, and a metric
    /// that cannot be wrong cannot be evaluated.
    ///
    /// Materials are swapped rather than using Camera.SetReplacementShader,
    /// which URP silently ignores. A swap behaves the same in both pipelines.
    /// </summary>
    [RequireComponent(typeof(Camera))]
    public class VirtualCamera : MonoBehaviour
    {
        public SimConfig config;

        [Tooltip("Zone this camera monitors, as seeded in the platform.")]
        public int zoneId;

        [Tooltip("Row of LotLayout this camera covers.")]
        public int row;

        [Tooltip("Layer holding vehicle geometry. Obstacles live elsewhere so they produce no mask, exactly as a vehicle-class segmentation model produces none for a rubbish bin.")]
        public LayerMask vehicleLayer;

        private Camera _camera;
        private RenderTexture _target;
        private Texture2D _readback;
        private Material _maskMaterial;

        /// <summary>Slot codes in the order their polygons were registered.</summary>
        private readonly List<string> _slotCodes = new();
        private readonly Dictionary<string, List<Vector2>> _polygons = new();

        /// <summary>
        /// Per-pixel slot ownership, rebuilt only when polygons change.
        ///
        /// Without it each tick would run a point-in-polygon test per pixel per
        /// slot — five million tests for a 1280×720 frame and five slots. With
        /// it, a tick is one linear pass over the mask.
        /// </summary>
        private byte[] _slotIndexMap;
        private int[] _polygonPixelCount;
        private bool _mapDirty = true;

        /// <summary>Latest ordinary view as JPEG, for the snapshot server.</summary>
        public byte[] LatestJpeg { get; private set; }

        /// <summary>Mean brightness of the last ordinary render — doc 04 §3.6.</summary>
        public float LastBrightness { get; private set; } = 1f;

        private void Awake()
        {
            config = SimConfig.Resolve(config);
            _camera = GetComponent<Camera>();
            _camera.fieldOfView = config.cameraVerticalFov;
            _camera.enabled = false;   // rendered explicitly, not every frame

            _target = new RenderTexture(config.cameraWidth, config.cameraHeight_px, 24)
            {
                name = $"zone-{zoneId}-target",
            };
            _readback = new Texture2D(config.cameraWidth, config.cameraHeight_px, TextureFormat.RGB24, false);

            Shader maskShader = Shader.Find("SmartParkingSim/MaskUnlit");
            if (maskShader == null)
            {
                Debug.LogError("SmartParkingSim/MaskUnlit shader not found; fill_ratio will be wrong.");
                maskShader = Shader.Find("Unlit/Color");
            }
            _maskMaterial = new Material(maskShader) { color = Color.white };
        }

        /// <summary>
        /// Adopt polygons in normalised image coordinates, origin top-left —
        /// the convention the platform stores and the dashboard draws in.
        ///
        /// Called with the platform's own polygons when a retained zone config
        /// arrives, so editing a polygon in /admin/zones changes what the
        /// simulated camera measures. That is FR-5.2's loop, closed.
        /// </summary>
        public void SetPolygons(IReadOnlyDictionary<string, List<Vector2>> polygons)
        {
            _slotCodes.Clear();
            _polygons.Clear();
            foreach (var pair in polygons)
            {
                _slotCodes.Add(pair.Key);
                _polygons[pair.Key] = pair.Value;
            }
            _mapDirty = true;
        }

        /// <summary>
        /// Polygons derived from the scene itself, by projecting each slot's
        /// ground corners through this camera. Used before the platform has any
        /// calibration, and by tools/push_calibration.py to seed it.
        /// </summary>
        public Dictionary<string, List<Vector2>> ProjectSlotPolygons()
        {
            var result = new Dictionary<string, List<Vector2>>();
            foreach (var slot in LotLayout.AllSlots(config))
            {
                if (slot.Row != row) continue;

                var points = new List<Vector2>(4);
                bool visible = true;
                foreach (Vector3 corner in slot.Corners)
                {
                    Vector3 viewport = _camera.WorldToViewportPoint(corner);
                    if (viewport.z <= 0f) { visible = false; break; }
                    // Unity's viewport origin is bottom-left; image space is
                    // top-left. Forgetting this flip mirrors every polygon
                    // vertically and is invisible until the fill ratios are
                    // inexplicably wrong.
                    points.Add(new Vector2(Mathf.Clamp01(viewport.x), Mathf.Clamp01(1f - viewport.y)));
                }
                if (visible) result[slot.Code] = points;
            }
            return result;
        }

        /// <summary>
        /// Render both passes and measure. Returns fill ratio per slot code.
        /// Called by ZoneNode at the tick interval, never per frame.
        /// </summary>
        public Dictionary<string, float> Measure()
        {
            RenderOrdinaryView();
            return MeasureMask();
        }

        private void RenderOrdinaryView()
        {
            _camera.cullingMask = ~0;
            _camera.clearFlags = CameraClearFlags.Skybox;
            _camera.targetTexture = _target;
            _camera.Render();

            ReadInto(_readback);
            LatestJpeg = _readback.EncodeToJPG(80);

            Color32[] pixels = _readback.GetPixels32();
            long sum = 0;
            for (int i = 0; i < pixels.Length; i++) sum += pixels[i].r + pixels[i].g + pixels[i].b;
            LastBrightness = sum / (float)(pixels.Length * 3 * 255);
        }

        private Dictionary<string, float> MeasureMask()
        {
            var swapped = SwapVehicleMaterials();
            try
            {
                _camera.cullingMask = vehicleLayer;
                _camera.clearFlags = CameraClearFlags.SolidColor;
                _camera.backgroundColor = Color.black;
                _camera.targetTexture = _target;
                _camera.Render();
                ReadInto(_readback);
            }
            finally
            {
                RestoreMaterials(swapped);
                _camera.targetTexture = null;
            }

            EnsureSlotIndexMap();

            Color32[] pixels = _readback.GetPixels32();
            var hits = new int[_slotCodes.Count];

            for (int i = 0; i < pixels.Length; i++)
            {
                byte slot = _slotIndexMap[i];
                if (slot == 255) continue;
                // Anything not background is vehicle: the mask material is flat
                // white, so a mid-grey pixel can only be an edge.
                if (pixels[i].r > 127) hits[slot]++;
            }

            var ratios = new Dictionary<string, float>(_slotCodes.Count);
            for (int s = 0; s < _slotCodes.Count; s++)
            {
                int area = _polygonPixelCount[s];
                ratios[_slotCodes[s]] = area > 0 ? Mathf.Clamp01(hits[s] / (float)area) : 0f;
            }
            return ratios;
        }

        private void ReadInto(Texture2D destination)
        {
            RenderTexture previous = RenderTexture.active;
            RenderTexture.active = _target;
            destination.ReadPixels(new Rect(0, 0, _target.width, _target.height), 0, 0);
            destination.Apply(false);
            RenderTexture.active = previous;
        }

        private List<(Renderer renderer, Material[] materials)> SwapVehicleMaterials()
        {
            var swapped = new List<(Renderer, Material[])>();
            int layer = LayerMaskToIndex(vehicleLayer);

            foreach (var renderer in FindObjectsOfType<Renderer>())
            {
                if (renderer.gameObject.layer != layer) continue;
                swapped.Add((renderer, renderer.sharedMaterials));

                var flat = new Material[renderer.sharedMaterials.Length];
                for (int i = 0; i < flat.Length; i++) flat[i] = _maskMaterial;
                renderer.sharedMaterials = flat;
            }
            return swapped;
        }

        private static void RestoreMaterials(List<(Renderer renderer, Material[] materials)> swapped)
        {
            foreach (var (renderer, materials) in swapped)
                if (renderer != null) renderer.sharedMaterials = materials;
        }

        private static int LayerMaskToIndex(LayerMask mask)
        {
            int value = mask.value;
            for (int i = 0; i < 32; i++)
                if ((value & (1 << i)) != 0) return i;
            return 0;
        }

        private void EnsureSlotIndexMap()
        {
            if (!_mapDirty && _slotIndexMap != null) return;

            int width = _target.width, height = _target.height;
            _slotIndexMap = new byte[width * height];
            for (int i = 0; i < _slotIndexMap.Length; i++) _slotIndexMap[i] = 255;
            _polygonPixelCount = new int[_slotCodes.Count];

            for (int s = 0; s < _slotCodes.Count; s++)
            {
                List<Vector2> polygon = _polygons[_slotCodes[s]];
                RectInt bounds = PixelBounds(polygon, width, height);

                for (int y = bounds.yMin; y < bounds.yMax; y++)
                {
                    for (int x = bounds.xMin; x < bounds.xMax; x++)
                    {
                        // ReadPixels gives a bottom-up buffer; polygons are
                        // top-down. Flip once, here, rather than in the hot loop.
                        var point = new Vector2((x + 0.5f) / width, 1f - (y + 0.5f) / height);
                        if (!Contains(polygon, point)) continue;

                        int index = y * width + x;
                        // First polygon wins an overlap; slots should not
                        // overlap, and silently double-counting a pixel would
                        // inflate both their fill ratios.
                        if (_slotIndexMap[index] != 255) continue;
                        _slotIndexMap[index] = (byte)s;
                        _polygonPixelCount[s]++;
                    }
                }
            }
            _mapDirty = false;
        }

        private static RectInt PixelBounds(List<Vector2> polygon, int width, int height)
        {
            float minX = 1f, maxX = 0f, minY = 1f, maxY = 0f;
            foreach (Vector2 point in polygon)
            {
                minX = Mathf.Min(minX, point.x); maxX = Mathf.Max(maxX, point.x);
                minY = Mathf.Min(minY, point.y); maxY = Mathf.Max(maxY, point.y);
            }
            int x0 = Mathf.Clamp(Mathf.FloorToInt(minX * width), 0, width);
            int x1 = Mathf.Clamp(Mathf.CeilToInt(maxX * width), 0, width);
            // Polygon y is top-down, pixel y is bottom-up.
            int y0 = Mathf.Clamp(Mathf.FloorToInt((1f - maxY) * height), 0, height);
            int y1 = Mathf.Clamp(Mathf.CeilToInt((1f - minY) * height), 0, height);
            return new RectInt(x0, y0, x1 - x0, y1 - y0);
        }

        /// <summary>Even-odd ray crossing test.</summary>
        private static bool Contains(List<Vector2> polygon, Vector2 point)
        {
            bool inside = false;
            for (int i = 0, j = polygon.Count - 1; i < polygon.Count; j = i++)
            {
                Vector2 a = polygon[i], b = polygon[j];
                if (a.y > point.y == b.y > point.y) continue;
                float crossX = (b.x - a.x) * (point.y - a.y) / (b.y - a.y) + a.x;
                if (point.x < crossX) inside = !inside;
            }
            return inside;
        }

        private void OnDestroy()
        {
            if (_target != null) _target.Release();
            if (_maskMaterial != null) Destroy(_maskMaterial);
        }
    }
}
