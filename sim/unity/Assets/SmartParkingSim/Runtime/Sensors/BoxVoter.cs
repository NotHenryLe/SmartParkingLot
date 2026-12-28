using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// The bridge's vote over a box's last three measurements (voting.py): two that agree
    /// confirm free or occupied. Unknown takes all three, so that one lost measurement
    /// cannot blank a bay. SlotFilter differs in that a measurement without
    /// an echo leaves no vote at all.
    /// </summary>
    public sealed class BoxVoter
    {
        private readonly int _needed;
        private readonly int _window;
        private readonly Queue<string> _votes = new Queue<string>();

        /// <summary>The confirmed state, or null before the first two votes agree.</summary>
        public string State { get; private set; }

        public BoxVoter(int needed, int window)
        {
            _needed = needed;
            _window = window;
        }

        /// <summary>True when the confirmed state has just changed.</summary>
        public bool Vote(string state)
        {
            _votes.Enqueue(state);
            if (_votes.Count > _window) _votes.Dequeue();
            int needed = state == SlotState.Unknown ? _window : _needed;
            if (state == State || _votes.Count(v => v == state) < needed) return false;
            State = state;
            return true;
        }

        /// <summary>The box is lost: unknown at once, and its votes go.</summary>
        public void Expire()
        {
            _votes.Clear();
            State = SlotState.Unknown;
        }
    }
}
