using UnityEngine;
using UnityEngine.Rendering;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// Renders one camera into a texture on demand, and reads it back.
    ///
    /// URP does not support Camera.Render; its on-demand path is a render
    /// request (spec 2026-10-05 section 14). The fallback exists for a pipeline
    /// that reports it cannot take the request, and LastPath says which ran,
    /// which is what Task 1's render spike prints.
    /// </summary>
    public static class CameraCapture
    {
        public static string LastPath { get; private set; } = "none";

        public static void RenderInto(Camera camera, RenderTexture target)
        {
            var request = new RenderPipeline.StandardRequest { destination = target };
            if (RenderPipeline.SupportsRenderRequest(camera, request))
            {
                RenderPipeline.SubmitRenderRequest(camera, request);
                LastPath = "StandardRequest";
                return;
            }

            RenderTexture previous = camera.targetTexture;
            camera.targetTexture = target;
            camera.Render();
            camera.targetTexture = previous;
            LastPath = "Camera.Render";
        }

        /// <summary>Copy a render texture into a CPU texture. Row 0 is the bottom row.</summary>
        public static Texture2D ReadBack(RenderTexture source, Texture2D destination = null)
        {
            destination ??= new Texture2D(source.width, source.height, TextureFormat.RGB24, false);
            RenderTexture previous = RenderTexture.active;
            RenderTexture.active = source;
            destination.ReadPixels(new Rect(0, 0, source.width, source.height), 0, 0);
            destination.Apply(false);
            RenderTexture.active = previous;
            return destination;
        }
    }
}
