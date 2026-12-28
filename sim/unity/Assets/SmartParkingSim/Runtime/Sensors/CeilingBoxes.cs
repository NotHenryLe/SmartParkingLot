using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// The ten boxes that speak as one sonar login, and the bridge's judgement of them
    /// (edge/ceiling_box/bridge/box_bridge: turns.py, sonar.py, voting.py, pipeline.py).
    /// Each box measures in its own turn and the median of its echoes is one vote. A bay
    /// goes out when its state changes and again after the keep-alive, one message for
    /// each bay. A box that is not heard for ten seconds makes its own bay unknown and no
    /// other. When it speaks again it needs two votes, as at the start.
    /// Left out: the way over the Wi-Fi, a neighbour's ping heard as an echo, and the
    /// bridge itself failing, which would take all sixty bays.
    /// </summary>
    public sealed class CeilingBoxes : ISonarSource
    {
        private sealed class Box
        {
            public SonarMount Mount;
            public BoxVoter Voter;
            public readonly List<int> Echoes = new List<int>();
            /// <summary>It has been there since the first pulse of this turn: half a measurement is none.</summary>
            public bool Measuring;
            public double HeardAt;
            public double SentAt;
            /// <summary>The median of the last vote for the confirmed state; 0 while it is unknown.</summary>
            public int DistanceMm;
        }

        public readonly string NodeId;

        private readonly List<Box> _boxes;
        private readonly Func<int, float?> _ping;
        private readonly Func<string, bool> _isSilent;
        private readonly SimConfig _config;
        private readonly ISimBridge _bridge;
        private readonly BoxTurns _turns;

        public CeilingBoxes(string nodeId, IEnumerable<SonarMount> mounts, Func<int, float?> ping,
                            Func<string, bool> isSilent, SimConfig config, ISimBridge bridge, double start)
        {
            NodeId = nodeId;
            _boxes = mounts.OrderBy(m => m.Index)
                .Select(m => new Box { Mount = m, Voter = new BoxVoter(config.confirmN, config.confirmM), HeardAt = start }).ToList();
            _ping = ping;
            _isSilent = isSilent;
            _config = config;
            _bridge = bridge;
            _turns = new BoxTurns(_boxes.Count, config, start);
        }

        /// <summary>The bay's confirmed state, or null before the first two votes agree.</summary>
        public string StateOf(int index) => _boxes[index].Voter.State;

        public void Tick(double now, Func<double, DateTime> utcAt)
        {
            foreach (SonarPing ping in _turns.Due(now))
            {
                Box box = _boxes[ping.Sensor];
                if (ping.Number == 0)
                {
                    box.Echoes.Clear();
                    box.Measuring = true;
                }
                if (_isSilent(box.Mount.BayCode)) box.Measuring = false;
                if (!box.Measuring) continue;
                int? echo = Echo(_ping(ping.Sensor));
                if (echo.HasValue) box.Echoes.Add(echo.Value);
                if (ping.Number == _config.boxPings - 1) Judge(box, ping.At, utcAt);
            }
            foreach (Box box in _boxes) GiveUpIfSilent(box, now, utcAt);
        }

        private int? Echo(float? metres)
        {
            if (!metres.HasValue || metres.Value < _config.sonarMinRange || metres.Value > _config.sonarMaxRange) return null;
            return Millimetres(metres.Value);
        }

        /// <summary>One report: its vote, and a message if the state changed or is due again.</summary>
        private void Judge(Box box, double at, Func<double, DateTime> utcAt)
        {
            box.HeardAt = at;
            string vote = SlotState.Unknown;
            int distance = 0;
            if (box.Echoes.Count >= _config.boxMinEchoes)
            {
                box.Echoes.Sort();
                // The low median, a measured value.
                distance = box.Echoes[(box.Echoes.Count - 1) / 2];
                int threshold = Millimetres(_config.sonarMountHeight) - Millimetres(_config.sonarOccupiedMargin);
                vote = distance < threshold ? SlotState.Occupied : SlotState.Free;
            }
            bool changed = box.Voter.Vote(vote);
            if (box.Voter.State == null) return;
            if (vote == box.Voter.State) box.DistanceMm = distance;
            if (changed || _config.sonarPublishEverySweep || at - box.SentAt >= _config.keepAliveS) Send(box, at, utcAt);
        }

        private void GiveUpIfSilent(Box box, double now, Func<double, DateTime> utcAt)
        {
            if (now - box.HeardAt <= _config.boxSilenceLimitS) return;
            if (box.Voter.State != SlotState.Unknown)
            {
                box.Voter.Expire();
                box.DistanceMm = 0;
            }
            else if (now - box.SentAt < _config.keepAliveS)
            {
                return;
            }
            Send(box, now, utcAt);
        }

        private void Send(Box box, double at, Func<double, DateTime> utcAt)
        {
            box.SentAt = at;
            _bridge.Publish(NodeId, MqttTopics.SensorReadings(NodeId), new SensorReadings
            {
                event_id = Uuid7.NewString(),
                node_id = NodeId,
                ts = utcAt(at),
                sim = true,
                readings = new List<SensorReading>
                {
                    new SensorReading
                    {
                        slot_id = box.Mount.BayCode,
                        sensor_index = box.Mount.Index,
                        distance_mm = box.DistanceMm,
                        raw_state = box.Voter.State,
                    },
                },
            });
        }

        private static int Millimetres(float metres) => (int)Math.Round(metres * 1000f);
    }
}
