using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Vehicles;

namespace SmartParkingSim.Tests
{
    /// <summary>
    /// The journey state machine, mirroring platform/backend/tests/test_mock_journeys.py
    /// where the two agree. Time is explicit: every call takes the "now" the test chooses.
    /// </summary>
    public class TrafficTests
    {
        private static SimConfig Plain() => new SimConfig
        {
            fleetShare = 0f, entryReadFailure = 0f, tagOnOtherVehicle = 0f, exitPlateMismatch = 0f,
            swappedVehicle = 0f, copiedPlate = 0f,
        };

        private static Traffic NewTraffic(SimConfig config = null, IEnumerable<FleetVehicle> fleet = null) =>
            new Traffic(
                LotData.Bays.Where(b => b.Code == "M1-01" || b.Code == "M1-02" || b.Code == "C1-1"),
                fleet ?? new FleetVehicle[0], config ?? Plain(), new SimRandom(5));

        /// <summary>Through the entry with session 42 and into its bay; parked at 30 s.</summary>
        private static Journey Admit(Traffic traffic, string vehicleClass)
        {
            Journey journey = traffic.Arrive(vehicleClass, 0.0);
            traffic.AtBarrier(journey, 0.0);
            traffic.Tick(8.0);
            traffic.OnCommand(journey.EntryGate, GateAction.Open, 42, 15, "entry", 9.0);
            traffic.ClearedBarrier(journey, 11.0);
            traffic.Parked(journey, 30.0);
            return journey;
        }

        /// <summary>Out of its bay, through the exit capture and the card tap; returns the tap time.</summary>
        private static double ToExitWait(Traffic traffic, Journey journey)
        {
            double leave = journey.Due;
            traffic.Tick(leave);
            traffic.ReachedExit(journey, leave + 20.0);
            traffic.AtBarrier(journey, leave + 21.0);
            traffic.Tick(leave + 26.0);
            Assert.AreEqual(Phase.ExitWait, journey.Phase);
            return leave + 26.0;
        }

        [Test]
        public void A_vehicle_is_captured_taps_waits_for_open_and_parks()
        {
            Traffic traffic = NewTraffic();
            Journey journey = traffic.Arrive("motorbike", 0.0);
            Assert.AreEqual(Phase.EntryQueue, journey.Phase);
            var capture = (CaptureAction)traffic.AtBarrier(journey, 1.0).Single();
            Assert.AreEqual("gate-moto-in", capture.GateId);
            Assert.AreEqual(Direction.Entry, capture.Direction);
            Assert.AreEqual(journey.EntryPlate, capture.Plate);
            var tap = (CardTapAction)traffic.Tick(9.0).Single();
            Assert.AreEqual(journey.CardUid, tap.CardUid);
            Assert.IsNull(tap.SessionId);
            var open = (BarrierAction)traffic.OnCommand("gate-moto-in", GateAction.Open, 42, 15, "entry", 10.0).Single();
            Assert.IsTrue(open.IsOpen);
            Assert.AreEqual(Phase.EntryPassing, journey.Phase);
            Assert.AreEqual(42, journey.SessionId);
            var close = (BarrierAction)traffic.ClearedBarrier(journey, 12.0).Single();
            Assert.IsFalse(close.IsOpen);
            Assert.AreEqual("passed_through", close.Reason);
            traffic.Parked(journey, 30.0);
            Assert.AreEqual(Phase.Parked, journey.Phase);
            Assert.IsTrue(journey.Bay.Occupied);
            Assert.IsFalse(journey.Bay.Reserved);
        }

        [Test]
        public void No_open_within_ten_seconds_turns_the_vehicle_away_and_rests_its_card()
        {
            Traffic traffic = NewTraffic();
            Journey journey = traffic.Arrive("motorbike", 0.0);
            traffic.AtBarrier(journey, 0.0);
            traffic.Tick(8.0);
            traffic.Tick(17.9);
            Assert.AreEqual(Phase.EntryWait, journey.Phase);
            traffic.Tick(18.0);
            Assert.AreEqual(Phase.Done, journey.Phase);
            Assert.AreEqual(Outcome.TurnedAway, journey.Outcome);
            Assert.IsFalse(journey.Bay.Reserved);
            Assert.AreEqual("SIMU0002", traffic.GuestCards.Take(19.0), "SIMU0001 rests");
        }

        [Test]
        public void One_vehicle_at_a_time_at_each_barrier()
        {
            Traffic traffic = NewTraffic();
            Journey first = traffic.Arrive("motorbike", 0.0);
            Journey second = traffic.Arrive("motorbike", 0.0);
            Assert.IsEmpty(traffic.AtBarrier(second, 1.0));
            Assert.AreEqual(Phase.EntryQueue, second.Phase);
            Assert.IsNotEmpty(traffic.AtBarrier(first, 1.0));
        }

        [Test]
        public void A_full_class_still_sends_its_vehicle_to_the_gate_with_no_bay()
        {
            Traffic traffic = NewTraffic();
            Journey first = traffic.Arrive("car", 0.0);
            Journey second = traffic.Arrive("car", 0.0);
            Assert.AreEqual("C1-1", first.Bay.Code);
            Assert.IsNull(second.Bay);
            Assert.AreEqual(Phase.EntryQueue, second.Phase);
        }

        [Test]
        public void An_admitted_vehicle_with_no_bay_goes_straight_to_the_exit_queue()
        {
            Traffic traffic = NewTraffic();
            traffic.Bays.Single(b => b.Code == "C1-1").Occupied = true;
            Journey journey = traffic.Arrive("car", 0.0);
            Assert.IsNull(journey.Bay);
            traffic.AtBarrier(journey, 0.0);
            traffic.Tick(8.0);
            traffic.OnCommand("gate-car-in", GateAction.Open, 7, 15, "entry", 9.0);
            traffic.ClearedBarrier(journey, 10.0);
            Assert.AreEqual(Phase.DrivingIn, journey.Phase);
            traffic.ReachedExit(journey, 40.0);
            Assert.AreEqual(Phase.ExitQueue, journey.Phase);
            Assert.AreSame(journey, traffic.QueueAt("gate-car-out")[0]);
        }

        [Test]
        public void An_open_for_its_session_lets_it_out_and_frees_its_card()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            double tapped = ToExitWait(traffic, journey);
            traffic.OnCommand("gate-moto-out", GateAction.Open, 42, 15, "exit", tapped + 1.0);
            Assert.AreEqual(Phase.ExitPassing, journey.Phase);
            traffic.ClearedBarrier(journey, tapped + 3.0);
            Assert.AreEqual(Outcome.Left, journey.Outcome);
            Assert.AreEqual("SIMU0001", traffic.GuestCards.Take(tapped + 4.0), "freed at once");
        }

        [Test]
        public void An_open_for_another_session_leaves_it_waiting()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            double tapped = ToExitWait(traffic, journey);
            traffic.OnCommand("gate-moto-out", GateAction.Open, 99, 15, "exit", tapped + 1.0);
            Assert.AreEqual(Phase.ExitWait, journey.Phase);
        }

        [Test]
        public void A_manual_open_releases_a_held_vehicle_and_rests_its_card()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            double tapped = ToExitWait(traffic, journey);
            traffic.OnCommand("gate-moto-out", GateAction.Open, null, 15, "manual: release", tapped + 1.0);
            Assert.IsTrue(journey.ReleasedManually);
            traffic.ClearedBarrier(journey, tapped + 3.0);
            Assert.AreEqual(Outcome.Left, journey.Outcome);
            Assert.AreEqual("SIMU0002", traffic.GuestCards.Take(tapped + 4.0), "its session is still open");
        }

        [Test]
        public void A_held_vehicle_is_removed_after_three_minutes_and_rests_its_card()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            double tapped = ToExitWait(traffic, journey);
            traffic.Tick(tapped + LotData.Mix.ExitHoldTimeoutS - 0.1);
            Assert.AreEqual(Phase.ExitWait, journey.Phase);
            traffic.Tick(tapped + LotData.Mix.ExitHoldTimeoutS);
            Assert.AreEqual(Outcome.HoldExpired, journey.Outcome);
            Assert.IsEmpty(traffic.QueueAt("gate-moto-out"));
            Assert.AreEqual("SIMU0002", traffic.GuestCards.Take(tapped + 200.0));
        }

        [Test]
        public void HeldExitRequestsReleaseInWindow()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            double tapped = ToExitWait(traffic, journey);
            Assert.IsNotNull(journey.ReleaseDue);
            double wait = journey.ReleaseDue.Value - tapped;
            Assert.GreaterOrEqual(wait, LotData.Mix.GuardReleaseMinS);
            Assert.LessOrEqual(wait, LotData.Mix.GuardReleaseMaxS);
            Assert.IsEmpty(traffic.Tick(journey.ReleaseDue.Value - 0.1).OfType<ReleaseRequestAction>());
            var request = traffic.Tick(journey.ReleaseDue.Value).OfType<ReleaseRequestAction>().Single();
            Assert.AreEqual("gate-moto-out", request.GateId);
            Assert.AreEqual(journey.CardUid, request.CardUid);
            Assert.IsNull(journey.ReleaseDue, "asked once");
            Assert.IsEmpty(traffic.Tick(tapped + LotData.Mix.GuardReleaseMaxS + 1.0).OfType<ReleaseRequestAction>());
            Assert.AreEqual(Phase.ExitWait, journey.Phase);
        }

        [Test]
        public void ReleasedExitFinishesAsLeft()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            ToExitWait(traffic, journey);
            double due = journey.ReleaseDue.Value;
            traffic.Tick(due);
            // The backend's release arrives as an OPEN naming the session, after the request.
            traffic.OnCommand("gate-moto-out", GateAction.Open, 42, 15, "exit", due + 1.0);
            Assert.AreEqual(Phase.ExitPassing, journey.Phase);
            traffic.ClearedBarrier(journey, due + 3.0);
            Assert.AreEqual(Outcome.Left, journey.Outcome);
            Assert.AreEqual("SIMU0001", traffic.GuestCards.Take(due + 4.0), "freed at once");
        }

        [Test]
        public void UnreleasedHoldExpiresAt180()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            double tapped = ToExitWait(traffic, journey);
            Assert.AreEqual(1, traffic.Tick(tapped + LotData.Mix.GuardReleaseMaxS).OfType<ReleaseRequestAction>().Count());
            Assert.AreEqual(Phase.ExitWait, journey.Phase, "a failed request leaves the vehicle held");
            traffic.Tick(tapped + LotData.Mix.ExitHoldTimeoutS - 0.1);
            Assert.AreEqual(Phase.ExitWait, journey.Phase);
            traffic.Tick(tapped + LotData.Mix.ExitHoldTimeoutS);
            Assert.AreEqual(Outcome.HoldExpired, journey.Outcome);
        }

        [Test]
        public void The_barrier_closes_on_auto_close_and_a_pass_through_cancels_it()
        {
            Traffic traffic = NewTraffic();
            traffic.OnCommand("gate-car-in", GateAction.Open, null, 15, "manual: test", 0.0);
            var auto = (BarrierAction)traffic.Tick(15.0).Single();
            Assert.AreEqual("auto_close", auto.Reason);
            Journey journey = traffic.Arrive("car", 20.0);
            traffic.AtBarrier(journey, 20.0);
            traffic.Tick(28.0);
            traffic.OnCommand("gate-car-in", GateAction.Open, 5, 15, "entry", 29.0);
            traffic.ClearedBarrier(journey, 31.0);
            Assert.IsEmpty(traffic.Tick(60.0).OfType<BarrierAction>());
        }

        [Test]
        public void A_command_for_a_gate_that_is_not_a_lane_is_ignored()
        {
            Assert.IsEmpty(NewTraffic().OnCommand("zone-m-1", GateAction.Open, null, 15, "x", 0.0));
        }

        [Test]
        public void A_tag_on_another_vehicle_keeps_the_tag_with_another_plate()
        {
            FleetVehicle member = LotData.Fleet.First(v => v.VehicleClass == "motorbike");
            var config = new SimConfig
            {
                fleetShare = 1f, tagOnOtherVehicle = 1f, entryReadFailure = 0f, exitPlateMismatch = 0f,
                swappedVehicle = 0f, copiedPlate = 0f,
            };
            Journey journey = NewTraffic(config, new[] { member }).Arrive("motorbike", 0.0);
            Assert.AreEqual(member.TagUid, journey.CardUid);
            Assert.IsTrue(journey.FleetTag);
            Assert.AreNotEqual(member.PlateNorm, journey.EntryPlate);
            Assert.AreEqual(journey.EntryPlate, journey.ExitPlate, "it leaves on the plate it came in with");
        }

        [Test]
        public void A_failed_read_and_an_exit_mismatch_change_only_what_the_cameras_see()
        {
            var config = new SimConfig
            {
                fleetShare = 0f, tagOnOtherVehicle = 0f, entryReadFailure = 1f, exitPlateMismatch = 1f,
                swappedVehicle = 0f, copiedPlate = 0f,
            };
            Traffic traffic = NewTraffic(config);
            Journey journey = traffic.Arrive("motorbike", 0.0);
            Assert.IsNull(journey.EntryPlate);
            Assert.IsNotNull(journey.ExitPlate);
            var capture = (CaptureAction)traffic.AtBarrier(journey, 0.0).Single();
            Assert.IsNull(capture.Plate);
        }

        private static Traffic RoomyTraffic(SimConfig config, params FleetVehicle[] fleet) =>
            new Traffic(LotData.Bays.Where(b => b.ZoneId == 1 || b.Code == "C1-1"), fleet, config, new SimRandom(5));

        // sp_schemas.enums, `other` left out: what a swapped vehicle may be seen as.
        private static readonly string[] CarTypes =
            { "sedan", "suv_crossover", "hatchback", "pickup", "van_minibus", "truck" };
        private static readonly string[] MotorbikeTypes =
            { "scooter", "underbone", "manual_moto", "big_bike", "electric_moto" };
        private static readonly string[] Colours =
            { "white", "black", "silver", "grey", "red", "blue", "green", "yellow", "orange", "brown_beige" };

        private static bool Compatible(string a, string b) =>
            a == b || LotData.CompatibleColours.Any(p => (p.A == a && p.B == b) || (p.A == b && p.B == a));

        [Test]
        public void A_swapped_vehicle_keeps_its_plate_and_changes_its_look()
        {
            SimConfig config = Plain();
            config.swappedVehicle = 1f;
            // A registered motorbike, so the type its exit must differ from is known.
            var member = new FleetVehicle("REG0001", "59F123456", "motorbike", "scooter", "red");
            config.fleetShare = 1f;
            Traffic traffic = NewTraffic(config, new[] { member });
            Journey journey = traffic.Arrive("motorbike", 0.0);
            var entry = (CaptureAction)traffic.AtBarrier(journey, 0.0).Single();
            traffic.Tick(8.0);
            traffic.OnCommand(journey.EntryGate, GateAction.Open, 42, 15, "entry", 9.0);
            traffic.ClearedBarrier(journey, 11.0);
            traffic.Parked(journey, 30.0);
            double leave = journey.Due;
            traffic.Tick(leave);
            traffic.ReachedExit(journey, leave + 20.0);
            var exit = (CaptureAction)traffic.AtBarrier(journey, leave + 21.0).Single();
            Assert.AreEqual(("59F123456", "scooter", "red"), (entry.Plate, entry.VehicleType, entry.ColorName));
            Assert.AreEqual(entry.Plate, exit.Plate);
            Assert.AreNotEqual("scooter", exit.VehicleType);
            CollectionAssert.Contains(MotorbikeTypes, exit.VehicleType);
            Assert.IsFalse(Compatible("red", exit.ColorName), exit.ColorName);
            // The vehicle on screen does not change.
            Assert.AreEqual(("scooter", "red"), (journey.VehicleType, journey.ColorName));
        }

        [Test]
        public void Other_look_always_differs_on_both()
        {
            var rng = new SimRandom(1);
            var classes = new[] { ("car", CarTypes), ("motorbike", MotorbikeTypes) };
            foreach ((string vehicleClass, string[] types) in classes)
            foreach (string type in types.Append("other"))
            foreach (string colour in Colours.Append("other"))
            for (int i = 0; i < 10; i++)
            {
                (string otherType, string otherColour) = Draws.OtherLook(vehicleClass, type, colour, rng);
                Assert.AreNotEqual(type, otherType);
                CollectionAssert.Contains(types, otherType);
                Assert.AreNotEqual("other", otherColour);
                Assert.IsFalse(Compatible(colour, otherColour), $"{colour} and {otherColour}");
            }
        }

        [TestCase("mismatch")]
        [TestCase("unread")]
        [TestCase("other")]
        public void A_trip_shows_at_most_one_scenario(string why)
        {
            SimConfig config = Plain();
            config.swappedVehicle = 1f;
            config.fleetShare = 1f;
            if (why == "mismatch") config.exitPlateMismatch = 1f;
            if (why == "unread") config.entryReadFailure = 1f;
            var member = new FleetVehicle("REG0001", "59F123456", "motorbike",
                why == "other" ? "other" : "scooter", "red");
            Journey journey = NewTraffic(config, new[] { member }).Arrive("motorbike", 0.0);
            Assert.AreEqual((journey.VehicleType, journey.ColorName), (journey.ExitType, journey.ExitColour));
        }

        [Test]
        public void A_copied_plate_comes_from_a_parked_vehicle_of_the_class()
        {
            SimConfig config = Plain();
            config.fleetShare = 1f;
            // A truck is never drawn for a guest, so a copy showing one would be wearing the original's look.
            var member = new FleetVehicle("REG0001", "51K12345", "car", "truck", "red");
            var other = new FleetVehicle("REG0002", "51K99999", "car", "sedan", "blue");
            Traffic traffic = new Traffic(LotData.Bays.Where(b => b.Code == "C1-1" || b.Code == "C1-2"),
                new[] { member }, config, new SimRandom(5));
            Journey original = Admit(traffic, "car");
            original.Due = LotData.Mix.CopySourceStaysS;
            // None of the other scenarios may touch the copy, and it is never on a tag.
            config.copiedPlate = 1f;
            config.entryReadFailure = 1f;
            config.exitPlateMismatch = 1f;
            config.swappedVehicle = 1f;
            Journey copy = traffic.Arrive("car", 0.0);
            Assert.AreEqual(("51K12345", "51K12345"), (copy.EntryPlate, copy.ExitPlate));
            Assert.AreEqual(("SIMU0001", false, true), (copy.CardUid, copy.FleetTag, copy.CopiedPlate));
            Assert.AreNotEqual("truck", copy.VehicleType);
            Assert.AreEqual((copy.VehicleType, copy.ColorName), (copy.ExitType, copy.ExitColour));
            Assert.IsNotNull(copy.Bay);
        }

        [Test]
        public void A_plate_already_copied_is_not_copied_again()
        {
            SimConfig config = Plain();
            Traffic traffic = RoomyTraffic(config);
            Journey original = Admit(traffic, "motorbike");
            config.copiedPlate = 1f;
            Journey copy = Admit(traffic, "motorbike");
            Assert.AreEqual(original.EntryPlate, copy.EntryPlate);
            Assert.AreNotEqual(original.EntryPlate, traffic.Arrive("motorbike", 0.0).EntryPlate);
            // The original leaves; the copy still in the lot is not copied in its turn.
            traffic.Journeys.Remove(original);
            Assert.AreNotEqual(copy.EntryPlate, traffic.Arrive("motorbike", 0.0).EntryPlate);
        }

        [TestCase("exitPlateMismatch")]
        [TestCase("swappedVehicle")]
        public void A_vehicle_with_a_scenario_of_its_own_is_not_copied(string scenario)
        {
            SimConfig config = Plain();
            Traffic traffic = RoomyTraffic(config);
            if (scenario == "swappedVehicle") config.swappedVehicle = 1f;
            else config.exitPlateMismatch = 1f;
            Journey original = Admit(traffic, "motorbike");
            config.swappedVehicle = config.exitPlateMismatch = 0f;
            config.copiedPlate = 1f;
            Journey journey = traffic.Arrive("motorbike", 0.0);
            Assert.IsFalse(journey.CopiedPlate);
            Assert.AreNotEqual(original.EntryPlate, journey.EntryPlate);
        }

        [Test]
        public void The_vehicle_to_copy_is_chosen_at_random()
        {
            SimConfig config = Plain();
            Traffic traffic = RoomyTraffic(config);
            var sources = new[] { Admit(traffic, "motorbike"), Admit(traffic, "motorbike") };
            config.copiedPlate = 1f;
            var chosen = new HashSet<string>();
            for (int i = 0; i < 50; i++)
            {
                Journey copy = traffic.Arrive("motorbike", 0.0);
                chosen.Add(copy.EntryPlate);
                // Taken out again, so that its plate can be copied once more.
                traffic.Journeys.Remove(copy);
                if (copy.Bay != null) copy.Bay.Reserved = false;
            }
            CollectionAssert.AreEquivalent(sources.Select(s => s.EntryPlate), chosen);
        }

        [TestCase("empty")]
        [TestCase("cars only")]
        [TestCase("unread")]
        [TestCase("leaving")]
        public void With_nothing_to_copy_the_vehicle_is_ordinary(string lot)
        {
            SimConfig config = Plain();
            Traffic traffic = NewTraffic(config);
            if (lot == "cars only") Admit(traffic, "car");
            else if (lot == "unread") Admit(traffic, "motorbike").EntryPlate = null;
            else if (lot == "leaving") Admit(traffic, "motorbike").Due = LotData.Mix.CopySourceStaysS - 1.0;
            List<string> before = traffic.Journeys.Select(j => j.EntryPlate).ToList();
            config.copiedPlate = 1f;
            config.exitPlateMismatch = 1f;
            Journey journey = traffic.Arrive("motorbike", 0.0);
            Assert.IsFalse(journey.CopiedPlate);
            Assert.IsNotNull(journey.EntryPlate);
            CollectionAssert.DoesNotContain(before, journey.EntryPlate);
            // Ordinary, so the other scenarios still apply to it.
            Assert.AreNotEqual(journey.EntryPlate, journey.ExitPlate);
        }

        [Test]
        public void Guest_cards_are_unitys_own_the_lowest_free_first_and_rest_for_three_hours()
        {
            var cards = new GuestCards(LotData.Mix.GuestCardCount, LotData.Mix.CardRestS);
            Assert.AreEqual(300, cards.Uids.Count);
            Assert.AreEqual("SIMU0300", cards.Uids[299]);
            Assert.AreEqual("SIMU0001", cards.Take(0.0));
            Assert.AreEqual("SIMU0002", cards.Take(0.0));
            cards.Rest("SIMU0001", 0.0);
            cards.Release("SIMU0002");
            Assert.AreEqual("SIMU0002", cards.Take(1.0));
            Assert.AreEqual("SIMU0003", cards.Take(1.0));
            Assert.AreEqual("SIMU0001", cards.Take(LotData.Mix.CardRestS));
        }
    }
}
