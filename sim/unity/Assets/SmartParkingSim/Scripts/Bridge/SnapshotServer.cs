using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using SmartParkingSim.Core;
using SmartParkingSim.Sensors;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>
    /// Serves each zone camera's latest frame as JPEG.
    ///
    /// This is what lets /admin/zones draw polygons over the *actual* simulated
    /// view: set zones.camera_url to this server and the platform proxies it,
    /// which api/v1/zones.py already does for any http camera_url. The
    /// calibration editor then works against the simulation with no backend
    /// change at all.
    ///
    /// A raw TcpListener rather than HttpListener, because HttpListener on
    /// Windows needs an admin-registered URL ACL for any prefix that is not
    /// localhost — and the platform runs in Docker, so it reaches the host as
    /// host.docker.internal and would be refused. Speaking HTTP/1.1 directly for
    /// one GET route avoids making the user run netsh.
    /// </summary>
    public class SnapshotServer : MonoBehaviour
    {
        public SimConfig config;
        public List<VirtualCamera> cameras = new();

        private TcpListener _listener;
        private Thread _thread;
        private volatile bool _running;

        /// <summary>Latest JPEG per zone. Written on the main thread, read on the socket thread.</summary>
        private readonly Dictionary<int, byte[]> _frames = new();
        private readonly object _framesLock = new();

        private void Start()
        {
            config = SimConfig.Resolve(config);
            if (!config.serveSnapshots) { enabled = false; return; }

            try
            {
                _listener = new TcpListener(IPAddress.Any, config.snapshotPort);
                _listener.Start();
                _running = true;
                _thread = new Thread(Serve) { IsBackground = true, Name = "spl-snapshot" };
                _thread.Start();
                Debug.Log($"[Snapshot] serving on :{config.snapshotPort} — point zones.camera_url at " +
                          $"http://host.docker.internal:{config.snapshotPort}/zone/1.jpg");
            }
            catch (Exception exc)
            {
                Debug.LogWarning($"[Snapshot] could not listen on {config.snapshotPort}: {exc.Message}");
                enabled = false;
            }
        }

        private void LateUpdate()
        {
            // The cameras render at their own tick; copying the reference here is
            // cheap and keeps all Unity API use on the main thread.
            lock (_framesLock)
            {
                foreach (var camera in cameras)
                    if (camera != null && camera.LatestJpeg != null)
                        _frames[camera.zoneId] = camera.LatestJpeg;
            }
        }

        private void Serve()
        {
            while (_running)
            {
                try
                {
                    using TcpClient client = _listener.AcceptTcpClient();
                    using NetworkStream stream = client.GetStream();
                    HandleRequest(stream);
                }
                catch (SocketException) { /* listener stopped */ }
                catch (Exception exc)
                {
                    if (_running) Debug.LogWarning($"[Snapshot] request failed: {exc.Message}");
                }
            }
        }

        private void HandleRequest(NetworkStream stream)
        {
            var buffer = new byte[2048];
            int read = stream.Read(buffer, 0, buffer.Length);
            if (read <= 0) return;

            string request = Encoding.ASCII.GetString(buffer, 0, read);
            string firstLine = request.Split('\n')[0];
            string[] parts = firstLine.Split(' ');
            if (parts.Length < 2) { Respond(stream, 400, "text/plain", Encoding.UTF8.GetBytes("bad request")); return; }

            string path = parts[1];
            int zoneId = ParseZoneId(path);
            if (zoneId < 0)
            {
                byte[] help = Encoding.UTF8.GetBytes(
                    "Smart Parking simulation snapshot server\n" +
                    "GET /zone/{id}.jpg  — latest frame from that zone's camera\n");
                Respond(stream, 404, "text/plain", help);
                return;
            }

            byte[] jpeg;
            lock (_framesLock) _frames.TryGetValue(zoneId, out jpeg);

            if (jpeg == null)
            {
                // Honest 503 rather than a blank image: the calibration editor
                // falls back to its own placeholder, which says what is wrong.
                Respond(stream, 503, "text/plain",
                    Encoding.UTF8.GetBytes($"no frame yet for zone {zoneId}"));
                return;
            }

            Respond(stream, 200, "image/jpeg", jpeg);
        }

        private static int ParseZoneId(string path)
        {
            // /zone/1.jpg
            const string prefix = "/zone/";
            if (!path.StartsWith(prefix, StringComparison.Ordinal)) return -1;
            string rest = path.Substring(prefix.Length);
            int dot = rest.IndexOf('.');
            if (dot > 0) rest = rest.Substring(0, dot);
            return int.TryParse(rest, out int zoneId) ? zoneId : -1;
        }

        private static void Respond(NetworkStream stream, int status, string contentType, byte[] body)
        {
            string reason = status switch
            {
                200 => "OK",
                400 => "Bad Request",
                404 => "Not Found",
                503 => "Service Unavailable",
                _ => "OK",
            };

            var header = new StringBuilder()
                .Append($"HTTP/1.1 {status} {reason}\r\n")
                .Append($"Content-Type: {contentType}\r\n")
                .Append($"Content-Length: {body.Length}\r\n")
                // The frame changes every tick; a cached one would show the
                // operator a lot that emptied ten minutes ago.
                .Append("Cache-Control: no-store\r\n")
                .Append("Access-Control-Allow-Origin: *\r\n")
                .Append("Connection: close\r\n\r\n")
                .ToString();

            byte[] headerBytes = Encoding.ASCII.GetBytes(header);
            stream.Write(headerBytes, 0, headerBytes.Length);
            stream.Write(body, 0, body.Length);
            stream.Flush();
        }

        private void OnDisable()
        {
            _running = false;
            try { _listener?.Stop(); } catch { /* already closed */ }
            _thread?.Join(500);
        }
    }
}
