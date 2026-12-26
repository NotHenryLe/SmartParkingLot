using System.IO;
using System.Linq;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace SmartParkingSim.EditorTools
{
    /// <summary>One picture of the lot for the report. Copied into the project by lot_picture.py, then removed.</summary>
    public static class LotPicture
    {
        private static readonly string[] Paint = { "#c0392b", "#2c3e50", "#ecf0f1", "#7f8c8d", "#2980b9", "#16a085", "#111111" };

        private static readonly string[] Cars = { "sedan", "hatchback", "suv_crossover", "van_minibus", "pickup" };
        private static readonly string[] Motorbikes = { "scooter", "underbone", "manual_moto", "big_bike" };

        public static void Take()
        {
            int code = 1;
            try
            {
                string[] args = System.Environment.GetCommandLineArgs();
                string to = args[System.Array.IndexOf(args, "-to") + 1];
                float[] v = args[System.Array.IndexOf(args, "-view") + 1].Split(',')
                    .Select(t => float.Parse(t, System.Globalization.CultureInfo.InvariantCulture)).ToArray();
                EditorSceneManager.OpenScene("Assets/SmartParkingSim/Scenes/Lot.unity");
                LotScene lot = LotBuilder.Build();
                var random = new System.Random(20261226);
                foreach (BayData bay in LotData.Bays)
                {
                    if (random.NextDouble() < 0.35) continue;
                    VehicleSpec spec = VehicleCatalog.For(bay.Accepts,
                        bay.Accepts == "car" ? Cars[random.Next(Cars.Length)] : Motorbikes[random.Next(Motorbikes.Length)],
                        new SimRandom(random.Next()));
                    GameObject body = VehicleFactory.Build(spec, VehicleFactory.ParseHex(Paint[random.Next(Paint.Length)]), bay.Code);
                    body.transform.position = new Vector3(bay.Centre.x, 0f, bay.Centre.y);
                    bool alongX = bay.MaxX - bay.MinX > bay.MaxZ - bay.MinZ;
                    body.transform.rotation = Quaternion.Euler(0f, alongX ? 90f : 0f, 0f);
                }
                var camera = new GameObject("ReportCamera").AddComponent<Camera>();
                camera.enabled = false;
                camera.fieldOfView = v[6];
                camera.farClipPlane = 300f;
                camera.clearFlags = CameraClearFlags.SolidColor;
                camera.backgroundColor = new Color(0.90f, 0.93f, 0.96f);
                camera.transform.position = new Vector3(v[0], v[1], v[2]);
                camera.transform.LookAt(new Vector3(v[3], v[4], v[5]));
                var target = new RenderTexture(2400, 1200, 24) { antiAliasing = 8 };
                target.Create();
                // The batcher draws every new material in the colours of the first one until a frame has passed.
                UnityEngine.Rendering.GraphicsSettings.useScriptableRenderPipelineBatching = false;
                CameraCapture.RenderInto(camera, target);
                CameraCapture.RenderInto(camera, target);
                var flat = new RenderTexture(2400, 1200, 0);
                Graphics.Blit(target, flat);
                File.WriteAllBytes(to, CameraCapture.ReadBack(flat).EncodeToJPG(90));
                Debug.Log("[report] picture written");
                code = 0;
            }
            catch (System.Exception error)
            {
                Debug.LogError("[report] " + error);
            }
            EditorApplication.Exit(code);
        }
    }
}
