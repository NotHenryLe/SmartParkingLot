"""Fee calculation - OD-4.

A pure function of (duration, policy). No database, no clock, no I/O, so the
table-driven tests in tests/test_fee.py are the whole specification.

The policy is block-based, which expresses a flat hourly rate as the special
case first_block_minutes == additional_block_minutes == 60 with equal fees.
"""

import math
from dataclasses import dataclass

from ..models import FeePolicy

SECONDS_PER_DAY = 86_400


@dataclass(frozen=True)
class FeeResult:
    fee: int
    currency: str
    breakdown: str


def compute_fee(duration_s: int, policy: FeePolicy) -> FeeResult:
    """Charge for a stay of duration_s seconds under policy.

    Rules, in order:
      1. A stay within free_minutes is free.
      2. The first first_block_minutes of chargeable time cost first_block_fee,
         charged whole - a part block is a full block.
      3. Each further additional_block_minutes (or part) costs
         additional_block_fee.
      4. daily_cap, if set, caps the charge per started 24 h period.

    A negative duration (clock skew between two nodes) is treated as zero rather
    than producing a negative fee.
    """
    if duration_s <= 0:
        return FeeResult(0, policy.currency, "duration <= 0, no charge")

    minutes = math.ceil(duration_s / 60)
    if minutes <= policy.free_minutes:
        return FeeResult(
            0, policy.currency, f"{minutes} min within {policy.free_minutes} min free period"
        )

    chargeable = minutes - policy.free_minutes
    fee = policy.first_block_fee
    parts = [
        f"free {policy.free_minutes} min",
        f"first block {policy.first_block_minutes} min = {policy.first_block_fee}",
    ]

    remaining = chargeable - policy.first_block_minutes
    if remaining > 0:
        blocks = math.ceil(remaining / policy.additional_block_minutes)
        fee += blocks * policy.additional_block_fee
        parts.append(
            f"{blocks} x {policy.additional_block_minutes} min "
            f"= {blocks * policy.additional_block_fee}"
        )

    if policy.daily_cap is not None:
        days = math.ceil(duration_s / SECONDS_PER_DAY)
        capped = policy.daily_cap * days
        if fee > capped:
            parts.append(f"capped at {policy.daily_cap} x {days} day(s) = {capped}")
            fee = capped

    return FeeResult(fee, policy.currency, "; ".join(parts))
