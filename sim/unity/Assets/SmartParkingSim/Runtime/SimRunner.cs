using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Gates;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using SmartParkingSim.Sensors;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim
{
    /// <summary>
    /// The bootstrap (spec section 6.3). At Play it builds the lot, then guards
    /// (nobody else is live as its nodes), resets (the previous simulator's open
    /// sessions are retired), waits for the seeded lot, connects the 14 nodes,
    /// reports every barrier closed and starts traffic on an empty lot. When Play
    /// stops, every node says it is offline and disconnects.
    /// </summary>
    public sealed class SimRunner : MonoBehaviour
    {
        public enum RunState { Starting, Refused, Running, Stopped, Failed }

        [Tooltip("Used unless SplLocal.json's profile or SPL_PROFILE is \"acceptance\".")]
        public SimConfig config = new SimConfig();

        public RunState State { get; private set; } = RunState.Starting;
        public string RefusalReason { get; private set; } = "";
        /// <summary>The slowest one-second window's frame rate after a 30 s warm-up (spec section 9.2 check 10).</summary>
        public float WorstFps { get; private set; } = float.MaxValue;
        public int PublishedCount => _bridge?.PublishedCount ?? 0;
        public int NodesConnectedEver => _bridge?.NodesConnectedEver ?? 0;

        /// <summary>The 14 simulated nodes: all but the board, which is the real kiosk.</summary>
        public static IReadOnlyList<string> SimulatedNodes =>
            LotData.Nodes.Where(n => n.Kind != "board").Select(n => n.Id).ToList();

        private LocalSettings _local;
        /// <summary>Where SplLocal.json stopped parsing (line and position only, never its content), or null.</summary>
        private string _localSettingsError;
        private CancellationTokenSource _cancel;
        private LotScene _scene;
        private SimBridge _bridge;
        private PlatformApi _api;
        private TrafficDirector _director;
        private Obstacles _obstacles;
        private readonly List<ISonarSource> _sonars = new List<ISonarSource>();
        /// <summary>Null with nodes of ten sensors, which fall silent as a whole (Dropouts).</summary>
        private BoxSilences _boxSilences;
        private readonly Dictionary<string, ZoneNode> _zoneNodes = new Dictionary<string, ZoneNode>();
        private readonly List<VirtualCamera> _cameras = new List<VirtualCamera>();
        private ZoneCameras _zoneCameras;
        private SnapshotServer _snapshots;
        private Heartbeats _heartbeats;
        private Dropouts _dropouts;
        private GroundTruthPublisher _groundTruth;
        private double _startedAt;
        private double _windowStart;
        private int _windowFrames;
        private double _nextFpsLog;

        private void Awake()
        {
            try
            {
                _local = LocalSettings.Load(Path.GetDirectoryName(Application.dataPath));
            }
            catch (JsonException exc)
            {
                // A malformed file must not throw out of Awake: carry on with the
                // environment alone, and refuse at the top of RunAsync.
                _localSettingsError = Describe(exc);
                _local = LocalSettings.Parse("{}", Environment.GetEnvironmentVariable);
            }
            if (_local.Profile == "acceptance") config = SimConfig.Acceptance();
            _local.ApplyTo(config);
            SimServices.Config = config;
            Debug.Log($"[sim] settings: {_local}");
        }

        /// <summary>
        /// Where a parse failed. Newtonsoft's own message can quote a character or a
        /// value from the file, which may be a secret, so it is never used.
        /// </summary>
        private static string Describe(JsonException exc)
        {
            switch (exc)
            {
                case JsonReaderException reader:
                    return $"line {reader.LineNumber}, position {reader.LinePosition}";
                case JsonSerializationException serialization:
                    return $"line {serialization.LineNumber}, position {serialization.LinePosition}";
                default:
                    return exc.GetType().Name;
            }
        }

        private async void Start()
        {
            _cancel = new CancellationTokenSource();
            try
            {
                await RunAsync(_cancel.Token);
            }
            catch (OperationCanceledException) when (_cancel.IsCancellationRequested)
            {
                // Play stopped during start-up. Any other cancellation, such as an
                // HttpClient timeout, falls through to the Failed branch below.
            }
            catch (Exception exc)
            {
                State = RunState.Failed;
                Debug.LogError($"[sim] start-up failed: {exc}");
            }
        }

        private async Task RunAsync(CancellationToken cancel)
        {
            _scene = LotBuilder.Build(transform);
            if (_localSettingsError != null)
            {
                Refuse($"sim/unity/UserSettings/SplLocal.json is not valid JSON ({_localSettingsError}); fix or remove it");
                return;
            }
            if (_local.Problem != null)
            {
                Refuse(_local.Problem);
                return;
            }
            if (string.IsNullOrEmpty(_local.MqttPassword))
            {
                Refuse("no password for the simulator account: set mqtt_password in " +
                       "sim/unity/UserSettings/SplLocal.json, or SPL_MQTT_PASSWORD");
                return;
            }
            string impostor = await Guard.ProbeAsync(config, _local.MqttPassword, new HashSet<string>(SimulatedNodes), cancel);
            if (impostor != null)
            {
                Refuse($"another publisher is live as {impostor}: the mock, or real hardware. Stop the mock " +
                       "(docker compose -f <repo>/platform/docker-compose.yml stop mock); started again, it waits " +
                       "on its own while Unity runs");
                return;
            }
            _api = new PlatformApi(config.apiUrl);
            Debug.Log("[sim] " + await _api.ResetPreviousRunAsync(_local.SimControlToken, config.seedCheckS, cancel));
            await _api.WaitForLotAsync(LotData.Bays.Select(b => b.Code).ToList(), config.seedCheckS, cancel);
            if (!string.IsNullOrEmpty(_local.SimControlToken))
            {
                string token = _local.SimControlToken;
                _groundTruth = new GroundTruthPublisher(LotData.Bays,
                    (code, state, ts) => _api.PostGroundTruthAsync(token, code, state, ts));
            }
            else
            {
                Debug.LogWarning("[sim] no SIM_CONTROL_TOKEN, so no ground truth (set sim_control_token in " +
                                 "SplLocal.json, or SPL_SIM_CONTROL_TOKEN)");
            }
            _bridge = new SimBridge(config, _local.MqttPassword);
            SimServices.Bridge = _bridge;
            BuildWorld();
            _bridge.On(MqttTopics.GateCmd("+"), OnGateCommand);
            _bridge.On(LotData.Topics.ZoneConfig.Replace("{zone_id}", "+"), OnZoneConfig);
            _bridge.On(MqttTopics.NodeCmd("+"), OnNodeCommand);
            _bridge.Connect(SimulatedNodes);
            double deadline = Time.realtimeSinceStartupAsDouble + 30.0;
            while (!_bridge.AllConnected && Time.realtimeSinceStartupAsDouble < deadline) await Task.Delay(250, cancel);
            if (!_bridge.AllConnected) Debug.LogWarning("[sim] not every node connected within 30 s; starting, the rest keep retrying");
            Begin();
        }

        /// <summary>Everything that must exist before the first message arrives: traffic, barriers, zone nodes, cameras.</summary>
        private void BuildWorld()
        {
            int seed = config.randomSeed;
            var traffic = new Traffic(LotData.Bays, LotData.Fleet, config, new SimRandom(seed + 1));
            _director = new TrafficDirector(traffic, new Barriers(_scene.BarrierArms, _bridge), config, new SimRandom(seed + 2), _bridge,
                _api, _local.SimControlToken);
            _obstacles = new Obstacles(traffic.Bays, config, new SimRandom(seed + 3));
            Shader maskShader = Shader.Find("SmartParkingSim/MaskUnlit");
            if (maskShader == null) throw new InvalidOperationException("the SmartParkingSim/MaskUnlit shader is missing");
            var mask = new Material(maskShader) { color = Color.white };
            var pairs = new List<(VirtualCamera camera, ZoneNode node)>();
            foreach (IGrouping<string, CameraRig> rigs in LotData.Cameras.GroupBy(r => r.NodeId))
            {
                var zoneNode = new ZoneNode(rigs.Key, rigs, config, _bridge);
                _zoneNodes[rigs.Key] = zoneNode;
                foreach (CameraRig rig in rigs)
                {
                    string accepts = LotData.Zones.First(z => z.Id == rig.ZoneId).Accepts;
                    var camera = new VirtualCamera(rig, accepts, _scene.Cameras[rig.ZoneId], mask);
                    _cameras.Add(camera);
                    pairs.Add((camera, zoneNode));
                }
            }
            _snapshots = new SnapshotServer();
            try
            {
                _snapshots.Start(config.snapshotPort);
                Debug.Log($"[sim] zone frames on http://localhost:{_snapshots.Port}/zone/{{id}}.jpg");
            }
            catch (Exception exc)
            {
                Debug.LogWarning($"[sim] the snapshot server could not listen on {config.snapshotPort}: {exc.Message}");
                _snapshots = null;
            }
            _zoneCameras = new ZoneCameras(pairs, config, _snapshots);
        }

        /// <summary>Connected: report the barriers closed and start the clocks, on an empty lot.</summary>
        private void Begin()
        {
            double now = Time.timeAsDouble;
            int seed = config.randomSeed + 1000;
            bool boxes = config.sonarModel == SonarModel.Boxes;
            if (boxes) _boxSilences = new BoxSilences(LotData.Bays.Select(b => b.Code), config, new SimRandom(config.randomSeed + 6));
            foreach (IGrouping<string, SonarMount> mounts in LotData.SonarMounts.GroupBy(m => m.NodeId))
            {
                List<VirtualSonar> sonars = mounts.OrderBy(m => m.Index)
                    .Select(m => new VirtualSonar(m, config, new SimRandom(seed++))).ToList();
                Func<int, float?> ping = index => sonars[index].Ping();
                _sonars.Add(boxes
                    ? new CeilingBoxes(mounts.Key, mounts, ping, _boxSilences.IsSilent, config, _bridge, now)
                    : (ISonarSource)new SonarNode(mounts.Key, mounts, ping, config, _bridge, now));
            }
            _heartbeats = new Heartbeats(SimulatedNodes, _bridge, config, new SimRandom(config.randomSeed + 4), now);
            _dropouts = new Dropouts(
                SimulatedNodes.Where(id => LotData.Nodes.First(n => n.Id == id).Kind != "gate"),
                _bridge, _bridge.SetDown, config, new SimRandom(config.randomSeed + 5),
                id => boxes && LotData.Nodes.First(n => n.Id == id).Kind == "sonar");
            _director.Barriers.ReportAllClosed("simulator connected");
            _director.Start(now);
            _obstacles.Start(now);
            _zoneCameras.Start(now);
            _dropouts.Start(now);
            _boxSilences?.Start(now);
            _startedAt = now;
            _windowStart = Time.realtimeSinceStartupAsDouble;
            _nextFpsLog = now + 60.0;
            State = RunState.Running;
            Debug.Log("[sim] running: traffic starts on an empty lot; over the bays: " + (boxes
                ? $"60 boxes, each silent {100f * config.boxSilentShare:0.00} % of the time (assumed)"
                : "6 nodes of ten sensors"));
        }

        private void Update()
        {
            _bridge?.Pump();
            if (State != RunState.Running) return;
            double now = Time.timeAsDouble;
            _director.Update(now, Time.deltaTime);
            _obstacles.Update(now);
            Physics.SyncTransforms();
            _boxSilences?.Update(now);
            foreach (ISonarSource sonar in _sonars) sonar.Tick(now, UtcAt);
            _zoneCameras.Update(now, _director.Vehicles, UtcAt);
            _heartbeats.Update(now, SimServices.Now);
            _dropouts.Update(now);
            _groundTruth?.Update(now, SimServices.Now, _director.Vehicles.Select(v => v.Position));
            MeasureFrameRate(now);
        }

        /// <summary>A simulation time as UTC: the clock the platform stores.</summary>
        private static DateTime UtcAt(double t) => DateTime.UtcNow - TimeSpan.FromSeconds(Time.timeAsDouble - t);

        private void MeasureFrameRate(double now)
        {
            _windowFrames++;
            double real = Time.realtimeSinceStartupAsDouble;
            if (real - _windowStart < 1.0) return;
            float fps = (float)(_windowFrames / (real - _windowStart));
            if (now - _startedAt >= 30.0) WorstFps = Mathf.Min(WorstFps, fps);
            _windowFrames = 0;
            _windowStart = real;
            if (now < _nextFpsLog) return;
            _nextFpsLog = now + 60.0;
            Debug.Log($"[sim] {fps:0} fps, worst one-second window so far {WorstFps:0}; " +
                      $"{_director.Vehicles.Count()} vehicles, {PublishedCount} messages");
        }

        private void OnGateCommand(string topic, string payload)
        {
            if (_director == null) return;
            var command = JsonConvert.DeserializeObject<GateCommand>(payload);
            _director.OnCommand(topic.Split('/')[3], command, Time.timeAsDouble);
        }

        private void OnZoneConfig(string topic, string payload)
        {
            var zoneConfig = JsonConvert.DeserializeObject<ZoneConfig>(payload);
            foreach (ZoneNode node in _zoneNodes.Values)
            {
                if (node.ZoneIds.Contains(zoneConfig.zone_id)) node.Apply(zoneConfig);
            }
        }

        private void OnNodeCommand(string topic, string payload)
        {
            string nodeId = topic.Split('/')[3];
            var command = JsonConvert.DeserializeObject<NodeCommand>(payload);
            Debug.Log($"[sim] {nodeId}: node command {command.action}");
            switch (command.action)
            {
                case "restart":
                    _bridge.Restart(nodeId);
                    break;
                case "reload_config":
                    if (_zoneNodes.TryGetValue(nodeId, out ZoneNode zoneNode)) zoneNode.Reload();
                    break;
                case "identify":
                    Identify(nodeId);
                    break;
            }
        }

        /// <summary>The identify command: a light over the node's equipment for five seconds.</summary>
        private void Identify(string nodeId)
        {
            List<Vector3> parts = LotData.Gates.Where(g => g.NodeId == nodeId).Select(g => LotMath.ToWorld(g.Barrier, 1.5f))
                .Concat(LotData.Cameras.Where(r => r.NodeId == nodeId).Select(r => r.Position))
                .Concat(LotData.SonarMounts.Where(m => m.NodeId == nodeId).Select(m => m.Position))
                .ToList();
            if (parts.Count == 0) return;
            var marker = new GameObject($"Identify {nodeId}");
            marker.transform.position = new Vector3(parts.Average(p => p.x), parts.Max(p => p.y) + 1f, parts.Average(p => p.z));
            var light = marker.AddComponent<Light>();
            light.type = LightType.Point;
            light.color = Color.yellow;
            light.intensity = 8f;
            light.range = 8f;
            Destroy(marker, 5f);
        }

        private void Refuse(string reason)
        {
            State = RunState.Refused;
            RefusalReason = reason;
            Debug.LogWarning($"[sim] refusing to start: {reason}");
        }

        private void OnDisable()
        {
            _cancel?.Cancel();
            _dropouts?.Clear();
            if (_bridge != null)
            {
                _bridge.GoOffline();
                _bridge.Dispose();
                Debug.Log("[sim] every node reported offline and disconnected");
            }
            _snapshots?.Dispose();
            _director?.Clear();
            _obstacles?.Clear();
            foreach (VirtualCamera camera in _cameras) camera.Dispose();
            _api?.Dispose();
            SimServices.Bridge = new RecordingBridge();
            if (State == RunState.Running) State = RunState.Stopped;
        }
    }
}
