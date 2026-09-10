"""Fee calculation - doc 06 rule 9, spec 2026-09-09 section 5.

The tariff is a property of WHEN the stay happened, not only how long it lasted,
so these tests are written against wall-clock entry and exit times.
"""

from datetime import date, datetime, time, timedelta, timezone

import pytest

from app.models import FeePolicy
from app.services.fee import compute_fee
from sp_schemas import FeeMode, NightBasis, VehicleClass

DAY = date(2026, 9, 10)


def at(t: time, day: date = DAY) -> datetime:
    return datetime.combine(day, t, tzinfo=timezone.utc)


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
    """Same two instants, expressed in two zones, must bill identically."""
    ict = timezone(timedelta(hours=7))
    entry_utc = at(time(8, 0))
    exit_utc = at(time(23, 0))
    assert (
        compute_fee(entry_utc, exit_utc, moto).fee
        == compute_fee(entry_utc.astimezone(ict), exit_utc.astimezone(ict), moto).fee
    )


def test_differing_offsets_agree_when_only_one_rendering_crosses_local_midnight(moto):
    """The instant crosses midnight in UTC but a -08:00 rendering of the same
    instant falls on a single local calendar day. The tariff must key off the
    same UTC boundary either way, not off whichever offset a caller happened to
    serialise the timestamp with - this is the mirror image of the ICT case
    above, where the local rendering crosses midnight and UTC does not.
    """
    pst = timezone(timedelta(hours=-8))
    entry_utc = at(time(23, 30))
    exit_utc = at(time(0, 30), date(2026, 9, 11))
    assert compute_fee(entry_utc, exit_utc, moto).fee == 50_000
    assert (
        compute_fee(entry_utc.astimezone(pst), exit_utc.astimezone(pst), moto).fee
        == 50_000
    )
