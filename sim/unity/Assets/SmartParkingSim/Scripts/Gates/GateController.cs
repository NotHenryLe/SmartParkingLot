using System.Collections;
using System.Collections.Generic;
using Newtonsoft.Json;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Gates
{
    /// <summary>
    /// An entry or exit station — doc 01 §4.4 and §4.5, FR-1 and FR-2.
    ///
    /// The capture and the card tap are two separate events separated by
    /// several seconds, which is AD-8's whole point: the RFID UID does not
    /// exist at the moment the camera fires, so the platform creates a PENDING
    /// session first and binds the card afterwards. Publishing both at once
    /// would hide the very race the design exists to handle.
    ///
    /// The arm is raised only by a `cmd: open` from the platform. Nothing in
    /// this class decides to admit a car.
    /// </summary>
    public class GateController : MonoBehaviour
    {
        public SimConfig config;

        [Tooltip("Gate id; must match a node in the platform and a block in mosquitto/acl.")]
        public string gateId;

        [Tooltip("Entry gates create sessions; exit gates close them.")]
        public bool isEntry = true;

        [Tooltip("The barrier arm, rotated about its hinge when the platform opens it.")]
        public Transform barrierArm;

        private SimBridge _bridge;
        private SimRandom _random;

        private VehicleAgent _atGate;
        private bool _armOpen;
        private float _openUntil;
        private string _barrierState = BarrierState.Closed;

        private void Start()
        {
            config = SimConfig.Resolve(config);
            _bridge = SimBridge.Instance;
            _random = new SimRandom(config.randomSeed + gateId.GetHashCode());

            // The platform is the only thing that opens this barrier.
            _bridge.On(MqttTopics.GateCmd(gateId), OnCommand);
            PublishStatus();
            StartCoroutine(StatusKeepAlive());
        }

        private void Update()
        {
            // FR-1.3: the arm closes after pass-through or a timeout, and each
            // close is logged with its cause.
            if (_armOpen && Time.time >= _openUntil) SetArm(false, "auto_close_timeout");

            float targetAngle = _armOpen ? 90f : 0f;
            if (barrierArm != null)
            {
                Quaternion target = Quaternion.Euler(targetAngle, 0f, 0f);
                barrierArm.localRotation = Quaternion.RotateTowards(
                    barrierArm.localRotation, target, 120f * Time.deltaTime);
            }
        }

        // ── the vehicle side ────────────────────────────────────────────────

        /// <summary>A car has arrived at the entry arm.</summary>
        public void RequestEntry(VehicleAgent vehicle)
        {
            _atGate = vehicle;
            StartCoroutine(EntrySequence(vehicle));
        }

        /// <summary>A car has arrived at the exit arm.</summary>
        public void RequestExit(VehicleAgent vehicle)
        {
            _atGate = vehicle;
            StartCoroutine(ExitSequence(vehicle));
        }

        public bool IsOpenFor(VehicleAgent vehicle) => _armOpen && _atGate == vehicle;

        public void Release(VehicleAgent vehicle)
        {
            if (_atGate == vehicle) _atGate = null;
        }

        private IEnumerator EntrySequence(VehicleAgent vehicle)
        {
            // FR-1.1: presence must be stable before the capture burst fires, so
            // a pedestrian walking past does not trigger one.
            yield return new WaitForSeconds(config.presenceStableS);

            PublishCapture(vehicle, Direction.Entry, vehicle.OcrWillFail, vehicle.PlateNorm);

            // The driver still has to reach the reader. This gap is why AD-8
            // splits session creation from card binding.
            yield return new WaitForSeconds(
                _random.Range(config.cardTapDelayMinS, config.cardTapDelayMaxS));

            PublishCard(vehicle, Direction.Entry);
        }

        private IEnumerator ExitSequence(VehicleAgent vehicle)
        {
            yield return new WaitForSeconds(config.presenceStableS);

            // FR-4.5: occasionally the exit read differs from the entry read.
            // The platform must hold the barrier and raise a mismatch rather
            // than let the car out, and the review queue needs real examples.
            bool mismatch = _random.Chance(config.exitMismatchRate);
            string plate = mismatch ? VehicleCatalog.RandomPlate(_random) : vehicle.PlateNorm;
            PublishCapture(vehicle, Direction.Exit, ocrFailed: false, plateNorm: plate);

            yield return new WaitForSeconds(
                _random.Range(config.cardTapDelayMinS, config.cardTapDelayMaxS));

            PublishCard(vehicle, Direction.Exit);
        }

        // ── publishing ──────────────────────────────────────────────────────

        private void PublishCapture(VehicleAgent vehicle, string direction, bool ocrFailed, string plateNorm)
        {
            // FR-1.5: when the read fails the plate is unknown and the session is
            // flagged for review — but the barrier must still open. Nothing here
            // withholds the event; the platform decides.
            var payload = new GateEvent
            {
                event_id = Uuid7.NewString(),
                node_id = gateId,
                ts = SimBridge.Now,
                sim = true,
                direction = direction,
                plate_text = ocrFailed ? null : VehicleCatalog.FormatPlate(plateNorm),
                plate_norm = ocrFailed ? null : plateNorm,
                plate_conf = ocrFailed
                    ? System.Math.Round(_random.Range(0.50f, 0.78f), 3)
                    : System.Math.Round(_random.Range(0.85f, 0.99f), 3),
                plate_line_type = PlateLineType.Single,
                plate_bg_class = PlateBgClass.White,
                vehicle_type = vehicle.Spec.TypeName,
                type_conf = System.Math.Round(_random.Range(0.72f, 0.98f), 3),
                color_name = vehicle.Paint.ColorName,
                color_hex = vehicle.Paint.Hex,
                color_conf = System.Math.Round(_random.Range(0.70f, 0.95f), 3),
                needs_review = ocrFailed,
            };

            _bridge.Publish(gateId, MqttTopics.GateEvent(gateId), payload);
            Debug.Log($"[{gateId}] capture {direction} plate={(ocrFailed ? "UNKNOWN" : plateNorm)}");
        }

        private void PublishCard(VehicleAgent vehicle, string direction)
        {
            // session_id is deliberately omitted: at the moment the driver taps,
            // a real reader has no way of knowing the id the server minted. The
            // session engine resolves it from the gate and the time window.
            _bridge.Publish(gateId, MqttTopics.GateCard(gateId), new CardEvent
            {
                event_id = Uuid7.NewString(),
                node_id = gateId,
                ts = SimBridge.Now,
                sim = true,
                card_uid = vehicle.CardUid,
                direction = direction,
            });
        }

        private void OnCommand(string topic, string payload)
        {
            GateCommand command;
            try { command = _bridge.Deserialize<GateCommand>(payload); }
            catch (JsonException exc)
            {
                Debug.LogWarning($"[{gateId}] undecodable command: {exc.Message}");
                return;
            }
            if (command == null) return;

            switch (command.action)
            {
                case GateAction.Open:
                    _openUntil = Time.time + (command.auto_close_s ?? 15);
                    SetArm(true, command.reason);
                    break;
                case GateAction.Close:
                    SetArm(false, command.reason);
                    break;
                case GateAction.Hold:
                    _openUntil = Time.time + 600f;
                    break;
            }
        }

        private void SetArm(bool open, string reason)
        {
            if (_armOpen == open) return;
            _armOpen = open;
            _barrierState = open ? BarrierState.Open : BarrierState.Closed;
            Debug.Log($"[{gateId}] barrier {(open ? "OPEN" : "CLOSED")} ({reason})");
            PublishStatus(reason);
        }

        private void PublishStatus(string reason = "startup")
        {
            _bridge.Publish(gateId, MqttTopics.GateStatus(gateId), new GateStatus
            {
                event_id = Uuid7.NewString(),
                node_id = gateId,
                ts = SimBridge.Now,
                sim = true,
                online = true,
                barrier = _barrierState,
                last_reason = reason,
            }, qos: 1, retain: true);
        }

        /// <summary>
        /// Republish the retained status periodically. The dashboard's gate strip
        /// reads this, and a status that only ever changes on movement would show
        /// an empty strip on a quiet morning.
        /// </summary>
        private IEnumerator StatusKeepAlive()
        {
            var wait = new WaitForSeconds(config.keepAliveS);
            while (true)
            {
                yield return wait;
                PublishStatus("keep_alive");
            }
        }
    }
}
