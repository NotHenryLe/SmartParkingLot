using System.Collections.Generic;

namespace SmartParkingSim.Sensors
{
    public readonly struct SonarPing
    {
        public readonly int Sensor;
        /// <summary>0 to pings-per-sensor - 1 within the sensor's turn.</summary>
        public readonly int Number;
        /// <summary>Its scheduled time, in simulation seconds.</summary>
        public readonly double At;

        public SonarPing(int sensor, int number, double at)
        {
            Sensor = sensor;
            Number = number;
            At = at;
        }
    }

    /// <summary>
    /// Doc 04 section 4.5's firing order, sensor-major: sensor 0 pings three times
    /// 60 ms apart, then sensor 1, and so on, a 1.8 s sweep of ten. No two
    /// sensors ever fire together, so a stale echo cannot reach a neighbour. The
    /// schedule is fixed in advance; a late frame fires every ping it missed, in
    /// order, each stamped with its own scheduled time.
    /// </summary>
    public sealed class SonarSweep
    {
        private readonly int _sensors;
        private readonly int _pings;
        private readonly double _interval;
        private readonly double _start;
        private long _next;

        public SonarSweep(int sensors, int pingsPerSensor, double intervalS, double start)
        {
            _sensors = sensors;
            _pings = pingsPerSensor;
            _interval = intervalS;
            _start = start;
        }

        public double SweepS => _sensors * _pings * _interval;

        public List<SonarPing> Due(double now)
        {
            var due = new List<SonarPing>();
            while (TimeOf(_next) <= now + 1e-9)
            {
                long k = _next++;
                int inSweep = (int)(k % (_sensors * _pings));
                due.Add(new SonarPing(inSweep / _pings, inSweep % _pings, TimeOf(k)));
            }
            return due;
        }

        private double TimeOf(long k) => _start + k * _interval;
    }
}
