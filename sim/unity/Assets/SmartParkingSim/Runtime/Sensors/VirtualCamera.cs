using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    public readonly struct CameraResult
    {
        /// <summary>Each bay's fill ratio, in the map's code order; null before calibration.</summary>
        public readonly float[] Fills;
        /// <summary>The colour frame's mean brightness, 0 to 1.</summary>
        public readonly float Brightness;
        public readonly int InferenceMs;

        public CameraResult(float[] fills, float brightness, int inferenceMs)
        {
            Fills = fills;
            Brightness = brightness;
            InferenceMs = inferenceMs;
        }
    }

    /// <summary>
    /// One zone's camera at its generated pose (spec section 5.2). Each tick it
    /// renders a mask: only vehicles of the zone's class, flat white on black, by
    /// swapping their materials for one unlit white material for the render. The
    /// other class and the bins are left out, so a motorbike in a car bay gives no
    /// mask there while the sonar sees it; occlusion and perspective are real.
    /// Then the colour frame, for the frame-health check and the snapshot server.
    /// </summary>
    public sealed class VirtualCamera : IDisposable
    {
        public readonly CameraRig Rig;
        public readonly string Accepts;

        private readonly Camera _camera;
        private readonly Material _mask;
        private readonly RenderTexture _target;
        private readonly Texture2D _readback;
        private readonly byte[] _pixels;

        public VirtualCamera(CameraRig rig, string accepts, Camera camera, Material mask)
        {
            Rig = rig;
            Accepts = accepts;
            _camera = camera;
            _mask = mask;
            _target = new RenderTexture(rig.Width, rig.Height, 24, RenderTextureFormat.ARGB32);
            _target.Create();
            _readback = new Texture2D(rig.Width, rig.Height, TextureFormat.RGB24, false);
            _pixels = new byte[rig.Width * rig.Height * 3];
        }

        public byte[] LatestJpeg { get; private set; }

        public CameraResult Capture(SlotIndexMap map, IEnumerable<Vehicle> vehicles, bool covered)
        {
            var watch = System.Diagnostics.Stopwatch.StartNew();
            float[] fills = null;
            if (map != null)
            {
                RenderMask(vehicles.ToList());
                Read();
                fills = map.Fill(_pixels, 3);
            }
            Render(covered ? 0 : _camera.cullingMask, covered);
            Read();
            float brightness = MeanBrightness();
            LatestJpeg = _readback.EncodeToJPG(75);
            return new CameraResult(fills, brightness, (int)watch.ElapsedMilliseconds);
        }

        private void RenderMask(List<Vehicle> vehicles)
        {
            try
            {
                foreach (Vehicle vehicle in vehicles)
                {
                    if (vehicle.Spec.Class == Accepts) vehicle.ShowAs(_mask);
                    else vehicle.Hide();
                }
                Render(1 << VehicleFactory.VehicleLayer, black: true);
            }
            finally
            {
                foreach (Vehicle vehicle in vehicles) vehicle.Restore();
            }
        }

        /// <summary>Render with this culling mask; on black when asked (a mask, or a covered lens).</summary>
        private void Render(int cullingMask, bool black)
        {
            int previousMask = _camera.cullingMask;
            CameraClearFlags previousClear = _camera.clearFlags;
            Color previousBackground = _camera.backgroundColor;
            try
            {
                _camera.cullingMask = cullingMask;
                if (black)
                {
                    _camera.clearFlags = CameraClearFlags.SolidColor;
                    _camera.backgroundColor = Color.black;
                }
                CameraCapture.RenderInto(_camera, _target);
            }
            finally
            {
                _camera.cullingMask = previousMask;
                _camera.clearFlags = previousClear;
                _camera.backgroundColor = previousBackground;
            }
        }

        private void Read()
        {
            CameraCapture.ReadBack(_target, _readback);
            _readback.GetRawTextureData<byte>().CopyTo(_pixels);
        }

        /// <summary>Mean brightness over every 16th pixel.</summary>
        private float MeanBrightness()
        {
            long sum = 0;
            int count = 0;
            for (int i = 0; i + 2 < _pixels.Length; i += 48)
            {
                sum += _pixels[i] + _pixels[i + 1] + _pixels[i + 2];
                count++;
            }
            return count == 0 ? 0f : sum / (count * 3f * 255f);
        }

        public void Dispose()
        {
            _target.Release();
            VehicleFactory.DestroyNow(_target);
            VehicleFactory.DestroyNow(_readback);
        }
    }

    /// <summary>
    /// The seven cameras and their zone nodes. At most one zone renders a frame,
    /// the most overdue, so the renders are staggered across the tick (spec
    /// section 5.2); each frame goes to the snapshot server.
    /// </summary>
    public sealed class ZoneCameras
    {
        private readonly List<(VirtualCamera camera, ZoneNode node)> _cameras;
        private readonly SimConfig _config;
        private readonly SnapshotServer _snapshots;
        private readonly Dictionary<int, double> _due = new Dictionary<int, double>();

        public ZoneCameras(IEnumerable<(VirtualCamera camera, ZoneNode node)> cameras, SimConfig config,
                           SnapshotServer snapshots)
        {
            _cameras = cameras.ToList();
            _config = config;
            _snapshots = snapshots;
        }

        public void Start(double now)
        {
            for (int i = 0; i < _cameras.Count; i++)
                _due[_cameras[i].camera.Rig.ZoneId] = now + _config.zoneTickS * i / _cameras.Count;
        }

        public void Update(double now, IEnumerable<Vehicle> vehicles, Func<double, DateTime> utcAt)
        {
            int next = -1;
            double earliest = double.MaxValue;
            for (int i = 0; i < _cameras.Count; i++)
            {
                double due = _due[_cameras[i].camera.Rig.ZoneId];
                if (due <= now && due < earliest)
                {
                    earliest = due;
                    next = i;
                }
            }
            if (next < 0) return;
            (VirtualCamera camera, ZoneNode node) = _cameras[next];
            int zoneId = camera.Rig.ZoneId;
            CameraResult result = camera.Capture(node.MapFor(zoneId), vehicles, _config.coveredZoneId == zoneId);
            _snapshots?.SetFrame(zoneId, camera.LatestJpeg);
            bool healthy = result.Brightness >= _config.frameHealthMinBrightness;
            node.Report(zoneId, result.Fills, healthy, result.InferenceMs, now, utcAt(now));
            _due[zoneId] = now + node.TickFor(zoneId);
        }
    }
}
