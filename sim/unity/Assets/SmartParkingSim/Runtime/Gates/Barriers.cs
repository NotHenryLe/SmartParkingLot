using System.Collections.Generic;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Gates
{
    /// <summary>
    /// The four barrier arms (spec section 6.1). An arm moves only on Traffic's
    /// barrier actions, which come from the platform's OPEN, a pass-through or the
    /// auto-close; each is published as the gate node's retained GateStatus.
    /// </summary>
    public sealed class Barriers
    {
        public const float SwingDegPerS = 90f;

        private readonly IReadOnlyDictionary<string, Transform> _arms;
        private readonly ISimBridge _bridge;
        private readonly Dictionary<string, float> _angle = new Dictionary<string, float>();
        private readonly Dictionary<string, float> _target = new Dictionary<string, float>();

        public Barriers(IReadOnlyDictionary<string, Transform> arms, ISimBridge bridge)
        {
            _arms = arms;
            _bridge = bridge;
            foreach (string gateId in arms.Keys)
            {
                _angle[gateId] = 0f;
                _target[gateId] = 0f;
            }
        }

        public bool IsUp(string gateId) =>
            _angle.TryGetValue(gateId, out float angle) && angle >= LotBuilder.OpenArmAngle - 10f;

        public void Apply(BarrierAction action)
        {
            if (!_arms.ContainsKey(action.GateId)) return;
            _target[action.GateId] = action.IsOpen ? LotBuilder.OpenArmAngle : 0f;
            Publish(action.GateId, action.IsOpen, action.Action, action.Reason);
        }

        /// <summary>Every barrier closed, as each gate node reports when it connects.</summary>
        public void ReportAllClosed(string reason)
        {
            foreach (string gateId in _arms.Keys)
            {
                _target[gateId] = 0f;
                Publish(gateId, false, GateAction.Close, reason);
            }
        }

        public void Step(float dt)
        {
            foreach (KeyValuePair<string, Transform> arm in _arms)
            {
                float angle = Mathf.MoveTowards(_angle[arm.Key], _target[arm.Key], SwingDegPerS * dt);
                _angle[arm.Key] = angle;
                arm.Value.localRotation = Quaternion.Euler(0f, 0f, angle);
            }
        }

        private void Publish(string gateId, bool isOpen, string action, string reason)
        {
            var status = new GateStatus
            {
                event_id = Uuid7.NewString(),
                node_id = gateId,
                ts = SimServices.Now,
                sim = true,
                online = true,
                barrier = isOpen ? BarrierState.Open : BarrierState.Closed,
                last_action = action,
                last_reason = reason,
            };
            _bridge.Publish(gateId, MqttTopics.GateStatus(gateId), status, qos: 1, retain: true);
        }
    }
}
