using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEditor;
using UnityEngine;

namespace SmartParkingSim.EditorTools
{
    /// <summary>The lot in the editor, without pressing Play, from the same builder.</summary>
    public static class BuildPreview
    {
        private const string PreviewName = "Lot (preview)";

        [MenuItem("Smart Parking/Build Preview")]
        public static void Build()
        {
            Clear();
            LotBuilder.Build().Root.name = PreviewName;
        }

        [MenuItem("Smart Parking/Clear Preview")]
        public static void Clear()
        {
            GameObject existing = GameObject.Find(PreviewName);
            if (existing != null) VehicleFactory.DestroyNow(existing);
        }
    }
}
