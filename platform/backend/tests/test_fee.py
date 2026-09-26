"""Fee calculation - doc 06 rule 9, spec 2026-09-09 section 5.

The tariff is a property of WHEN the stay happened, not only how long it lasted,
so these tests are written against wall-clock entry and exit times.
"""

from datetime import UTC, date, datetime, time, timedelta, timezone

import pytest
from sp_schemas import FeeMode, NightBasis, VehicleClass
from sp_schemas.api import FeePolicyIn

from app.models import FeePolicy
from app.models.base import LOT_TZ
from app.services.fee import compute_fee, overnight_fee_error, policy_row, same_day_max_fee

DAY = date(2026, 9, 10)


def at(t: time, day: date = DAY) -> datetime:
    """A LOT-local wall-clock instant: the tariff's boundaries (night rate,
    curfew, "crossed midnight") are Asia/Ho_Chi_Minh local times, so every
    "08:00" in the tables below has to mean 08:00 in Vietnam, not 08:00 UTC
    (review finding C1) - otherwise this whole suite would keep testing the
    wrong clock even after compute_fee itself is fixed to use it."""
    return datetime.combine(day, t, tzinfo=LOT_TZ)


@pytest.fixture
def moto() -> FeePolicy:
    return FeePolicy(
        id=1,
        name="Motorbike",
        vehicle_class=VehicleClass.MOTORBIKE,
        mode=FeeMode.FLAT,
        flat_fee=2_000,
        night_flat_fee=3_000,
        night_from=time(18, 0),
        night_basis=NightBasis.OVERLAP,
        curfew_at=time(21, 0),
        overtime_block_minutes=60,
        overtime_block_fee=10_000,
        overnight_fee=50_000,
        currency="VND",
        is_active=True,
    )


@pytest.fixture
def car() -> FeePolicy:
    return FeePolicy(
        id=2,
        name="Car (not charged yet)",
        vehicle_class=VehicleClass.CAR,
        mode=FeeMode.FLAT,
        flat_fee=0,
        currency="VND",
        is_active=True,
    )


@pytest.mark.parametrize(
    "entry_ts,exit_ts,expected,local_stay",
    [
        # Each entry_ts/exit_ts is a UTC-AWARE instant equal to (local wall-clock
        # time - 7h) - exactly the shape session_engine.finalise passes in
        # (ParkingSession.entry_ts/exit_ts, read back from a timestamptz column).
        # Built by hand, independent of the at() helper below, so this table does
        # not depend on compute_fee (or at()) already doing the local-zone
        # conversion correctly - that is the very thing under test. See
        # final-review.md lines 101-107 for the source table.
        (
            datetime(2026, 9, 9, 23, 50, tzinfo=UTC),
            datetime(2026, 9, 10, 0, 10, tzinfo=UTC),
            2_000,
            "06:50->07:10",
        ),
        (
            datetime(2026, 9, 10, 1, 0, tzinfo=UTC),
            datetime(2026, 9, 10, 11, 1, tzinfo=UTC),
            3_000,
            "08:00->18:01",
        ),
        (
            datetime(2026, 9, 10, 1, 0, tzinfo=UTC),
            datetime(2026, 9, 10, 14, 1, tzinfo=UTC),
            13_000,
            "08:00->21:01",
        ),
        (
            datetime(2026, 9, 10, 13, 0, tzinfo=UTC),
            datetime(2026, 9, 10, 16, 30, tzinfo=UTC),
            33_000,
            "20:00->23:30",
        ),
        (
            datetime(2026, 9, 10, 16, 0, tzinfo=UTC),
            datetime(2026, 9, 10, 18, 0, tzinfo=UTC),
            50_000,
            "23:00->01:00 next day",
        ),
    ],
)
def test_c1_tariff_uses_the_lot_zone_not_utc(moto, entry_ts, exit_ts, expected, local_stay):
    """Review finding C1: `compute_fee` must evaluate the tariff on the LOT's
    zone (Asia/Ho_Chi_Minh, UTC+7), not on the UTC clock. Before the fix, these
    five rows billed 50_000, 2_000, 2_000, 2_000 and 2_000 respectively - see
    this task's fix report for the actual (pre-fix) pytest failure output.
    """
    assert compute_fee(entry_ts, exit_ts, moto).fee == expected, local_stay


@pytest.mark.parametrize(
    "entry,exit_,expected,why",
    [
        (time(8, 0), time(11, 30), 2_000, "day rate"),
        (time(8, 0), time(17, 59), 2_000, "misses the night window"),
        (time(8, 0), time(18, 1), 3_000, "overlaps the night window by one minute"),
        (time(19, 0), time(20, 0), 3_000, "night, before the curfew"),
        (time(8, 0), time(20, 59), 3_000, "just inside the curfew"),
        (time(8, 0), time(21, 1), 13_000, "one started hour of overtime"),
        (time(8, 0), time(22, 0), 13_000, "still one started hour"),
        (time(20, 0), time(23, 30), 33_000, "three started hours"),
        (time(8, 0), time(23, 59), 33_000, "the most a same-day visit can cost"),
    ],
)
def test_same_day_table(moto, entry, exit_, expected, why):
    assert compute_fee(at(entry), at(exit_), moto).fee == expected, why


@pytest.mark.parametrize("days", [1, 3, 7])
def test_crossing_midnight_is_a_flat_fifty_thousand(moto, days):
    exit_ = at(time(8, 0), date(2026, 9, 10 + days))
    assert compute_fee(at(time(8, 0)), exit_, moto).fee == 50_000


def test_curfew_boundary_is_exact(moto):
    assert compute_fee(at(time(8, 0)), at(time(21, 0)), moto).fee == 3_000
    assert compute_fee(at(time(8, 0)), at(time(21, 0, 1)), moto).fee == 13_000


def test_midnight_boundary_is_exact(moto):
    assert compute_fee(at(time(8, 0)), at(time(23, 59, 59)), moto).fee == 33_000
    assert (
        compute_fee(at(time(8, 0)), at(time(0, 0), date(2026, 9, 11)), moto).fee
        == 50_000
    )


def test_fee_never_decreases_as_the_stay_grows(moto):
    """A property, not an example.

    If staying longer could ever cost less, a rider would be better off abandoning
    the bike overnight than collecting it at 23:00, and the tariff would work
    against the curfew it exists to enforce. This is why 50,000 must exceed the
    33,000 same-day maximum.
    """
    entry = at(time(6, 0))
    previous = 0
    for minute in range(6 * 60, 24 * 60):
        fee = compute_fee(entry, at(time(minute // 60 % 24, minute % 60)), moto).fee
        assert fee >= previous, f"fee fell to {fee} from {previous} at minute {minute}"
        previous = fee
    overnight = compute_fee(entry, at(time(6, 0), date(2026, 9, 11)), moto).fee
    assert overnight >= previous


def test_car_is_free_by_policy_not_by_accident(car):
    """fee == 0 means free by policy; fee is None would mean 'could not compute'.

    Without an explicit zero policy the revenue report cannot tell those apart.
    """
    result = compute_fee(at(time(8, 0)), at(time(23, 0)), car)
    assert result.fee == 0
    assert result.fee is not None


def test_negative_duration_is_not_a_refund(moto):
    """Clock skew between two nodes must never produce a negative fee."""
    assert compute_fee(at(time(12, 0)), at(time(11, 0)), moto).fee == 0


def test_mixed_awareness_is_rejected_not_guessed(moto):
    """A naive timestamp cannot be placed on a clock, and the tariff is decided by
    time of day. Guessing UTC would produce a plausible wrong fee silently."""
    naive = datetime.combine(DAY, time(8, 0))
    with pytest.raises(ValueError, match="entry_ts"):
        compute_fee(naive, at(time(23, 0)), moto)
    with pytest.raises(ValueError, match="exit_ts"):
        compute_fee(at(time(8, 0)), naive, moto)


def test_differing_offsets_agree_on_the_tier(moto):
    """Same two instants, expressed in two zones, must bill identically.

    Built from an explicit UTC instant rather than through `at()`: `at()` is
    itself anchored to LOT_TZ (+07:00, see above), so comparing an `at()` value
    against its own zone's offset would compare a thing to itself and prove
    nothing. UTC (+00:00) is a genuinely different offset from LOT_TZ, which is
    what makes this a real cross-offset check - replaces the pre-fix version of
    this test, which relied on `at()` producing UTC (review finding C1).
    """
    ict = timezone(timedelta(hours=7))
    entry_utc = datetime(2026, 9, 10, 1, 0, tzinfo=UTC)  # 08:00 ICT
    exit_utc = datetime(2026, 9, 10, 16, 0, tzinfo=UTC)  # 23:00 ICT
    assert (
        compute_fee(entry_utc, exit_utc, moto).fee
        == compute_fee(entry_utc.astimezone(ict), exit_utc.astimezone(ict), moto).fee
    )


def test_differing_offsets_agree_when_only_one_rendering_crosses_local_midnight(moto):
    """The instant crosses midnight in the lot's zone but a -08:00 rendering of
    the same instant falls on a single PST calendar day. The tariff must key
    off the same instant either way, not off whichever offset a caller
    happened to serialise the timestamp with - this is the mirror image of the
    ICT case above, where the local rendering crosses midnight and UTC does
    not.
    """
    pst = timezone(timedelta(hours=-8))
    entry = at(time(23, 30))
    exit_ = at(time(0, 30), date(2026, 9, 11))
    assert compute_fee(entry, exit_, moto).fee == 50_000
    assert (
        compute_fee(entry.astimezone(pst), exit_.astimezone(pst), moto).fee
        == 50_000
    )


# ---------------------------------------------------------------------------
# Plan 2b: NightBasis ENTRY and EXIT (a plan 1 follow-up), and the overnight
# guard (spec 2026-09-17 section 4.5)
# ---------------------------------------------------------------------------
def test_night_basis_entry_looks_only_at_the_arrival(moto):
    moto.night_basis = NightBasis.ENTRY
    assert compute_fee(at(time(8, 0)), at(time(18, 30)), moto).fee == 2_000
    assert compute_fee(at(time(18, 0)), at(time(18, 30)), moto).fee == 3_000


def test_night_basis_exit_looks_only_at_the_departure(moto):
    moto.night_basis = NightBasis.EXIT
    assert compute_fee(at(time(8, 0)), at(time(18, 0)), moto).fee == 2_000
    assert compute_fee(at(time(8, 0)), at(time(18, 1)), moto).fee == 3_000


def test_the_same_day_maximum_is_a_stay_until_just_before_midnight(moto):
    # The 3,000 night rate plus three started hours after 21:00 (spec 2026-09-09
    # section 5.1: 20:00 -> 23:30 is 33,000, and 23:59:59 adds no fourth hour).
    assert same_day_max_fee(moto) == 33_000


def test_an_overnight_fee_above_the_same_day_maximum_passes(moto):
    assert overnight_fee_error(moto) is None


def test_an_overnight_fee_at_or_below_the_same_day_maximum_is_refused(moto):
    moto.overnight_fee = 33_000
    assert overnight_fee_error(moto).startswith("overnight_fee: ")


def test_a_policy_without_an_overnight_fee_is_not_checked(car):
    assert overnight_fee_error(car) is None


@pytest.mark.parametrize("basis", [NightBasis.OVERLAP, NightBasis.EXIT, NightBasis.ENTRY])
def test_the_ceiling_counts_a_stay_that_leaves_as_a_cheaper_night_rate_starts(car, basis):
    """Spec 2026-09-26 section 3.2 (decision D4). Base 5,000, a night rate of
    3,000 from 18:00, no curfew. A stay that leaves at exactly 18:00 still pays
    the base, so a same-day stay can cost 5,000, and an overnight fee of 4,000
    would make leaving the vehicle overnight the cheaper choice. The old guard
    tried only 23:59:59, saw 3,000 under the OVERLAP and EXIT bases, and let it
    through. Under ENTRY an arrival before 18:00 pays the base at any exit, so
    that ceiling was already right."""
    car.flat_fee, car.night_flat_fee, car.night_from = 5_000, 3_000, time(18, 0)
    car.night_basis, car.overnight_fee = basis, 4_000
    assert same_day_max_fee(car) == 5_000
    assert overnight_fee_error(car).startswith("overnight_fee: must be more than 5000,")


def test_a_block_policy_is_stored_with_a_flat_fee_of_zero():
    """flat_fee is NOT NULL, and a block policy has none (2b follow-up T1)."""
    row = policy_row(FeePolicyIn(name="Hourly", mode=FeeMode.BLOCK))
    assert (row.mode, row.flat_fee, row.first_block_fee) == (FeeMode.BLOCK, 0, 10_000)


def test_a_flat_policy_keeps_its_fee_and_class():
    body = FeePolicyIn(
        name="Motorbike", vehicle_class=VehicleClass.MOTORBIKE, mode=FeeMode.FLAT, flat_fee=2_000
    )
    row = policy_row(body)
    assert (row.flat_fee, row.vehicle_class, row.id) == (2_000, VehicleClass.MOTORBIKE, None)
