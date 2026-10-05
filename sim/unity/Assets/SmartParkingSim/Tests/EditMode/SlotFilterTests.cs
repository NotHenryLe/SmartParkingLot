using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Sensors;

namespace SmartParkingSim.Tests
{
    /// <summary>
    /// FR-5.4's 2-of-3 confirmation and the 0.45 / 0.25 dead band, and doc 04
    /// section 4.5's 1.90 m threshold. One filter serves both sources.
    /// </summary>
    public class SlotFilterTests
    {
        private const string O = SlotState.Occupied;
        private const string F = SlotState.Free;
        private const string Hold = SlotFilter.HoldCandidate;

        private static string[] Run(params string[] candidates)
        {
            var filter = new SlotFilter(2, 3);
            var states = new string[candidates.Length];
            for (int i = 0; i < candidates.Length; i++)
            {
                filter.Offer(candidates[i]);
                states[i] = filter.State;
            }
            return states;
        }

        [Test]
        public void It_starts_unknown_and_confirms_on_the_second_agreeing_sweep()
        {
            CollectionAssert.AreEqual(new[] { SlotState.Unknown, O }, Run(O, O));
        }

        [Test]
        public void Two_of_the_last_three_confirm_even_with_one_disagreement_between()
        {
            CollectionAssert.AreEqual(new[] { SlotState.Unknown, SlotState.Unknown, O }, Run(O, F, O));
        }

        [Test]
        public void One_contrary_reading_does_not_flip_a_confirmed_state()
        {
            CollectionAssert.AreEqual(new[] { SlotState.Unknown, F, F, F }, Run(F, F, O, F));
        }

        [Test]
        public void A_hold_neither_confirms_nor_contradicts()
        {
            CollectionAssert.AreEqual(
                new[] { SlotState.Unknown, SlotState.Unknown, SlotState.Unknown, O },
                Run(O, Hold, Hold, O));
        }

        [Test]
        public void Forcing_unknown_clears_the_window()
        {
            var filter = new SlotFilter(2, 3);
            filter.Offer(O);
            filter.Offer(O);
            Assert.IsTrue(filter.ForceUnknown());
            Assert.AreEqual(SlotState.Unknown, filter.State);
            Assert.IsFalse(filter.Offer(O));
            Assert.IsTrue(filter.Offer(O));
        }

        [TestCase(0.45f, O)]
        [TestCase(0.44f, Hold)]
        [TestCase(0.26f, Hold)]
        [TestCase(0.25f, F)]
        public void The_fill_ratio_dead_band(float fill, string expected)
        {
            Assert.AreEqual(expected, SlotFilter.CandidateFromFillRatio(fill, 0.45f, 0.25f));
        }

        [Test]
        public void Occupied_below_1_90_m_free_from_1_90_m_and_no_echo_holds()
        {
            Assert.AreEqual(O, SlotFilter.CandidateFromDistance(1.85f, 2.4f, 0.5f, 0.5f));
            Assert.AreEqual(F, SlotFilter.CandidateFromDistance(1.95f, 2.4f, 0.5f, 0.5f));
            Assert.AreEqual(Hold, SlotFilter.CandidateFromDistance(1.95f, 2.4f, 0.5f, 0.4f),
                "a larger free margin opens a hold band");
            Assert.AreEqual(Hold, SlotFilter.CandidateFromDistance(null, 2.4f, 0.5f, 0.5f));
        }
    }
}
