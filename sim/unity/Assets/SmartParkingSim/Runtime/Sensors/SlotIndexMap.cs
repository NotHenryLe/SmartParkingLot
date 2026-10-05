using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// Which bay each pixel of a zone camera's image belongs to, for FR-5.3:
    /// fill_ratio = mask pixels inside a bay's polygon / the polygon's pixels.
    /// Rebuilt whenever the zone's polygons change. Polygons are normalised
    /// image coordinates with the origin at the top-left, as the platform stores
    /// them; the index rows run bottom-up, as ReadPixels returns them. Where two
    /// polygons overlap, the first in code order owns the pixel.
    /// </summary>
    public sealed class SlotIndexMap
    {
        public readonly int Width;
        public readonly int Height;
        public readonly IReadOnlyList<string> Codes;

        private readonly byte[] _index;
        private readonly int[] _pixels;

        public SlotIndexMap(int width, int height, IReadOnlyList<(string code, Vector2[] polygon)> bays)
        {
            if (bays.Count > 254) throw new System.ArgumentException("at most 254 bays in one image");
            Width = width;
            Height = height;
            Codes = bays.Select(b => b.code).ToList();
            _index = new byte[width * height];
            _pixels = new int[bays.Count];
            for (int bay = 0; bay < bays.Count; bay++)
            {
                Vector2[] polygon = bays[bay].polygon.Select(p => new Vector2(p.x * width, p.y * height)).ToArray();
                int x0 = Mathf.Max(0, Mathf.FloorToInt(polygon.Min(p => p.x)));
                int x1 = Mathf.Min(width - 1, Mathf.CeilToInt(polygon.Max(p => p.x)));
                int y0 = Mathf.Max(0, Mathf.FloorToInt(polygon.Min(p => p.y)));
                int y1 = Mathf.Min(height - 1, Mathf.CeilToInt(polygon.Max(p => p.y)));
                for (int y = y0; y <= y1; y++)
                {
                    for (int x = x0; x <= x1; x++)
                    {
                        if (!LotMath.Contains(polygon, new Vector2(x + 0.5f, y + 0.5f))) continue;
                        int i = (height - 1 - y) * width + x;
                        if (_index[i] != 0) continue;
                        _index[i] = (byte)(bay + 1);
                        _pixels[bay]++;
                    }
                }
            }
        }

        public int PixelsOf(int bay) => _pixels[bay];

        /// <summary>Each bay's fill ratio; a mask pixel counts when its first (red) byte is over 127.</summary>
        public float[] Fill(byte[] mask, int bytesPerPixel)
        {
            var hits = new int[_pixels.Length];
            for (int i = 0; i < _index.Length; i++)
            {
                int bay = _index[i];
                if (bay != 0 && mask[i * bytesPerPixel] > 127) hits[bay - 1]++;
            }
            var fills = new float[_pixels.Length];
            for (int bay = 0; bay < fills.Length; bay++)
                fills[bay] = _pixels[bay] > 0 ? hits[bay] / (float)_pixels[bay] : 0f;
            return fills;
        }
    }
}
