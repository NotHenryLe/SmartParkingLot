using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// Single boxes that fall silent, each on its own, as when one loses its power or its
    /// Wi-Fi for a minute. A box is silent for boxSilentShare of the time, 40 to 70 s at a
    /// time, and a failure can come at any moment (exponential waits). THE SHARE IS AN
    /// ASSUMPTION, not a measurement: no box has run yet. The gain of the zone cameras is
    /// nearly proportional to it (Report, E14).
    /// </summary>
    public sealed class BoxSilences
    {
        private sealed class Box
        {
            public string Bay;
            public bool Silent;
            /// <summary>When it falls silent or, if it is, when it speaks again.</summary>
            public double Until;
        }

        private readonly List<Box> _boxes;
        private readonly HashSet<string> _silent = new HashSet<string>();
        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private readonly float _meanWaitS;

        public BoxSilences(IEnumerable<string> bays, SimConfig config, SimRandom rng)
        {
            if (config.boxSilentShare < 0f || config.boxSilentShare >= 1f)
                throw new ArgumentOutOfRangeException(nameof(config), "boxSilentShare must be from 0 to below 1");
            _boxes = bays.Select(bay => new Box { Bay = bay, Until = double.MaxValue }).ToList();
            _config = config;
            _rng = rng;
            float mean = (config.boxSilentForMinS + config.boxSilentForMaxS) / 2f;
            _meanWaitS = config.boxSilentShare > 0f ? mean * (1f - config.boxSilentShare) / config.boxSilentShare : 0f;
        }

        public bool IsSilent(string bay) => _silent.Contains(bay);

        public void Start(double now)
        {
            if (_meanWaitS <= 0f) return;
            foreach (Box box in _boxes) box.Until = now + _rng.Exponential(_meanWaitS);
        }

        public void Update(double now)
        {
            foreach (Box box in _boxes)
            {
                if (now < box.Until) continue;
                box.Silent = !box.Silent;
                if (box.Silent)
                {
                    float duration = _rng.Range(_config.boxSilentForMinS, _config.boxSilentForMaxS);
                    box.Until = now + duration;
                    _silent.Add(box.Bay);
                    Debug.Log($"[sim] silence of {box.Bay} from {SimServices.Now:o} for {duration:0} s");
                }
                else
                {
                    box.Until = now + _rng.Exponential(_meanWaitS);
                    _silent.Remove(box.Bay);
                }
            }
        }
    }
}
