using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// A bin in a free bay now and then, on the SplObstacle layer: an echo for
    /// the sonar, nothing for the camera, so the two sources disagree for a
    /// documented reason (spec section 4.4; the timings are mock_publisher.py's).
    /// One at a time; never a bay a vehicle is heading for.
    /// </summary>
    public sealed class Obstacles
    {
        private readonly IReadOnlyList<Bay> _bays;
        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private double _next = double.MaxValue;
        private double _until;
        private GameObject _bin;

        public Obstacles(IReadOnlyList<Bay> bays, SimConfig config, SimRandom rng)
        {
            _bays = bays;
            _config = config;
            _rng = rng;
        }

        public Bay Current { get; private set; }

        public void Start(double now) =>
            _next = now + _rng.Range(_config.obstacleEveryMinS, _config.obstacleEveryMaxS);

        public void Update(double now)
        {
            if (Current != null && now >= _until) Remove(now);
            if (Current != null || !_config.enableObstacles || now < _next) return;
            List<Bay> free = _bays.Where(b => b.IsFree).ToList();
            if (free.Count == 0)
            {
                _next = now + 30.0;
                return;
            }
            Current = _rng.Pick(free);
            Current.Obstacle = true;
            float duration = _rng.Range(_config.obstacleForMinS, _config.obstacleForMaxS);
            _until = now + duration;
            // Under the bay's sonar, where a bin left in the bay would stand.
            Vector3 mount = LotData.SonarMounts.First(m => m.BayCode == Current.Code).Position;
            _bin = VehicleFactory.BuildObstacle($"Bin {Current.Code}");
            _bin.transform.position = new Vector3(mount.x, 0f, mount.z);
            Debug.Log($"[sim] obstacle in {Current.Code} from {SimServices.Now:o} for {duration:0} s " +
                      "(camera: free, sonar: occupied)");
        }

        public void Clear()
        {
            if (Current != null) Remove(0.0);
        }

        private void Remove(double now)
        {
            Current.Obstacle = false;
            VehicleFactory.DestroyNow(_bin);
            Debug.Log($"[sim] obstacle removed from {Current.Code} at {SimServices.Now:o}");
            Current = null;
            _bin = null;
            _next = now + _rng.Range(_config.obstacleEveryMinS, _config.obstacleEveryMaxS);
        }
    }
}
