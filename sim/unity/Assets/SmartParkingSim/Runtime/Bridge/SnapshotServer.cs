using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using Newtonsoft.Json;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>
    /// Serves each zone's latest colour frame as a JPEG on /zone/{id}.jpg (spec
    /// section 5.3). Set zones.camera_url to it and the backend proxies the frame,
    /// so /admin/zones draws the real polygons over the simulated view. Frames are
    /// encoded on the main thread at the tick; this thread only hands out the
    /// cached bytes. /stats counts what it served, per zone, for the acceptance
    /// run's check that the backend's frame really came from here.
    ///
    /// A raw TcpListener, not HttpListener: on Windows HttpListener needs an
    /// admin-registered URL ACL for any prefix but localhost, and the backend
    /// reaches the host as host.docker.internal.
    /// </summary>
    public sealed class SnapshotServer : IDisposable
    {
        private readonly Dictionary<int, byte[]> _frames = new Dictionary<int, byte[]>();
        private readonly Dictionary<int, int> _served = new Dictionary<int, int>();
        private readonly object _lock = new object();
        private TcpListener _listener;
        private Thread _thread;
        private volatile bool _running;

        public int Port { get; private set; }

        /// <summary>Listen on every interface; port 0 picks a free one.</summary>
        public void Start(int port)
        {
            _listener = new TcpListener(IPAddress.Any, port);
            _listener.Start();
            Port = ((IPEndPoint)_listener.LocalEndpoint).Port;
            _running = true;
            _thread = new Thread(Serve) { IsBackground = true, Name = "spl-snapshot" };
            _thread.Start();
        }

        public void SetFrame(int zoneId, byte[] jpeg)
        {
            lock (_lock) _frames[zoneId] = jpeg;
        }

        public void Dispose()
        {
            _running = false;
            try
            {
                _listener?.Stop();
            }
            catch (SocketException)
            {
                // already closed
            }
            _thread?.Join(500);
        }

        private void Serve()
        {
            while (_running)
            {
                try
                {
                    using TcpClient client = _listener.AcceptTcpClient();
                    client.ReceiveTimeout = 2000;
                    using NetworkStream stream = client.GetStream();
                    Handle(stream);
                }
                catch (SocketException)
                {
                    // the listener stopped
                }
                catch (ObjectDisposedException)
                {
                    // the listener stopped
                }
                catch (Exception exc)
                {
                    if (_running) Debug.LogWarning($"[sim] snapshot request failed: {exc.Message}");
                }
            }
        }

        private void Handle(NetworkStream stream)
        {
            var buffer = new byte[2048];
            int read = stream.Read(buffer, 0, buffer.Length);
            if (read <= 0) return;
            string[] requestLine = Encoding.ASCII.GetString(buffer, 0, read).Split('\n')[0].Split(' ');
            string path = requestLine.Length > 1 ? requestLine[1] : "";
            if (path == "/stats")
            {
                string json;
                lock (_lock) json = JsonConvert.SerializeObject(new { served = _served });
                Respond(stream, 200, "application/json", Encoding.UTF8.GetBytes(json));
                return;
            }
            int zoneId = ZoneOf(path);
            if (zoneId < 0)
            {
                Respond(stream, 404, "text/plain", Encoding.UTF8.GetBytes("GET /zone/{id}.jpg or /stats\n"));
                return;
            }
            byte[] jpeg;
            lock (_lock)
            {
                _frames.TryGetValue(zoneId, out jpeg);
                if (jpeg != null) _served[zoneId] = (_served.TryGetValue(zoneId, out int count) ? count : 0) + 1;
            }
            if (jpeg == null)
            {
                Respond(stream, 503, "text/plain", Encoding.UTF8.GetBytes($"no frame yet for zone {zoneId}\n"));
                return;
            }
            Respond(stream, 200, "image/jpeg", jpeg);
        }

        private static int ZoneOf(string path)
        {
            const string prefix = "/zone/";
            if (!path.StartsWith(prefix, StringComparison.Ordinal)) return -1;
            string rest = path.Substring(prefix.Length);
            int dot = rest.IndexOf('.');
            if (dot > 0) rest = rest.Substring(0, dot);
            return int.TryParse(rest, out int zoneId) ? zoneId : -1;
        }

        private static void Respond(NetworkStream stream, int status, string contentType, byte[] body)
        {
            string reason = status == 200 ? "OK" : status == 404 ? "Not Found" : "Service Unavailable";
            string header =
                $"HTTP/1.1 {status} {reason}\r\n" +
                $"Content-Type: {contentType}\r\n" +
                $"Content-Length: {body.Length}\r\n" +
                "Cache-Control: no-store\r\n" +
                "Connection: close\r\n\r\n";
            byte[] head = Encoding.ASCII.GetBytes(header);
            stream.Write(head, 0, head.Length);
            stream.Write(body, 0, body.Length);
            stream.Flush();
        }
    }
}
