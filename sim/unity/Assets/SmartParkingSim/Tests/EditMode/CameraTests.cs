using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net.Sockets;
using System.Text;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Sensors;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Spec 2026-10-05 sections 5.2, 5.3 and 8.2: the index map, the zone node, the snapshot server.</summary>
    public class CameraTests
    {
        private static readonly DateTime Ts = new DateTime(2026, 10, 6, 0, 0, 0, DateTimeKind.Utc);

        private static byte[] MaskWhere(int width, int height, Func<int, int, bool> set)
        {
            var mask = new byte[width * height * 3];
            for (int row = 0; row < height; row++)
            {
                for (int x = 0; x < width; x++)
                {
                    if (set(x, row)) mask[(row * width + x) * 3] = 255;
                }
            }
            return mask;
        }

        private static ZoneNode NodeM1(RecordingBridge bridge) =>
            new ZoneNode("zone-m-1", LotData.Cameras.Where(r => r.NodeId == "zone-m-1"), new SimConfig(), bridge);

        /// <summary>Zone 1's ten bays as thin strips across the image, in code order.</summary>
        private static ZoneConfig ConfigOfZone1(double? tOccupied = null, List<int> nOfM = null) => new ZoneConfig
        {
            zone_id = 1,
            ts = Ts,
            event_id = "test",
            t_occupied = tOccupied,
            n_of_m = nOfM,
            slots = LotData.Bays.Where(b => b.ZoneId == 1).Select((bay, k) => new SlotConfig
            {
                slot_id = bay.Code,
                polygon = new List<List<double>>
                {
                    new List<double> { k * 0.1, 0.0 },
                    new List<double> { k * 0.1 + 0.08, 0.0 },
                    new List<double> { k * 0.1 + 0.08, 1.0 },
                    new List<double> { k * 0.1, 1.0 },
                },
            }).ToList(),
        };

        /// <summary>M1-01 at the given fill, the other nine at 0.1.</summary>
        private static float[] Fills(float first) =>
            Enumerable.Range(0, 10).Select(k => k == 0 ? first : 0.1f).ToArray();

        private static string Get(int port, string path, out int status)
        {
            using var client = new TcpClient("127.0.0.1", port);
            using NetworkStream stream = client.GetStream();
            byte[] request = Encoding.ASCII.GetBytes($"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n");
            stream.Write(request, 0, request.Length);
            using var reader = new StreamReader(stream, Encoding.ASCII);
            string response = reader.ReadToEnd();
            status = int.Parse(response.Split(' ')[1]);
            return response.Substring(response.IndexOf("\r\n\r\n", StringComparison.Ordinal) + 4);
        }

        [Test]
        public void A_bay_owns_the_pixels_inside_its_polygon_with_rows_bottom_up()
        {
            var topLeft = new[] { new Vector2(0f, 0f), new Vector2(0.5f, 0f), new Vector2(0.5f, 0.5f), new Vector2(0f, 0.5f) };
            var map = new SlotIndexMap(8, 4, new List<(string, Vector2[])> { ("A", topLeft) });
            Assert.AreEqual(8, map.PixelsOf(0));
            Assert.AreEqual(0f, map.Fill(MaskWhere(8, 4, (x, row) => x < 4 && row < 2), 3)[0]);
            Assert.AreEqual(1f, map.Fill(MaskWhere(8, 4, (x, row) => x < 4 && row >= 2), 3)[0]);
        }

        [Test]
        public void The_fill_ratio_is_mask_pixels_inside_over_the_polygons_pixels()
        {
            var whole = new[] { new Vector2(0f, 0f), new Vector2(1f, 0f), new Vector2(1f, 1f), new Vector2(0f, 1f) };
            var map = new SlotIndexMap(10, 10, new List<(string, Vector2[])> { ("A", whole) });
            Assert.AreEqual(100, map.PixelsOf(0));
            Assert.AreEqual(0.5f, map.Fill(MaskWhere(10, 10, (x, row) => x < 5), 3)[0], 1e-6f);
        }

        [Test]
        public void A_zone_publishes_nothing_until_its_polygons_arrive()
        {
            var bridge = new RecordingBridge();
            ZoneNode node = NodeM1(bridge);
            node.Report(1, Fills(0.6f), true, 12, 0.0, Ts);
            Assert.IsFalse(node.IsCalibrated(1));
            Assert.IsEmpty(bridge.Published);
            node.Apply(ConfigOfZone1());
            Assert.IsTrue(node.IsCalibrated(1));
            Assert.IsFalse(node.IsCalibrated(2));
            CollectionAssert.AreEqual(LotData.Bays.Where(b => b.ZoneId == 1).Select(b => b.Code), node.MapFor(1).Codes);
        }

        [Test]
        public void A_zone_confirms_on_two_of_three_and_publishes_on_change_and_keep_alive()
        {
            var bridge = new RecordingBridge();
            ZoneNode node = NodeM1(bridge);
            node.Apply(ConfigOfZone1());
            node.Report(1, Fills(0.6f), true, 12, 0.0, Ts);
            Assert.IsEmpty(bridge.Published, "one tick confirms nothing");
            node.Report(1, Fills(0.6f), true, 12, 3.0, Ts);
            Assert.AreEqual("spl/v1/zone/1/slots", bridge.Published.Single().Topic);
            var first = (ZoneSlots)bridge.Published[0].Payload;
            Assert.AreEqual(10, first.slots.Count);
            Assert.AreEqual("zone-m-1", first.node_id);
            Assert.AreEqual(true, first.sim);
            SlotObservation m101 = first.slots.Single(s => s.slot_id == "M1-01");
            Assert.AreEqual(SlotState.Occupied, m101.state);
            Assert.AreEqual(0.6, m101.fill_ratio.Value, 1e-6);
            Assert.IsTrue(first.slots.Where(s => s.slot_id != "M1-01").All(s => s.state == SlotState.Free));
            node.Report(1, Fills(0.6f), true, 12, 6.0, Ts);
            Assert.AreEqual(1, bridge.Published.Count, "nothing changed");
            node.Report(1, Fills(0.6f), true, 12, 63.0, Ts);
            Assert.AreEqual(10, ((ZoneSlots)bridge.Published[1].Payload).slots.Count, "the keep-alive");
        }

        [Test]
        public void A_frame_that_fails_its_health_check_sends_the_zones_bays_to_unknown()
        {
            var bridge = new RecordingBridge();
            ZoneNode node = NodeM1(bridge);
            node.Apply(ConfigOfZone1());
            node.Report(1, Fills(0.6f), true, 12, 0.0, Ts);
            node.Report(1, Fills(0.6f), true, 12, 3.0, Ts);
            node.Report(1, Fills(0f), false, 12, 6.0, Ts);
            var unknown = (ZoneSlots)bridge.Published.Last().Payload;
            Assert.AreEqual(10, unknown.slots.Count);
            Assert.IsTrue(unknown.slots.All(s => s.state == SlotState.Unknown && s.fill_ratio == null));
        }

        [Test]
        public void Thresholds_and_n_of_m_come_from_the_zones_config()
        {
            var bridge = new RecordingBridge();
            ZoneNode node = NodeM1(bridge);
            node.Apply(ConfigOfZone1(tOccupied: 0.7, nOfM: new List<int> { 1, 1 }));
            node.Report(1, Fills(0.6f), true, 12, 0.0, Ts);
            var first = (ZoneSlots)bridge.Published.Single().Payload;
            Assert.AreEqual(9, first.slots.Count, "1-of-1 confirms at once; 0.6 is in the new dead band");
            Assert.IsFalse(first.slots.Any(s => s.slot_id == "M1-01"));
            node.Report(1, Fills(0.75f), true, 12, 3.0, Ts);
            Assert.AreEqual(SlotState.Occupied, ((ZoneSlots)bridge.Published.Last().Payload).slots.Single().state);
        }

        [Test]
        public void The_snapshot_server_serves_each_zones_latest_frame_and_counts_what_it_served()
        {
            using var server = new SnapshotServer();
            server.Start(0);
            Get(server.Port, "/zone/3.jpg", out int before);
            Assert.AreEqual(503, before, "no frame yet");
            server.SetFrame(3, Encoding.ASCII.GetBytes("frame-3"));
            Assert.AreEqual("frame-3", Get(server.Port, "/zone/3.jpg", out int served));
            Assert.AreEqual(200, served);
            StringAssert.Contains("\"3\":1", Get(server.Port, "/stats", out int stats));
            Assert.AreEqual(200, stats);
            Get(server.Port, "/", out int missing);
            Assert.AreEqual(404, missing);
        }
    }
}
