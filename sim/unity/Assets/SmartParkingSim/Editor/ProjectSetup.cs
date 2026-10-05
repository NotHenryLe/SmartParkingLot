using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace SmartParkingSim.EditorTools
{
    /// <summary>
    /// Generates the bootstrap scene (spec section 4.1): a light, a viewing camera
    /// and the SimRunner, nothing else, so the scene cannot drift from the lot,
    /// which SimRunner builds from LotData at Play.
    /// </summary>
    public static class ProjectSetup
    {
        public const string ScenePath = "Assets/SmartParkingSim/Scenes/Lot.unity";

        [MenuItem("Smart Parking/Create Lot Scene")]
        public static void CreateLotScene()
        {
            Scene scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var sun = new GameObject("Sun").AddComponent<Light>();
            sun.type = LightType.Directional;
            sun.intensity = 1.2f;
            sun.transform.rotation = Quaternion.Euler(55f, -30f, 0f);
            var view = new GameObject("Viewing Camera").AddComponent<Camera>();
            view.gameObject.tag = "MainCamera";
            view.transform.position = new Vector3(21f, 48f, -30f);
            view.transform.LookAt(new Vector3(21f, 0f, 8f));
            view.farClipPlane = 200f;
            new GameObject("SimRunner").AddComponent<SimRunner>();
            Directory.CreateDirectory(Path.GetDirectoryName(ScenePath));
            EditorSceneManager.SaveScene(scene, ScenePath);
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            Debug.Log($"[setup] wrote {ScenePath}");
        }

        /// <summary>Batch entry: -executeMethod SmartParkingSim.EditorTools.ProjectSetup.CreateLotSceneInBatch</summary>
        public static void CreateLotSceneInBatch()
        {
            CreateLotScene();
            EditorApplication.Exit(0);
        }
    }
}
