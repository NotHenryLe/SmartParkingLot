using System.Collections.Generic;
using SmartParkingSim.Bridge;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// Hysteresis plus N-of-M confirmation — FR-5.4 and doc 01 §5.2.
    ///
    /// Shared by both sensing sources on purpose. If the camera and the
    /// ultrasonic filtered differently, a disagreement between them would be
    /// partly an artefact of the filters rather than of the sensors, and the
    /// comparison study would be measuring the wrong thing.
    ///
    /// The dead band is what removes flicker from a car manoeuvring into a slot
    /// or a pedestrian walking through it: inside the band the state is held,
    /// not changed. Feed HoldCandidate for "I saw something ambiguous" and null
    /// for "I saw nothing at all".
    /// </summary>
    public sealed class SlotFilter
    {
        /// <summary>Returned by a source that cannot decide this tick.</summary>
        public const string HoldCandidate = null;

        private readonly int _n;
        private readonly int _m;
        private readonly Queue<string> _recent = new();

        public string State { get; private set; } = SlotState.Unknown;

        public SlotFilter(int n, int m)
        {
            _n = n;
            _m = m;
        }

        /// <summary>
        /// Offer this tick's candidate. Returns true if the confirmed state
        /// changed, in which case State holds the new value.
        ///
        /// A null candidate is a hold: it neither confirms nor contradicts, so
        /// it is not pushed into the window. A run of holds therefore leaves the
        /// state exactly where it was, which is the intent of the dead band.
        /// </summary>
        public bool Offer(string candidate)
        {
            if (candidate == null) return false;

            _recent.Enqueue(candidate);
            while (_recent.Count > _m) _recent.Dequeue();

            int agreeing = 0;
            foreach (string entry in _recent)
                if (entry == candidate) agreeing++;

            if (agreeing < _n || candidate == State) return false;

            State = candidate;
            return true;
        }

        /// <summary>
        /// Force UNKNOWN and forget the window — used when the source itself is
        /// unhealthy (a covered lens, a node that has stopped). Doc 06 rule 3:
        /// any uncertainty becomes UNKNOWN and is surfaced, never held as a
        /// stale value presented as current.
        /// </summary>
        public bool ForceUnknown()
        {
            _recent.Clear();
            if (State == SlotState.Unknown) return false;
            State = SlotState.Unknown;
            return true;
        }

        /// <summary>
        /// Camera candidate from a fill ratio, with the FR-5.4 dead band:
        /// occupied ≥ 0.45, free ≤ 0.25, hold in between.
        /// </summary>
        public static string CandidateFromFillRatio(float fillRatio, float tOccupied, float tFree)
        {
            if (fillRatio >= tOccupied) return SlotState.Occupied;
            if (fillRatio <= tFree) return SlotState.Free;
            return HoldCandidate;
        }

        /// <summary>
        /// Ultrasonic candidate from a filtered distance, in metres.
        ///
        /// Doc 04 §4.4: occupied when d &lt; H − 0.50 m. The free threshold sits
        /// a little higher so a roof resting exactly on the boundary cannot
        /// chatter between the two.
        /// </summary>
        public static string CandidateFromDistance(
            float? distanceM, float mountHeight, float occupiedMargin, float freeMargin)
        {
            if (!distanceM.HasValue) return HoldCandidate;   // no echo this sweep
            float occupiedBelow = mountHeight - occupiedMargin;
            float freeAbove = mountHeight - freeMargin;
            if (distanceM.Value < occupiedBelow) return SlotState.Occupied;
            if (distanceM.Value > freeAbove) return SlotState.Free;
            return HoldCandidate;
        }
    }
}
