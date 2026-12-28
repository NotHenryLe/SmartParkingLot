using System;
using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Sensors;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Spec 2026-12-28, single boxes in Unity; the rules are edge/ceiling_box/bridge's.</summary>
    public class CeilingBoxTests
    {
        private static readonly DateTime Epoch = new DateTime(2026, 12, 28, 0, 0, 0, DateTimeKind.Utc);
        private readonly HashSet<string> _silent = new HashSet<string>();
        private readonly Dictionary<int, Queue<float?>> _script = new Dictionary<int, Queue<float?>>();
        private RecordingBridge _bridge;

        [SetUp]
        public void Fresh()
        {
            _silent.Clear();
            _script.Clear();
            _bridge = new RecordingBridge();
        }

        /// <summary>The ten boxes of M1 over an empty floor, but for what _script holds for a box.</summary>
        private CeilingBoxes BoxesOfM1(SimConfig config = null) => new CeilingBoxes(
            "sonar-m1", LotData.SonarMounts.Where(m => m.NodeId == "sonar-m1"),
            box => _script.TryGetValue(box, out Queue<float?> echoes) && echoes.Count > 0 ? echoes.Dequeue() : 2.4f,
            _silent.Contains, config ?? new SimConfig(), _bridge, 0.0);

        private void Script(int box, params float?[] echoes) => _script[box] = new Queue<float?>(echoes);

        private static float?[] Times(int n, params float?[] echoes) =>
            Enumerable.Repeat(echoes, n).SelectMany(e => e).ToArray();

        private static void Run(ISonarSource boxes, double from, double to)
        {
            for (double t = from; t < to - 1e-9; t += 0.05) boxes.Tick(t, s => Epoch.AddSeconds(s));
        }

        private List<(string bay, string state, int mm, double at)> Said() => _bridge.Published
            .Select(m => (SensorReadings)m.Payload)
            .Select(m => (m.readings.Single().slot_id, m.readings.Single().raw_state, m.readings.Single().distance_mm,
                          (m.ts - Epoch).TotalSeconds)).ToList();

        [Test]
        public void The_turns_are_the_bridge_s_and_the_second_row_is_three_ahead()
        {
            CollectionAssert.AreEqual(new[] { 0, 1, 2, 3, 4, 3, 4, 5, 0, 1 }, Enumerable.Range(0, 10).Select(BoxTurns.TurnOf));
        }

        [Test]
        public void No_two_boxes_of_the_lot_closer_than_four_and_a_half_metres_share_a_turn()
        {
            SonarMount[] all = LotData.SonarMounts;
            Assert.AreEqual(60, all.Length);
            float nearest = (from a in all
                             from b in all
                             where a.BayCode != b.BayCode && BoxTurns.TurnOf(a.Index) == BoxTurns.TurnOf(b.Index)
                             select Vector3.Distance(a.Position, b.Position)).Min();
            Assert.GreaterOrEqual(nearest, 4.5f);
        }

        [Test]
        public void A_box_sends_five_pulses_in_its_own_turn_every_two_seconds()
        {
            List<SonarPing> due = new BoxTurns(10, new SimConfig(), 100.0).Due(104.0 - 1e-6);
            Assert.AreEqual(100, due.Count);
            List<SonarPing> fifth = due.Where(p => p.Sensor == 4).ToList();
            CollectionAssert.AreEqual(new[] { 0, 1, 2, 3, 4, 0, 1, 2, 3, 4 }, fifth.Select(p => p.Number));
            for (int k = 0; k < 10; k++)
                Assert.AreEqual(100.0 + 4 * 2.0 / 6 + k % 5 * 0.06 + k / 5 * 2.0, fifth[k].At, 1e-6);
            // A turn is over before the next one begins.
            Assert.Less(4 * 0.06, 2.0 / BoxTurns.Turns);
        }

        [Test]
        public void A_late_tick_fires_every_missed_pulse_once_in_order()
        {
            var turns = new BoxTurns(10, new SimConfig(), 100.0);
            List<SonarPing> due = turns.Due(100.5);
            CollectionAssert.IsOrdered(due.Select(p => p.At));
            Assert.AreEqual(16, due.Count, "turn 0: boxes 0 and 8, five each; turn 1: 1 and 9, three each");
            Assert.IsEmpty(turns.Due(100.5));
        }

        [Test]
        public void Two_votes_confirm_a_bay_and_the_message_carries_the_last_pulse_s_time()
        {
            CeilingBoxes boxes = BoxesOfM1();
            Run(boxes, 0.0, 2.0);
            Assert.IsEmpty(_bridge.Published, "one measurement confirms nothing");
            Run(boxes, 2.0, 4.0);
            List<(string bay, string state, int mm, double at)> said = Said();
            Assert.AreEqual(10, said.Count);
            Assert.IsTrue(said.All(s => s.state == SlotState.Free && s.mm == 2400));
            Assert.AreEqual("M1-01", said[0].bay);
            Assert.AreEqual(2.24, said[0].at, 1e-3);
            Assert.AreEqual(2.0 + 5 * 2.0 / 6 + 0.24, said.Single(s => s.bay == "M1-08").at, 1e-3, "index 7 has the last turn");
            Assert.IsTrue(_bridge.Published.All(m => m.Topic == "spl/v1/sensor/sonar-m1/readings" && m.Qos == 1));
            Assert.IsTrue(_bridge.Published.All(m => ((SensorReadings)m.Payload).sim == true));
        }

        [Test]
        public void The_vote_is_the_low_median_of_the_echoes_in_range_against_1900_mm()
        {
            Script(0, Times(2, 1.5f, 9.0f, 1.7f, null, 1.55f));
            Script(1, Times(2, 1.8f, 1.6f, null, 1.7f, 1.5f));
            Script(2, Times(2, 1.899f, 1.899f, 1.899f, 0.02f, 0.02f));
            Script(3, Times(2, 1.9f, 1.9f, 1.9f, 1.9f, 1.9f));
            Run(BoxesOfM1(), 0.0, 4.0);
            Dictionary<string, (string state, int mm)> said = Said().ToDictionary(s => s.bay, s => (s.state, s.mm));
            Assert.AreEqual((SlotState.Occupied, 1550), said["M1-01"]);
            Assert.AreEqual((SlotState.Occupied, 1600), said["M1-02"]);
            Assert.AreEqual((SlotState.Occupied, 1899), said["M1-03"]);
            Assert.AreEqual((SlotState.Free, 1900), said["M1-04"]);
        }

        [Test]
        public void Fewer_than_three_echoes_say_unknown_and_only_three_times_in_a_row_count()
        {
            CeilingBoxes boxes = BoxesOfM1();
            Run(boxes, 0.0, 4.0);
            _bridge.Published.Clear();
            Script(0, Times(2, 2.4f, 2.4f, null, null, null));
            Run(boxes, 4.0, 10.0);
            Assert.IsEmpty(_bridge.Published, "two of three are not enough");
            Script(0, Times(3, 2.4f, 2.4f, null, null, null));
            Run(boxes, 10.0, 16.0);
            (string bay, string state, int mm, double at) only = Said().Single();
            Assert.AreEqual(("M1-01", SlotState.Unknown, 0), (only.bay, only.state, only.mm));
        }

        [Test]
        public void A_change_goes_out_at_once_and_a_state_that_stays_after_the_keep_alive()
        {
            CeilingBoxes boxes = BoxesOfM1(new SimConfig { keepAliveS = 19f });
            Run(boxes, 0.0, 6.0);
            Script(0, Times(20, 1.3f, 1.3f, 1.3f, 1.3f, 1.3f));
            Run(boxes, 6.0, 22.0);
            CollectionAssert.AreEqual(new[] { SlotState.Free, SlotState.Occupied },
                                      Said().Where(s => s.bay == "M1-01").Select(s => s.state));
            Assert.AreEqual(8.24, Said().Last().at, 1e-3, "the second measurement that differs");
            Assert.AreEqual(11, _bridge.Published.Count);
            Run(boxes, 22.0, 24.0);
            Assert.AreEqual(20, _bridge.Published.Count, "nine bays again, 20 s after their first message");
        }

        [Test]
        public void A_silent_box_takes_its_own_bay_and_no_other()
        {
            CeilingBoxes boxes = BoxesOfM1();
            Run(boxes, 0.0, 6.0);
            _bridge.Published.Clear();
            _silent.Add("M1-03");
            Run(boxes, 6.0, 14.8);
            Assert.IsEmpty(_bridge.Published, "its last measurement was at 4.91 s, ten seconds are not over");
            Run(boxes, 14.8, 60.0);
            (string bay, string state, int mm, double at) lost = Said().Single();
            Assert.AreEqual(("M1-03", SlotState.Unknown, 0), (lost.bay, lost.state, lost.mm));
            Assert.AreEqual(4.0 + 2 * 2.0 / 6 + 0.24 + 10.0, lost.at, 0.06);
            for (int box = 0; box < 10; box++)
                Assert.AreEqual(box == 2 ? SlotState.Unknown : SlotState.Free, boxes.StateOf(box));
        }

        [Test]
        public void A_box_that_stays_silent_repeats_unknown_and_one_that_returns_needs_two_votes()
        {
            CeilingBoxes boxes = BoxesOfM1();
            Run(boxes, 0.0, 6.0);
            _silent.Add("M1-03");
            Run(boxes, 6.0, 80.0);
            List<(string bay, string state, int mm, double at)> said = Said().Where(s => s.bay == "M1-03").ToList();
            CollectionAssert.AreEqual(new[] { SlotState.Free, SlotState.Unknown, SlotState.Unknown }, said.Select(s => s.state));
            Assert.AreEqual(60.0, said[2].at - said[1].at, 0.06);
            _silent.Clear();
            Run(boxes, 80.0, 84.0);
            (string bay, string state, int mm, double at) back = Said().Last(s => s.bay == "M1-03");
            Assert.AreEqual((SlotState.Free, 2400), (back.state, back.mm));
            Assert.AreEqual(82.0 + 2 * 2.0 / 6 + 0.24, back.at, 1e-3);
        }

        [Test]
        public void A_box_that_was_never_heard_is_unknown_after_ten_seconds()
        {
            _silent.Add("M1-10");
            Run(BoxesOfM1(), 0.0, 12.0);
            (string bay, string state, int mm, double at) never = Said().Single(s => s.bay == "M1-10");
            Assert.AreEqual(SlotState.Unknown, never.state);
            Assert.AreEqual(10.0, never.at, 0.06);
        }

        [Test]
        public void A_box_lost_or_back_in_the_middle_of_its_pulses_gives_no_vote_for_them()
        {
            // Box 0 has the first turn. It is lost at its fourth pulse, is back at the third of
            // the next turn. The three echoes it still hears would do for a vote, but half a
            // measurement is none: the first two whole ones are those at 4 and 6 s.
            CeilingBoxes boxes = BoxesOfM1();
            Run(boxes, 0.0, 0.15);
            _silent.Add("M1-01");
            Run(boxes, 0.15, 2.1);
            _silent.Clear();
            Run(boxes, 2.1, 6.2);
            Assert.IsFalse(Said().Any(s => s.bay == "M1-01"));
            Run(boxes, 6.2, 6.4);
            Assert.AreEqual(6.24, Said().Single(s => s.bay == "M1-01").at, 1e-3);
        }

        [Test]
        public void Single_boxes_are_silent_for_the_share_of_the_time_that_the_setting_says()
        {
            var config = new SimConfig();
            Assert.AreEqual(1f / 70f, config.boxSilentShare, 1e-6f);
            string[] bays = LotData.Bays.Select(b => b.Code).ToArray();
            var silences = new BoxSilences(bays, config, new SimRandom(1));
            silences.Start(0.0);
            long silent = 0;
            int most = 0, seconds = 40000;
            var hit = new HashSet<string>();
            for (int t = 0; t < seconds; t++)
            {
                silences.Update(t);
                List<string> now = bays.Where(silences.IsSilent).ToList();
                silent += now.Count;
                most = Math.Max(most, now.Count);
                hit.UnionWith(now);
            }
            Assert.AreEqual(1.0 / 70, (double)silent / (60L * seconds), 0.15 / 70);
            Assert.AreEqual(60, hit.Count, "every box now and then");
            Assert.Less(most, 10, "one by one, not a finger at a time");
        }

        [Test]
        public void A_share_of_nothing_is_never_silent_and_a_share_of_everything_is_refused()
        {
            var silences = new BoxSilences(new[] { "M1-01" }, new SimConfig { boxSilentShare = 0f }, new SimRandom(1));
            silences.Start(0.0);
            silences.Update(1e9);
            Assert.IsFalse(silences.IsSilent("M1-01"));
            Assert.Throws<ArgumentOutOfRangeException>(
                () => new BoxSilences(new[] { "M1-01" }, new SimConfig { boxSilentShare = 1f }, new SimRandom(1)));
        }
    }
}
