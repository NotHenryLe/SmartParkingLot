using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Gates;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// The glue between Traffic and the scene (spec sections 4.3, 4.4, 6.1): it
    /// draws Poisson arrivals per class, spawns and moves the vehicles, turns their
    /// physical milestones into Traffic's events, and publishes what Traffic
    /// decides as the gate nodes would.
    /// </summary>
    public sealed class TrafficDirector
    {
        public readonly Traffic Traffic;
        public readonly Barriers Barriers;
        public bool ArrivalsOn = true;

        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private readonly ISimBridge _bridge;
        private readonly PlatformApi _api;
        private readonly string _simControlToken;
        private readonly Dictionary<Journey, Vehicle> _vehicles = new Dictionary<Journey, Vehicle>();
        private readonly Dictionary<string, FollowLane> _lanes = new Dictionary<string, FollowLane>();
        private readonly Dictionary<string, Queue<(Journey journey, VehicleSpec spec)>> _waiting =
            new Dictionary<string, Queue<(Journey, VehicleSpec)>>();
        private double _nextMotorbike = double.MaxValue;
        private double _nextCar = double.MaxValue;
        private int _spawned;

        public TrafficDirector(Traffic traffic, Barriers barriers, SimConfig config, SimRandom rng, ISimBridge bridge,
                               PlatformApi api = null, string simControlToken = null)
        {
            Traffic = traffic;
            Barriers = barriers;
            _config = config;
            _rng = rng;
            _bridge = bridge;
            _api = api;
            _simControlToken = simControlToken;
            foreach (GateData gate in LotData.Gates)
            {
                _lanes[gate.NodeId] = new FollowLane();
                _waiting[gate.NodeId] = new Queue<(Journey, VehicleSpec)>();
            }
        }

        public IEnumerable<Vehicle> Vehicles => _vehicles.Values;

        /// <summary>Schedule the first arrival of each class.</summary>
        public void Start(double now)
        {
            _nextMotorbike = now + _rng.Exponential(_config.motorbikeArrivalMeanS);
            _nextCar = now + _rng.Exponential(_config.carArrivalMeanS);
        }

        public Journey ArriveNow(string vehicleClass, double now)
        {
            Journey journey = Traffic.Arrive(vehicleClass, now);
            if (journey != null)
            {
                VehicleSpec spec = VehicleCatalog.For(journey.VehicleClass, journey.VehicleType, _rng);
                _waiting[journey.EntryGate].Enqueue((journey, spec));
            }
            return journey;
        }

        public void Update(double now, float dt)
        {
            if (ArrivalsOn)
            {
                if (now >= _nextMotorbike)
                {
                    ArriveNow("motorbike", now);
                    _nextMotorbike = now + _rng.Exponential(_config.motorbikeArrivalMeanS);
                }
                if (now >= _nextCar)
                {
                    ArriveNow("car", now);
                    _nextCar = now + _rng.Exponential(_config.carArrivalMeanS);
                }
            }
            SpawnWaiting();
            Perform(Traffic.Tick(now));
            foreach (FollowLane lane in _lanes.Values) lane.Constrain(_config.carGap, _config.motorbikeGap);
            foreach (Vehicle vehicle in _vehicles.Values.ToList())
            {
                vehicle.Step(dt, now);
                React(vehicle, now);
            }
            Barriers.Step(dt);
        }

        public void OnCommand(string gateId, GateCommand command, double now) =>
            Perform(Traffic.OnCommand(gateId, command.action, command.session_id, command.auto_close_s,
                command.reason, now));

        /// <summary>Remove every vehicle from the scene.</summary>
        public void Clear()
        {
            foreach (Vehicle vehicle in _vehicles.Values) vehicle.Despawn();
            _vehicles.Clear();
            foreach (FollowLane lane in _lanes.Values) lane.Vehicles.Clear();
        }

        private void SpawnWaiting()
        {
            foreach (KeyValuePair<string, Queue<(Journey journey, VehicleSpec spec)>> gate in _waiting)
            {
                FollowLane lane = _lanes[gate.Key];
                while (gate.Value.Count > 0)
                {
                    (Journey journey, VehicleSpec spec) = gate.Value.Peek();
                    if (!lane.HasRoom(spec.HalfLength, Gap(spec))) break;
                    gate.Value.Dequeue();
                    Color colour = VehicleFactory.ParseHex(Draws.Hex(journey.ColorName));
                    var vehicle = new Vehicle(spec, journey, colour, $"{journey.VehicleType} {journey.CardUid} #{++_spawned}");
                    vehicle.Place(Paths.SpawnPoint(journey.EntryGate), Vector2.down);
                    vehicle.Follow("approach", Paths.EntryApproach(journey.EntryGate, SpeedsFor(spec)));
                    lane.Vehicles.Add(vehicle);
                    _vehicles[journey] = vehicle;
                }
            }
        }

        private void React(Vehicle vehicle, double now)
        {
            Journey journey = vehicle.Journey;
            Speeds speeds = SpeedsFor(vehicle.Spec);
            switch (vehicle.Leg)
            {
                case "approach":
                {
                    FollowLane lane = _lanes[journey.EntryGate];
                    if (journey.Phase == Phase.Done)
                    {
                        lane.Vehicles.Remove(vehicle);
                        vehicle.Follow("away", Paths.TurnAway(journey.EntryGate, speeds));
                    }
                    else if (journey.Phase == Phase.EntryQueue && StoodAtLine(lane, vehicle, now))
                    {
                        Perform(Traffic.AtBarrier(journey, now));
                    }
                    else if (journey.Phase == Phase.EntryPassing && Barriers.IsUp(journey.EntryGate))
                    {
                        lane.Vehicles.Remove(vehicle);
                        vehicle.Follow("in", journey.Bay != null
                            ? Paths.EntryToBay(journey.EntryGate, journey.Bay.Data, vehicle.Spec, speeds)
                            : Paths.EntryToExit(journey.EntryGate, speeds));
                    }
                    break;
                }
                case "in":
                    if (journey.Phase == Phase.EntryPassing
                        && (Cleared(vehicle, journey.EntryGate, south: true) || vehicle.Arrived))
                    {
                        Perform(Traffic.ClearedBarrier(journey, now));
                    }
                    if (!vehicle.Arrived) break;
                    if (journey.Bay == null) JoinExit(vehicle, now);
                    else if (journey.Phase == Phase.DrivingIn) Traffic.Parked(journey, now);
                    else if (journey.Phase == Phase.DrivingOut) vehicle.Follow("out", Paths.BayToExit(journey.Bay.Data, speeds));
                    break;
                case "out":
                    if (vehicle.Arrived) JoinExit(vehicle, now);
                    break;
                case "exit":
                {
                    FollowLane lane = _lanes[journey.ExitGate];
                    if (journey.Phase == Phase.Done)
                    {
                        // The hold ran out with no release: the vehicle is removed.
                        lane.Vehicles.Remove(vehicle);
                        Remove(vehicle);
                    }
                    else if (journey.Phase == Phase.ExitQueue && StoodAtLine(lane, vehicle, now))
                    {
                        Perform(Traffic.AtBarrier(journey, now));
                    }
                    else if (journey.Phase == Phase.ExitPassing && Barriers.IsUp(journey.ExitGate))
                    {
                        lane.Vehicles.Remove(vehicle);
                        vehicle.Follow("depart", Paths.Depart(journey.ExitGate, speeds));
                    }
                    break;
                }
                case "depart":
                    if (journey.Phase == Phase.ExitPassing
                        && (Cleared(vehicle, journey.ExitGate, south: false) || vehicle.Arrived))
                    {
                        Perform(Traffic.ClearedBarrier(journey, now));
                    }
                    if (vehicle.Arrived) Remove(vehicle);
                    break;
                case "away":
                    if (vehicle.Arrived) Remove(vehicle);
                    break;
            }
        }

        private void JoinExit(Vehicle vehicle, double now)
        {
            Journey journey = vehicle.Journey;
            Traffic.ReachedExit(journey, now);
            _lanes[journey.ExitGate].Vehicles.Add(vehicle);
            vehicle.Follow("exit", Paths.ExitApproach(journey.ExitGate, SpeedsFor(vehicle.Spec)));
        }

        private bool StoodAtLine(FollowLane lane, Vehicle vehicle, double now) =>
            lane.Head == vehicle && lane.AtLine(vehicle) && !double.IsNaN(vehicle.StoppedSince)
            && now - vehicle.StoppedSince >= _config.presenceStableS;

        /// <summary>The rear is half a metre past the barrier line, in the direction of travel.</summary>
        private static bool Cleared(Vehicle vehicle, string gateId, bool south)
        {
            float line = Paths.Gate(gateId).Barrier.y;
            return south ? vehicle.Rear.y < line - 0.5f : vehicle.Rear.y > line + 0.5f;
        }

        private void Remove(Vehicle vehicle)
        {
            vehicle.Despawn();
            _vehicles.Remove(vehicle.Journey);
        }

        private void Perform(List<SimAction> actions)
        {
            foreach (SimAction action in actions)
            {
                switch (action)
                {
                    case CaptureAction capture:
                        PublishCapture(capture);
                        break;
                    case CardTapAction tap:
                        PublishTap(tap);
                        break;
                    case BarrierAction barrier:
                        Barriers.Apply(barrier);
                        break;
                    case ReleaseRequestAction release:
                        RequestRelease(release);
                        break;
                }
            }
        }

        /// <summary>
        /// The guard's request goes out without blocking the frame; the API call logs the outcome and the
        /// OPEN it causes arrives as an ordinary command. Without an API there is no guard.
        /// </summary>
        private void RequestRelease(ReleaseRequestAction release)
        {
            if (_api == null) return;
            _ = _api.RequestReleaseAsync(_simControlToken, release.GateId, release.CardUid, CancellationToken.None);
        }

        /// <summary>The lane camera's capture: plate, type and colour from the vehicle's record (doc 05 section 7).</summary>
        private void PublishCapture(CaptureAction capture)
        {
            var message = new GateEvent
            {
                event_id = Uuid7.NewString(),
                node_id = capture.GateId,
                ts = SimServices.Now,
                sim = true,
                direction = capture.Direction,
                plate_norm = capture.Plate,
                plate_text = Plates.Format(capture.Plate),
                plate_conf = capture.Plate != null ? Math.Round((double)_rng.Range(0.86f, 0.99f), 3) : (double?)null,
                vehicle_class = capture.VehicleClass,
                vehicle_type = capture.VehicleType,
                color_name = capture.ColorName,
                color_hex = Draws.Hex(capture.ColorName),
                needs_review = capture.Plate == null,
            };
            _bridge.Publish(capture.GateId, MqttTopics.GateEvent(capture.GateId), message);
        }

        private void PublishTap(CardTapAction tap)
        {
            var message = new CardEvent
            {
                event_id = Uuid7.NewString(),
                node_id = tap.GateId,
                ts = SimServices.Now,
                sim = true,
                card_uid = tap.CardUid,
                direction = tap.Direction,
                session_id = tap.SessionId,
            };
            _bridge.Publish(tap.GateId, MqttTopics.GateCard(tap.GateId), message);
        }

        private float Gap(VehicleSpec spec) => spec.IsMotorbike ? _config.motorbikeGap : _config.carGap;

        private Speeds SpeedsFor(VehicleSpec spec) => Speeds.For(spec, _config);
    }
}
