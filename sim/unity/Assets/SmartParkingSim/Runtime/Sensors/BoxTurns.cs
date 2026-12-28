using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// When each box of one sonar login pings: the bridge's six turns (turns.py). A box
    /// sends its pulses 60 ms apart from the start of its turn, once a period. All
    /// logins count from the same start, as the bridge has one clock. The schedule is
    /// fixed in advance; a late frame fires every ping it missed, in order, each
    /// stamped with its own scheduled time.
    /// </summary>
    public sealed class BoxTurns
    {
        public const int Turns = 6;
        /// <summary>A finger is two rows of five bays that face each other across the aisle.</summary>
        private const int BaysInRow = 5;

        private readonly List<(double offset, int box, int number)> _round;
        private readonly double _period;
        private readonly double _start;
        private long _next;

        public BoxTurns(int boxes, SimConfig config, double start)
        {
            _period = config.boxPeriodS;
            _start = start;
            _round = Enumerable.Range(0, boxes)
                .SelectMany(box => Enumerable.Range(0, config.boxPings).Select(number =>
                    (offset: TurnOf(box) * _period / Turns + number * (double)config.sonarPingIntervalS, box, number)))
                .OrderBy(ping => ping.offset).ThenBy(ping => ping.box).ToList();
        }

        /// <summary>
        /// 0 to Turns - 1. The second row is three turns ahead of the first, so boxes that
        /// share a turn are three bays apart, the most that six turns allow.
        /// </summary>
        public static int TurnOf(int index) => (index % BaysInRow + 3 * (index / BaysInRow)) % Turns;

        public List<SonarPing> Due(double now)
        {
            var due = new List<SonarPing>();
            while (TimeOf(_next) <= now + 1e-9)
            {
                (double _, int box, int number) = _round[(int)(_next % _round.Count)];
                due.Add(new SonarPing(box, number, TimeOf(_next)));
                _next++;
            }
            return due;
        }

        private double TimeOf(long k) => _start + k / _round.Count * _period + _round[(int)(k % _round.Count)].offset;
    }
}
