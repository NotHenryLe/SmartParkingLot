using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// The journey state machine: a port of platform/sim/journeys.py (spec
    /// 2026-10-05 section 4.4). It has no clock and no scene of its own: the
    /// director calls Tick for the timed steps and the physical milestones (at the
    /// line, cleared the barrier, parked, reached the exit) when a vehicle reaches
    /// them, and publishes the actions every call returns. The mix comes from
    /// SimConfig, whose defaults are journeys.py's.
    /// </summary>
    public sealed class Traffic
    {
        public readonly List<Bay> Bays;
        public readonly GuestCards GuestCards;
        public readonly List<Journey> Journeys = new List<Journey>();

        private readonly List<FleetVehicle> _fleet;
        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private readonly Dictionary<string, string> _entryGates = new Dictionary<string, string>();
        private readonly Dictionary<string, string> _exitGates = new Dictionary<string, string>();
        private readonly Dictionary<string, List<Journey>> _queues = new Dictionary<string, List<Journey>>();
        private readonly HashSet<string> _fleetInJourney = new HashSet<string>();
        private readonly Dictionary<string, double> _tagRestingUntil = new Dictionary<string, double>();
        private readonly Dictionary<string, double> _barrierClosesAt = new Dictionary<string, double>();

        public Traffic(IEnumerable<BayData> bays, IEnumerable<FleetVehicle> fleet, SimConfig config, SimRandom rng)
        {
            Bays = bays.Select(b => new Bay(b)).ToList();
            _fleet = fleet.ToList();
            _config = config;
            _rng = rng;
            GuestCards = new GuestCards(LotData.Mix.GuestCardCount, LotData.Mix.CardRestS);
            foreach (GateData gate in LotData.Gates)
            {
                (gate.Direction == Direction.Entry ? _entryGates : _exitGates)[gate.Accepts] = gate.NodeId;
                _queues[gate.NodeId] = new List<Journey>();
            }
        }

        public IReadOnlyList<Journey> QueueAt(string gateId) => _queues[gateId];

        // --- arrivals -----------------------------------------------------------

        /// <summary>
        /// A vehicle of this class reaches its entry lane. Its bay is promised now,
        /// so two vehicles never head for one bay. Unlike the mock, a full class
        /// still sends its vehicle to the gate, with no bay, so the platform's
        /// LOT_FULL refusal is exercised. Null only when no guest card is free.
        ///
        /// A trip shows at most one scenario of spec 5 section 5.7, as in
        /// journeys.arrive. A copied plate is drawn first, only when there is a free
        /// bay: a guest with its own look on a parked vehicle's plate, read at both
        /// gates; with nothing to copy or no free card the arrival is ordinary. Any
        /// other trip may get a differing exit plate. It may be swapped only when the
        /// exit plate is the one read at entry, so neither with a differing plate nor
        /// after a failed entry read. A vehicle of type `other` is never swapped.
        /// </summary>
        public Journey Arrive(string vehicleClass, double now)
        {
            List<Bay> free = Bays.Where(b => b.Accepts == vehicleClass && b.IsFree).ToList();
            Journey source = free.Count > 0 && Chance(_config.copiedPlate) ? CopySource(vehicleClass, now) : null;
            string copyCard = source != null ? GuestCards.Take(now) : null;
            FleetVehicle member = copyCard == null && _rng.Chance(_config.fleetShare)
                ? FleetMember(vehicleClass, now)
                : null;
            string card, plate, type, colour;
            if (copyCard != null)
            {
                card = copyCard;
                (_, type, colour) = NewVehicle(vehicleClass);
                plate = source.EntryPlate;
            }
            else if (member != null)
            {
                card = member.TagUid;
                if (_rng.Chance(_config.tagOnOtherVehicle))
                {
                    // Somebody else's vehicle on this member's tag: flagged at
                    // entry, and it leaves on the plate it came in with (B4).
                    (plate, type, colour) = NewVehicle(vehicleClass);
                }
                else
                {
                    (plate, type, colour) = (member.PlateNorm, member.VehicleType, member.ColorName);
                }
                _fleetInJourney.Add(card);
            }
            else
            {
                card = GuestCards.Take(now);
                if (card == null) return null;
                (plate, type, colour) = NewVehicle(vehicleClass);
            }
            Bay bay = free.Count > 0 ? _rng.Pick(free) : null;
            if (bay != null) bay.Reserved = true;
            string entryPlate = plate, exitPlate = plate, exitType = type, exitColour = colour;
            if (copyCard == null)
            {
                if (_rng.Chance(_config.entryReadFailure)) entryPlate = null;
                if (_rng.Chance(_config.exitPlateMismatch)) exitPlate = NewVehicle(vehicleClass).plate;
                if (exitPlate == entryPlate && type != VehicleType.Other && Chance(_config.swappedVehicle))
                    (exitType, exitColour) = Draws.OtherLook(vehicleClass, type, colour, _rng);
            }
            bool motorbike = vehicleClass == "motorbike";
            var journey = new Journey
            {
                VehicleClass = vehicleClass,
                EntryPlate = entryPlate,
                ExitPlate = exitPlate,
                VehicleType = type,
                ColorName = colour,
                ExitType = exitType,
                ExitColour = exitColour,
                CopiedPlate = copyCard != null,
                CardUid = card,
                FleetTag = member != null,
                Bay = bay,
                DwellS = motorbike
                    ? _rng.Range(LotData.Mix.MotorbikeDwellMinS, LotData.Mix.MotorbikeDwellMaxS)
                    : _rng.Range(LotData.Mix.CarDwellMinS, LotData.Mix.CarDwellMaxS),
                EntryGate = _entryGates[vehicleClass],
                ExitGate = _exitGates[vehicleClass],
                Due = now,
            };
            Journeys.Add(journey);
            _queues[journey.EntryGate].Add(journey);
            return journey;
        }

        /// <summary>True with probability p. A share of 0 draws nothing, so it leaves a
        /// seeded run's sequence as it was.</summary>
        private bool Chance(float p) => p > 0f && _rng.Chance(p);

        /// <summary>One of the parked vehicles whose plate can be copied, at random: its
        /// entry plate was read, it stays CopySourceStaysS or more, no vehicle in the lot
        /// copies that plate already, and its own trip has no scenario: it leaves on that
        /// plate, looking as it came in.</summary>
        private Journey CopySource(string vehicleClass, double now)
        {
            var copied = new HashSet<string>(Journeys.Where(j => j.CopiedPlate).Select(j => j.EntryPlate));
            List<Journey> candidates = Journeys
                .Where(j => j.VehicleClass == vehicleClass
                    && j.Phase == Phase.Parked
                    && j.Due - now >= LotData.Mix.CopySourceStaysS
                    && j.EntryPlate != null
                    && !copied.Contains(j.EntryPlate)
                    && j.ExitPlate == j.EntryPlate
                    && j.ExitType == j.VehicleType
                    && j.ExitColour == j.ColorName)
                .ToList();
            return candidates.Count > 0 ? _rng.Pick(candidates) : null;
        }

        private (string plate, string type, string colour) NewVehicle(string vehicleClass) =>
            (Plates.Random(vehicleClass, _rng), Draws.VehicleType(vehicleClass, _rng), Draws.Colour(_rng));

        private FleetVehicle FleetMember(string vehicleClass, double now)
        {
            List<FleetVehicle> candidates = _fleet
                .Where(m => m.VehicleClass == vehicleClass
                    && !_fleetInJourney.Contains(m.TagUid)
                    && !(_tagRestingUntil.TryGetValue(m.TagUid, out double until) && until > now))
                .ToList();
            return candidates.Count > 0 ? _rng.Pick(candidates) : null;
        }

        // --- time ---------------------------------------------------------------

        /// <summary>The timed steps: card taps, refusals, dwell ends, expired holds, auto-close.</summary>
        public List<SimAction> Tick(double now)
        {
            var actions = new List<SimAction>();
            foreach (Journey journey in Journeys.ToList()) Advance(journey, now, actions);
            foreach (KeyValuePair<string, double> closing in _barrierClosesAt.ToList())
            {
                if (now < closing.Value) continue;
                _barrierClosesAt.Remove(closing.Key);
                actions.Add(new BarrierAction(closing.Key, false, GateAction.Close, "auto_close"));
            }
            Journeys.RemoveAll(j => j.Phase == Phase.Done);
            return actions;
        }

        private void Advance(Journey journey, double now, List<SimAction> actions)
        {
            switch (journey.Phase)
            {
                case Phase.EntryTapDue when now >= journey.Due:
                    actions.Add(new CardTapAction(journey.EntryGate, Direction.Entry, journey.CardUid, null));
                    journey.Phase = Phase.EntryWait;
                    journey.WaitingSince = now;
                    break;
                case Phase.EntryWait when now - journey.WaitingSince >= LotData.Mix.EntryOpenTimeoutS:
                    // A refusal sends no command, so silence is how one looks from here.
                    Debug.Log($"[sim] turned away at {journey.EntryGate}: no open for card {journey.CardUid}");
                    _queues[journey.EntryGate].Remove(journey);
                    if (journey.Bay != null) journey.Bay.Reserved = false;
                    RestCard(journey, now);
                    Finish(journey, Outcome.TurnedAway);
                    break;
                case Phase.Parked when now >= journey.Due:
                    journey.Bay.Occupied = false;
                    journey.Phase = Phase.DrivingOut;
                    break;
                case Phase.ExitTapDue when now >= journey.Due:
                    actions.Add(new CardTapAction(journey.ExitGate, Direction.Exit, journey.CardUid, journey.SessionId));
                    journey.Phase = Phase.ExitWait;
                    journey.WaitingSince = now;
                    journey.ReleaseDue = now + _rng.Range(LotData.Mix.GuardReleaseMinS, LotData.Mix.GuardReleaseMaxS);
                    break;
                case Phase.ExitWait when now - journey.WaitingSince >= LotData.Mix.ExitHoldTimeoutS:
                    Debug.LogWarning(
                        $"[sim] held at {journey.ExitGate} for {LotData.Mix.ExitHoldTimeoutS:0} s with no release; " +
                        $"removed (card {journey.CardUid})");
                    _queues[journey.ExitGate].Remove(journey);
                    RestCard(journey, now);
                    Finish(journey, Outcome.HoldExpired);
                    break;
                case Phase.ExitWait when journey.ReleaseDue.HasValue && now >= journey.ReleaseDue.Value:
                    // Asked once; the hold timeout stays the fallback if the request fails.
                    journey.ReleaseDue = null;
                    actions.Add(new ReleaseRequestAction(journey.ExitGate, journey.CardUid));
                    break;
            }
        }

        // --- physical milestones -------------------------------------------------

        /// <summary>The vehicle has stood at the line long enough (FR-1.1): its lane's camera captures it.</summary>
        public List<SimAction> AtBarrier(Journey journey, double now)
        {
            var actions = new List<SimAction>();
            if (journey.Phase == Phase.EntryQueue && IsHead(journey.EntryGate, journey))
            {
                actions.Add(Capture(journey.EntryGate, Direction.Entry, journey));
                journey.Phase = Phase.EntryTapDue;
                journey.Due = now + _rng.Range(LotData.Mix.EntryTapMinS, LotData.Mix.EntryTapMaxS);
            }
            else if (journey.Phase == Phase.ExitQueue && IsHead(journey.ExitGate, journey))
            {
                actions.Add(Capture(journey.ExitGate, Direction.Exit, journey));
                journey.Phase = Phase.ExitTapDue;
                journey.Due = now + _rng.Range(LotData.Mix.ExitTapMinS, LotData.Mix.ExitTapMaxS);
            }
            return actions;
        }

        /// <summary>The vehicle's rear has cleared the barrier: the lane takes the next
        /// vehicle and the arm closes after pass-through (FR-1.3).</summary>
        public List<SimAction> ClearedBarrier(Journey journey, double now)
        {
            var actions = new List<SimAction>();
            string gate;
            if (journey.Phase == Phase.EntryPassing)
            {
                gate = journey.EntryGate;
                _queues[gate].Remove(journey);
                journey.Phase = Phase.DrivingIn;
            }
            else if (journey.Phase == Phase.ExitPassing)
            {
                gate = journey.ExitGate;
                _queues[gate].Remove(journey);
                if (journey.ReleasedManually) RestCard(journey, now);
                else FreeCard(journey);
                Finish(journey, Outcome.Left);
            }
            else
            {
                return actions;
            }
            _barrierClosesAt.Remove(gate);
            actions.Add(new BarrierAction(gate, false, GateAction.Close, "passed_through"));
            return actions;
        }

        /// <summary>The vehicle stands in its bay.</summary>
        public void Parked(Journey journey, double now)
        {
            if (journey.Phase != Phase.DrivingIn || journey.Bay == null) return;
            journey.Bay.Reserved = false;
            journey.Bay.Occupied = true;
            journey.Phase = Phase.Parked;
            journey.Due = now + journey.DwellS;
        }

        /// <summary>The vehicle reached the exit queue: out of its bay, or round the loop with none.</summary>
        public void ReachedExit(Journey journey, double now)
        {
            bool fromBay = journey.Phase == Phase.DrivingOut;
            bool withoutBay = journey.Phase == Phase.DrivingIn && journey.Bay == null;
            if (!fromBay && !withoutBay) return;
            _queues[journey.ExitGate].Add(journey);
            journey.Phase = Phase.ExitQueue;
        }

        // --- commands -----------------------------------------------------------

        /// <summary>
        /// A barrier command for one of the lanes; only OPEN moves a vehicle. At an
        /// entry, OPEN admits the vehicle waiting at the barrier and names its
        /// session. At an exit, OPEN with that vehicle's session id means its session
        /// closed; OPEN with none is an operator's manual release of a held exit.
        /// </summary>
        public List<SimAction> OnCommand(string gateId, string action, int? sessionId, int? autoCloseS,
                                         string reason, double now)
        {
            var actions = new List<SimAction>();
            if (!_queues.TryGetValue(gateId, out List<Journey> queue)) return actions;
            if (action == GateAction.Close)
            {
                _barrierClosesAt.Remove(gateId);
                actions.Add(new BarrierAction(gateId, false, GateAction.Close, reason));
                return actions;
            }
            if (action != GateAction.Open) return actions;
            actions.Add(new BarrierAction(gateId, true, GateAction.Open, reason));
            double autoClose = autoCloseS.HasValue && autoCloseS.Value > 0
                ? autoCloseS.Value
                : LotData.Mix.DefaultAutoCloseS;
            _barrierClosesAt[gateId] = now + autoClose;
            Journey head = queue.Count > 0 ? queue[0] : null;
            if (head == null) return actions;
            if (head.Phase == Phase.EntryWait)
            {
                head.SessionId = sessionId;
                head.Phase = Phase.EntryPassing;
            }
            else if (head.Phase == Phase.ExitWait)
            {
                if (sessionId == null)
                {
                    Debug.Log($"[sim] manual release at {gateId} for card {head.CardUid}");
                    head.ReleasedManually = true;
                }
                else if (sessionId != head.SessionId)
                {
                    return actions;
                }
                head.Phase = Phase.ExitPassing;
            }
            return actions;
        }

        // --- helpers --------------------------------------------------------------

        private bool IsHead(string gateId, Journey journey)
        {
            List<Journey> queue = _queues[gateId];
            return queue.Count > 0 && queue[0] == journey;
        }

        private static CaptureAction Capture(string gateId, string direction, Journey journey)
        {
            bool leaving = direction == Direction.Exit;
            return new CaptureAction(gateId, direction, leaving ? journey.ExitPlate : journey.EntryPlate,
                journey.VehicleClass, leaving ? journey.ExitType : journey.VehicleType,
                leaving ? journey.ExitColour : journey.ColorName);
        }

        private static void Finish(Journey journey, Outcome outcome)
        {
            journey.Phase = Phase.Done;
            journey.Outcome = outcome;
        }

        private void FreeCard(Journey journey)
        {
            if (journey.FleetTag) _fleetInJourney.Remove(journey.CardUid);
            else GuestCards.Release(journey.CardUid);
        }

        /// <summary>A card that may still be inside an open session sits out until the backend's sweep closes it.</summary>
        private void RestCard(Journey journey, double now)
        {
            if (journey.FleetTag)
            {
                _fleetInJourney.Remove(journey.CardUid);
                _tagRestingUntil[journey.CardUid] = now + LotData.Mix.CardRestS;
            }
            else
            {
                GuestCards.Rest(journey.CardUid, now);
            }
        }
    }
}
