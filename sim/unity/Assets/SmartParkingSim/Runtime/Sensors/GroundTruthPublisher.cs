using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// What is really in each bay, for FR-10's comparison (spec section 5.3): a
    /// bay is occupied when a vehicle's centre stands inside its polygon. A bin
    /// is not a vehicle, so a bay holding one stays free here while its sonar reads
    /// it occupied, the sonar's documented false positive (doc 04 section 6.4).
    /// Each bay's state goes to the platform once at the start, then on change,
    /// checked once a second, stamped with the second the change was seen.
    /// That stamp is the change itself, which is what the platform's latency
    /// (FR-10.3) is measured from. Both sensors take a few seconds to confirm a
    /// change, so the accuracy is scored settle_s=10 later
    /// (GET /api/v1/evaluation/metrics, doc 05 section 4); scored at the stamp,
    /// every sensor is scored on what it said before the change reached it.
    /// The backend stores these rows as simulated: they go to the simulator's own
    /// route, with its token (PlatformApi.PostGroundTruthAsync).
    /// </summary>
    public sealed class GroundTruthPublisher
    {
        private readonly IReadOnlyList<BayData> _bays;
        private readonly Func<string, string, DateTime, Task> _post;
        private readonly double _intervalS;
        private readonly Dictionary<string, string> _last = new Dictionary<string, string>();
        private double _next = double.MinValue;

        public GroundTruthPublisher(IReadOnlyList<BayData> bays, Func<string, string, DateTime, Task> post,
                                    double intervalS = 1.0)
        {
            _bays = bays;
            _post = post;
            _intervalS = intervalS;
        }

        public static Dictionary<string, string> Truth(IEnumerable<BayData> bays, IEnumerable<Vector2> vehicleCentres)
        {
            List<Vector2> centres = vehicleCentres.ToList();
            return bays.ToDictionary(
                bay => bay.Code,
                bay => centres.Any(centre => LotMath.Contains(bay.Polygon, centre)) ? SlotState.Occupied : SlotState.Free);
        }

        public void Update(double now, DateTime ts, IEnumerable<Vector2> vehicleCentres)
        {
            if (now < _next) return;
            _next = now + _intervalS;
            foreach (KeyValuePair<string, string> bay in Truth(_bays, vehicleCentres))
            {
                if (_last.TryGetValue(bay.Key, out string last) && last == bay.Value) continue;
                _last[bay.Key] = bay.Value;
                _ = Send(bay.Key, bay.Value, ts);
            }
        }

        private async Task Send(string code, string state, DateTime ts)
        {
            try
            {
                await _post(code, state, ts);
            }
            catch (Exception exc)
            {
                Debug.LogWarning($"[sim] ground truth for {code} failed: {exc.Message}");
            }
        }
    }
}
