"""Fee calculation - doc 06 rule 9 ("tests that matter").

Table-driven against the default policy created by migration 0001: 15 minutes
free, then 10 000 VND per started hour, capped at 100 000 VND per started day.
"""

import pytest

from app.models import FeePolicy
from app.services.fee import compute_fee


@pytest.fixture
def policy() -> FeePolicy:
    return FeePolicy(
        id=1,
        name="Default hourly",
        free_minutes=15,
        first_block_minutes=60,
        first_block_fee=10_000,
        additional_block_minutes=60,
        additional_block_fee=10_000,
        daily_cap=100_000,
        currency="VND",
        is_active=True,
    )


@pytest.mark.parametrize(
    "duration_s,expected,why",
    [
        (0, 0, "zero-length stay"),
        (60, 0, "1 min, inside the free period"),
        (15 * 60, 0, "exactly 15 min is still free"),
        (16 * 60, 10_000, "one minute past free costs a whole first block"),
        (75 * 60, 10_000, "15 free + 60 chargeable = exactly the first block"),
        (76 * 60, 20_000, "one minute into the second block costs a whole block"),
        (135 * 60, 20_000, "15 free + 120 chargeable = two blocks"),
        (136 * 60, 30_000, "into the third block"),
        (24 * 3600, 100_000, "a full day hits the daily cap"),
        (36 * 3600, 200_000, "a day and a half is two started days of cap"),
    ],
)
def test_fee_table(policy, duration_s, expected, why):
    assert compute_fee(duration_s, policy).fee == expected, why


def test_negative_duration_is_not_a_refund(policy):
    """Two nodes with skewed clocks can produce exit_ts < entry_ts. A negative
    fee would be a refund the system never intended to offer."""
    assert compute_fee(-500, policy).fee == 0


def test_flat_hourly_is_the_special_case_od4_describes(policy):
    """OD-4 says "time-based, VND/hour". Equal block sizes and fees express
    exactly that, which is why the block schema was kept."""
    hourly = FeePolicy(
        id=2, name="Strict hourly", free_minutes=0,
        first_block_minutes=60, first_block_fee=12_000,
        additional_block_minutes=60, additional_block_fee=12_000,
        daily_cap=None, currency="VND", is_active=False,
    )
    assert compute_fee(3600, hourly).fee == 12_000
    assert compute_fee(3601, hourly).fee == 24_000
    assert compute_fee(5 * 3600, hourly).fee == 60_000


def test_free_only_policy_charges_nothing(policy):
    free = FeePolicy(
        id=3, name="Free lot", free_minutes=1440,
        first_block_minutes=60, first_block_fee=0,
        additional_block_minutes=60, additional_block_fee=0,
        daily_cap=None, currency="VND", is_active=False,
    )
    assert compute_fee(6 * 3600, free).fee == 0


def test_breakdown_explains_the_number(policy):
    """The operator sees this string in the settings preview; it has to say how
    the number was reached, not merely repeat it."""
    result = compute_fee(200 * 60, policy)
    assert "free 15 min" in result.breakdown
    assert "first block" in result.breakdown
    assert result.currency == "VND"
