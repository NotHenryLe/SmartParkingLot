using System.Collections.Generic;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// Doc 06 section 4.3: a source publishes a bay when its state changes or its
    /// keep-alive is due, never every tick. One policy per source per node.
    /// </summary>
    public sealed class EmissionPolicy
    {
        private readonly double _keepAliveS;
        private readonly Dictionary<string, double> _last = new Dictionary<string, double>();

        public EmissionPolicy(double keepAliveS)
        {
            _keepAliveS = keepAliveS;
        }

        /// <summary>True, and recorded as published, when this key should go out now.</summary>
        public bool ShouldPublish(string key, bool changed, double now)
        {
            if (changed || !_last.TryGetValue(key, out double last) || now - last >= _keepAliveS)
            {
                _last[key] = now;
                return true;
            }
            return false;
        }

        /// <summary>Forget a key, so its next reading goes out (after a dropout).</summary>
        public void Forget(string key) => _last.Remove(key);
    }
}
