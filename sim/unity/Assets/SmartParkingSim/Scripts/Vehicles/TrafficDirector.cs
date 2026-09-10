using System.Collections;
using System.Collections.Generic;
using SmartParkingSim.Core;
using SmartParkingSim.Gates;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// Spawns traffic and keeps the lot's physical truth.
    ///
    /// Arrivals are drawn from an exponential distribution, which is what a
    /// Poisson process gives: cars arriving independently at a constant average
    /// rate. A fixed interval would produce a metronome that never queues two
    /// cars at the gate, and the link ambiguity of doc 01 §5.3 would never
    /// occur.
    ///
    /// A slot is reserved the moment a car is dispatched, not when it arrives.
    /// Without that, two cars sent thirty seconds apart both pick the same empty
    /// space and park inside one another.
    /// </summary>
    public class TrafficDirector : MonoBehaviour
    {
        public SimConfig config;
        public GateController entryGate;
        public GateController exitGate;

        [Tooltip("Assigned by SceneBuilder. Vehicles and obstacles must be on separate layers so the camera's vehicle mask excludes obstacles.")]
        public int vehicleLayer;
        public int obstacleLayer;

        private SimRandom _random;
        private readonly List<LotLayout.Slot> _slots = new();
        private readonly HashSet<string> _reserved = new();
        private readonly Dictionary<string, VehicleAgent> _occupants = new();
        private readonly List<string> _cards = new();
        private readonly HashSet<string> _cardsInUse = new();

        /// <summary>Physical truth: which slots really hold a vehicle right now.</summary>
        public IReadOnlyDictionary<string, VehicleAgent> Occupants => _occupants;

        private void Start()
        {
            config = SimConfig.Resolve(config);
            _random = new SimRandom(config.randomSeed);
            _slots.AddRange(LotLayout.AllSlots(config));

            // Matches the cards the seed script creates, so a tap resolves to a
            // real row in the platform's card inventory rather than auto-creating
            // one and bypassing the blocked-card check.
            for (int i = 1; i <= 20; i++) _cards.Add($"04{i:D2}B7C1");

            StartCoroutine(SpawnLoop());
            if (config.spawnObstacles) StartCoroutine(ObstacleLoop());
        }

        private IEnumerator SpawnLoop()
        {
            // Give the bridge time to connect, so the first capture is not
            // dropped before any node is online.
            yield return new WaitForSeconds(3f);

            while (true)
            {
                yield return new WaitForSeconds(_random.Exponential(config.arrivalMeanS));
                TrySpawn();
            }
        }

        private void TrySpawn()
        {
            LotLayout.Slot? free = PickFreeSlot();
            if (free == null)
            {
                // Worth simulating rather than skipping: the platform should
                // refuse entry and the board should turn red. That path never
                // runs otherwise.
                Debug.Log("[Traffic] lot full; the platform should refuse the next arrival.");
                return;
            }

            string card = PickCard();
            if (card == null)
            {
                Debug.Log("[Traffic] every card is out; nobody can enter.");
                return;
            }

            int specIndex = _random.WeightedIndex(VehicleCatalog.Weights);
            int paintIndex = _random.WeightedIndex(VehicleCatalog.PaintWeights);
            var spec = VehicleCatalog.Specs[specIndex];
            var paint = VehicleCatalog.Paints[paintIndex];
            string plate = VehicleCatalog.RandomPlate(_random);

            GameObject body = VehicleFactory.Build(spec, paint, $"Car {plate}", vehicleLayer);
            body.transform.position = LotLayout.SpawnPoint(config);
            body.transform.rotation = Quaternion.LookRotation(Vector3.right, Vector3.up);

            var agent = body.AddComponent<VehicleAgent>();
            agent.config = config;
            agent.Spec = spec;
            agent.Paint = paint;
            agent.PlateNorm = plate;
            agent.CardUid = card;
            agent.AssignedSlot = free.Value;
            agent.OcrWillFail = _random.Chance(config.ocrFailureRate);
            agent.EntryGate = entryGate;
            agent.ExitGate = exitGate;

            _reserved.Add(free.Value.Code);
            _cardsInUse.Add(card);

            agent.OnParked = a => _occupants[a.AssignedSlot.Code] = a;
            agent.OnLeftSlot = a => _occupants.Remove(a.AssignedSlot.Code);
            agent.OnFinished = a =>
            {
                _reserved.Remove(a.AssignedSlot.Code);
                _occupants.Remove(a.AssignedSlot.Code);
                _cardsInUse.Remove(a.CardUid);
                Destroy(a.gameObject);
            };

            agent.Begin(_random.Range(config.dwellMinS, config.dwellMaxS));
        }

        private LotLayout.Slot? PickFreeSlot()
        {
            var candidates = new List<LotLayout.Slot>();
            foreach (var slot in _slots)
                if (!_reserved.Contains(slot.Code)) candidates.Add(slot);

            if (candidates.Count == 0) return null;
            return candidates[_random.Range(0, candidates.Count)];
        }

        private string PickCard()
        {
            var free = new List<string>();
            foreach (string card in _cards)
                if (!_cardsInUse.Contains(card)) free.Add(card);

            if (free.Count == 0) return null;
            return free[_random.Range(0, free.Count)];
        }

        /// <summary>
        /// Occasionally leave a bin or a motorbike in an empty slot.
        ///
        /// Doc 01 §7: the ultrasonic reports occupied because something is
        /// physically there; the camera reports free because no vehicle mask is
        /// produced. Neither sensor is malfunctioning, and the disagreement
        /// belongs in the comparison chapter rather than being tuned away.
        /// </summary>
        private IEnumerator ObstacleLoop()
        {
            while (true)
            {
                yield return new WaitForSeconds(
                    _random.Range(config.obstacleIntervalMinS, config.obstacleIntervalMaxS));

                LotLayout.Slot? target = PickFreeSlot();
                if (target == null) continue;

                var slot = target.Value;
                _reserved.Add(slot.Code);

                GameObject obstacle = VehicleFactory.BuildObstacle($"Obstacle {slot.Code}", obstacleLayer);
                obstacle.transform.position = slot.Center;
                Debug.LogWarning(
                    $"[Traffic] obstacle placed in {slot.Code}: expect ultrasonic=occupied, camera=free.");

                yield return new WaitForSeconds(
                    _random.Range(config.obstacleDwellMinS, config.obstacleDwellMaxS));

                Destroy(obstacle);
                _reserved.Remove(slot.Code);
            }
        }

        /// <summary>
        /// The true state of every slot, which only the simulator knows.
        ///
        /// Obstacles count as occupied here because something really is in the
        /// space — the driver cannot park there. That is what makes the camera's
        /// "free" the error in that case and the ultrasonic's "occupied" correct,
        /// which is the opposite of what the raw accuracy numbers suggest and is
        /// worth a paragraph in the report.
        /// </summary>
        public string TrueState(string slotCode) =>
            _reserved.Contains(slotCode) && (_occupants.ContainsKey(slotCode) || IsObstructed(slotCode))
                ? Bridge.SlotState.Occupied
                : Bridge.SlotState.Free;

        private bool IsObstructed(string slotCode) =>
            GameObject.Find($"Obstacle {slotCode}") != null;
    }
}
