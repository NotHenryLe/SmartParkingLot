using System.Collections.Generic;
using SmartParkingSim.Core;
using SmartParkingSim.Gates;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// One car's journey — doc 01 §4.4 and §4.5.
    ///
    ///     Arriving → AtEntryGate → WaitingForBarrier → DrivingToSlot
    ///              → Parked → LeavingSlot → AtExitGate → WaitingForBarrier
    ///              → Departing → Done
    ///                          ↘ Refused → TurningAround → Done
    ///
    /// The barrier states are the important ones. The car physically waits at
    /// the arm until the platform sends `cmd: open`; it does not assume it will
    /// be let in. So a lot the platform believes is full, or a card already
    /// bound to an open session, actually stops a car here — the control loop is
    /// closed, and the session engine is under test rather than being replayed
    /// past. The Python mock could not do this.
    /// </summary>
    public class VehicleAgent : MonoBehaviour
    {
        public enum Phase
        {
            Arriving, AtEntryGate, WaitingForEntryBarrier, DrivingToSlot,
            Parked, LeavingSlot, AtExitGate, WaitingForExitBarrier,
            Departing, Refused, Done,
        }

        public SimConfig config;
        public Phase phase = Phase.Arriving;

        // Identity, decided at spawn and carried through both gates.
        public string PlateNorm { get; set; }
        public string CardUid { get; set; }
        public VehicleCatalog.Spec Spec { get; set; }
        public VehicleCatalog.Paint Paint { get; set; }
        public LotLayout.Slot AssignedSlot { get; set; }
        /// <summary>FR-1.5: this capture will fail to read, and must still be admitted.</summary>
        public bool OcrWillFail { get; set; }

        public GateController EntryGate { get; set; }
        public GateController ExitGate { get; set; }
        public System.Action<VehicleAgent> OnFinished { get; set; }
        public System.Action<VehicleAgent> OnParked { get; set; }
        public System.Action<VehicleAgent> OnLeftSlot { get; set; }

        private readonly Queue<Vector3> _waypoints = new();
        private Vector3 _target;
        private bool _hasTarget;
        private float _dwellUntil;
        private float _waitingSince;
        private float _speed;

        private void Awake() => config = SimConfig.Resolve(config);

        public void Begin(float dwellSeconds)
        {
            _dwellUntil = dwellSeconds;
            FollowPath(LotLayout.PathToEntryGate(config));
            phase = Phase.Arriving;
        }

        private void FollowPath(IEnumerable<Vector3> path)
        {
            _waypoints.Clear();
            foreach (Vector3 point in path) _waypoints.Enqueue(point);
            // The first waypoint of a fresh path is usually where we already
            // stand; stepping to it would spin the car on the spot.
            if (_waypoints.Count > 0 &&
                Vector3.Distance(_waypoints.Peek(), transform.position) < 0.5f)
                _waypoints.Dequeue();
            _hasTarget = false;
        }

        private void Update()
        {
            switch (phase)
            {
                case Phase.Arriving:
                    if (Drive()) { phase = Phase.AtEntryGate; EntryGate.RequestEntry(this); }
                    break;

                case Phase.AtEntryGate:
                    phase = Phase.WaitingForEntryBarrier;
                    _waitingSince = Time.time;
                    break;

                case Phase.WaitingForEntryBarrier:
                    if (EntryGate.IsOpenFor(this))
                    {
                        FollowPath(LotLayout.PathToSlot(config, AssignedSlot));
                        phase = Phase.DrivingToSlot;
                    }
                    else if (Time.time - _waitingSince > config.barrierWaitTimeoutS)
                    {
                        // The platform refused, or never answered. Either way the
                        // driver does not sit at the arm indefinitely.
                        Debug.Log($"[Vehicle] {PlateNorm} refused entry; turning around.");
                        EntryGate.Release(this);
                        FollowPath(LotLayout.PathTurnAround(config));
                        phase = Phase.Refused;
                    }
                    break;

                case Phase.DrivingToSlot:
                    if (Drive())
                    {
                        AlignInSlot();
                        _dwellUntil += Time.time;
                        phase = Phase.Parked;
                        OnParked?.Invoke(this);
                    }
                    break;

                case Phase.Parked:
                    if (Time.time >= _dwellUntil)
                    {
                        FollowPath(LotLayout.PathToExitGate(config, AssignedSlot));
                        phase = Phase.LeavingSlot;
                        OnLeftSlot?.Invoke(this);
                    }
                    break;

                case Phase.LeavingSlot:
                    if (Drive()) { phase = Phase.AtExitGate; ExitGate.RequestExit(this); }
                    break;

                case Phase.AtExitGate:
                    phase = Phase.WaitingForExitBarrier;
                    _waitingSince = Time.time;
                    break;

                case Phase.WaitingForExitBarrier:
                    // FR-4.5: a plate mismatch holds the barrier and needs an
                    // operator. Simulated here as a long wait that eventually
                    // clears, so the review queue has something real in it.
                    if (ExitGate.IsOpenFor(this) ||
                        Time.time - _waitingSince > config.barrierWaitTimeoutS * 2f)
                    {
                        ExitGate.Release(this);
                        FollowPath(LotLayout.PathAfterExit(config));
                        phase = Phase.Departing;
                    }
                    break;

                case Phase.Departing:
                case Phase.Refused:
                    if (Drive()) { phase = Phase.Done; OnFinished?.Invoke(this); }
                    break;
            }
        }

        /// <summary>Advance along the path. Returns true on arrival at the last waypoint.</summary>
        private bool Drive()
        {
            if (!_hasTarget)
            {
                if (_waypoints.Count == 0) return true;
                _target = _waypoints.Dequeue();
                _hasTarget = true;
            }

            Vector3 flatTarget = new Vector3(_target.x, transform.position.y, _target.z);
            Vector3 toTarget = flatTarget - transform.position;

            if (toTarget.sqrMagnitude < 0.09f)
            {
                _hasTarget = false;
                return _waypoints.Count == 0;
            }

            // Slow down for the last stretch so parking does not look like a
            // collision, and so the sonar sees a settling roof rather than a
            // teleport.
            float remaining = toTarget.magnitude + _waypoints.Count * 5f;
            float desired = Mathf.Lerp(1.2f, config.vehicleSpeed, Mathf.Clamp01(remaining / 8f));
            _speed = Mathf.MoveTowards(_speed, desired, 6f * Time.deltaTime);

            Quaternion heading = Quaternion.LookRotation(toTarget.normalized, Vector3.up);
            transform.rotation = Quaternion.RotateTowards(
                transform.rotation, heading, 180f * Time.deltaTime);
            transform.position += transform.forward * (_speed * Time.deltaTime);
            return false;
        }

        /// <summary>
        /// Settle into the slot: centred, facing away from the aisle, with a
        /// small random offset so every car is not parked identically. The
        /// offset is what makes an off-centre car test the sonar's cone and the
        /// camera's polygon rather than always hitting dead centre.
        /// </summary>
        private void AlignInSlot()
        {
            var random = new SimRandom(config.randomSeed + GetInstanceID());
            float lateral = random.Range(-0.28f, 0.28f);
            float longitudinal = random.Range(-0.45f, 0.45f);

            transform.position = AssignedSlot.Center
                                 + new Vector3(lateral, 0f, 0f)
                                 + AssignedSlot.Facing * longitudinal;
            transform.rotation = Quaternion.LookRotation(AssignedSlot.Facing, Vector3.up);
            _speed = 0f;
        }
    }
}
