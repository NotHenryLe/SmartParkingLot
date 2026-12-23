using SmartParkingSim.Core;

namespace SmartParkingSim.Vehicles
{
    /// <summary>A trip's phases, as platform/sim/journeys.py names them.</summary>
    public enum Phase
    {
        EntryQueue, EntryTapDue, EntryWait, EntryPassing, DrivingIn, Parked,
        DrivingOut, ExitQueue, ExitTapDue, ExitWait, ExitPassing, Done,
    }

    /// <summary>How a finished trip ended.</summary>
    public enum Outcome { None, Left, TurnedAway, HoldExpired }

    /// <summary>One bay as the traffic sees it: promised, taken, or holding a bin.</summary>
    public sealed class Bay
    {
        public readonly BayData Data;
        public bool Occupied;
        public bool Reserved;
        public bool Obstacle;

        public Bay(BayData data)
        {
            Data = data;
        }

        public string Code => Data.Code;
        public string Accepts => Data.Accepts;
        public bool IsFree => !(Occupied || Reserved || Obstacle);
    }

    public sealed class Journey
    {
        public string VehicleClass;
        /// <summary>What the entry camera reads; null is a failed read.</summary>
        public string EntryPlate;
        /// <summary>What the exit camera reads: another plate on a mismatch trip.</summary>
        public string ExitPlate;
        public string VehicleType;
        public string ColorName;
        /// <summary>What the exit camera sees: not the two above on a swapped trip.</summary>
        public string ExitType;
        public string ExitColour;
        /// <summary>Came in on the plate of a vehicle that was parked then.</summary>
        public bool CopiedPlate;
        public string CardUid;
        /// <summary>The card is a fleet member's registered tag.</summary>
        public bool FleetTag;
        /// <summary>Null when its class was full on arrival (spec section 4.4).</summary>
        public Bay Bay;
        public double DwellS;
        public string EntryGate;
        public string ExitGate;
        public Phase Phase = Phase.EntryQueue;
        public double Due;
        public double WaitingSince;
        /// <summary>From the entry OPEN; the exit waits for an OPEN carrying it.</summary>
        public int? SessionId;
        /// <summary>Let out by an operator's OPEN with no session id: its session is still open.</summary>
        public bool ReleasedManually;
        public Outcome Outcome = Outcome.None;
        /// <summary>When the simulated guard asks for a release; drawn on entering ExitWait, null once asked.</summary>
        public double? ReleaseDue;
    }

    public abstract class SimAction
    {
        public readonly string GateId;

        protected SimAction(string gateId)
        {
            GateId = gateId;
        }
    }

    /// <summary>The lane camera's capture: a GateEvent.</summary>
    public sealed class CaptureAction : SimAction
    {
        public readonly string Direction;
        /// <summary>Null is a failed read.</summary>
        public readonly string Plate;
        public readonly string VehicleClass;
        public readonly string VehicleType;
        public readonly string ColorName;

        public CaptureAction(string gateId, string direction, string plate, string vehicleClass,
                             string vehicleType, string colorName) : base(gateId)
        {
            Direction = direction;
            Plate = plate;
            VehicleClass = vehicleClass;
            VehicleType = vehicleType;
            ColorName = colorName;
        }
    }

    /// <summary>A card tap: a CardEvent.</summary>
    public sealed class CardTapAction : SimAction
    {
        public readonly string Direction;
        public readonly string CardUid;
        public readonly int? SessionId;

        public CardTapAction(string gateId, string direction, string cardUid, int? sessionId) : base(gateId)
        {
            Direction = direction;
            CardUid = cardUid;
            SessionId = sessionId;
        }
    }

    /// <summary>The simulated guard asks the backend to release the vehicle held at this gate (plan 4d, R11).</summary>
    public sealed class ReleaseRequestAction : SimAction
    {
        public readonly string CardUid;

        public ReleaseRequestAction(string gateId, string cardUid) : base(gateId)
        {
            CardUid = cardUid;
        }
    }

    /// <summary>An arm movement: a retained GateStatus.</summary>
    public sealed class BarrierAction : SimAction
    {
        public readonly bool IsOpen;
        public readonly string Action;
        public readonly string Reason;

        public BarrierAction(string gateId, bool isOpen, string action, string reason) : base(gateId)
        {
            IsOpen = isOpen;
            Action = action;
            Reason = reason;
        }
    }
}
