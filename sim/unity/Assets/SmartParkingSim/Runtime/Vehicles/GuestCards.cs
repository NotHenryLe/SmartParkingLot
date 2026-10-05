using System.Collections.Generic;
using System.Linq;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// Unity's own guest cards, SIMU0001-SIMU0300, apart from the mock's SIMG
    /// range so the database shows which simulator ran a session (spec section
    /// 3.3). The lowest free card is taken; a card from a refused or held trip
    /// rests until the backend's sweep has closed its session.
    /// </summary>
    public sealed class GuestCards
    {
        public const string Prefix = "SIMU";

        public readonly IReadOnlyList<string> Uids;
        private readonly double _restS;
        private readonly HashSet<string> _inUse = new HashSet<string>();
        private readonly Dictionary<string, double> _restingUntil = new Dictionary<string, double>();

        public GuestCards(int count, double restS)
        {
            Uids = Enumerable.Range(1, count).Select(n => $"{Prefix}{n:D4}").ToList();
            _restS = restS;
        }

        public string Take(double now)
        {
            foreach (string uid in Uids)
            {
                if (_inUse.Contains(uid)) continue;
                if (_restingUntil.TryGetValue(uid, out double until) && until > now) continue;
                _inUse.Add(uid);
                return uid;
            }
            return null;
        }

        public void Release(string uid) => _inUse.Remove(uid);

        public void Rest(string uid, double now)
        {
            _inUse.Remove(uid);
            _restingUntil[uid] = now + _restS;
        }
    }
}
