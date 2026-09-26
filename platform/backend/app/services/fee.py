"""Fee calculation - OD-4, doc 06 rule 9, spec 2026-09-09 section 5.

FLAT mode is a pure function of (entry_ts, exit_ts, policy): the tariff is a
property of WHEN the stay happened - "overlaps 18:00", "past the 21:00 curfew" -
not only of how long it lasted, so a duration alone cannot express it. BLOCK
mode is the original duration-based model, kept as _compute_block and reached
only through FeeMode.BLOCK.

No database, no real clock, no I/O, so the table-driven tests in
tests/test_fee.py are the specification for FLAT and BLOCK computation;
choose_policy's own rules are specified in tests/test_session_rules.py.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sp_schemas import FeeMode, NightBasis, VehicleClass
from sp_schemas.api import FeePolicyIn

from ..models import FeePolicy
from ..models.base import LOT_TZ

SECONDS_PER_DAY = 86_400


@dataclass(frozen=True)
class FeeResult:
    fee: int
    currency: str
    breakdown: str


#: Any fixed day serves: the tariff has no date or weekday rules, and Vietnam has
#: no daylight saving.
_REFERENCE_DAY = date(2026, 1, 5)


def policy_row(body: FeePolicyIn) -> FeePolicy:
    """An unsaved FeePolicy from a validated request. A block policy's flat_fee
    is stored as 0, because the column is NOT NULL."""
    fields = body.model_dump()
    fields["flat_fee"] = fields["flat_fee"] or 0
    return FeePolicy(**fields)


def same_day_max_fee(policy: FeePolicy) -> int:
    """The most a policy charges for a stay that does not cross midnight.

    For a fixed entry the fee never falls as the exit moves later, except once:
    when a night rate cheaper than the base rate starts. So the maximum is a
    stay that leaves either at 23:59:59 lot time or exactly at night_from, the
    last moment before the night rate (spec 2026-09-26 section 3.2). Both exits
    are tried for every entry minute of the day.
    """
    day_start = datetime.combine(_REFERENCE_DAY, time(0, 0), tzinfo=LOT_TZ)
    exits = [datetime.combine(_REFERENCE_DAY, time(23, 59, 59), tzinfo=LOT_TZ)]
    if policy.night_from is not None:
        exits.append(datetime.combine(_REFERENCE_DAY, policy.night_from, tzinfo=LOT_TZ))
    return max(
        compute_fee(day_start + timedelta(minutes=minute), exit_ts, policy).fee
        for minute in range(24 * 60)
        for exit_ts in exits
    )


def overnight_fee_error(policy: FeePolicy) -> str | None:
    """Spec 2026-09-09 section 5.1: leaving a vehicle overnight must cost more than
    collecting it late the same evening, or the pricing works against its own
    curfew. None when the policy is fine or has no overnight fee."""
    if policy.mode is not FeeMode.FLAT or policy.overnight_fee is None:
        return None
    ceiling = same_day_max_fee(policy)
    if policy.overnight_fee <= ceiling:
        return (
            f"overnight_fee: must be more than {ceiling}, the most a stay that ends "
            "the same day can cost"
        )
    return None


def choose_policy(
    active: Iterable[FeePolicy], vehicle_class: VehicleClass | None
) -> FeePolicy | None:
    """Which active policy bills a session: its class's own, else the class-less
    default, else none - never another class's (spec 2026-09-17 section 3.1).
    The lowest id wins a tie; migration 0004 leaves at most one per class."""
    ordered = sorted(active, key=lambda policy: policy.id or 0)
    if vehicle_class is not None:
        for policy in ordered:
            if policy.vehicle_class == vehicle_class:
                return policy
    for policy in ordered:
        if policy.vehicle_class is None:
            return policy
    return None


def compute_fee(entry_ts: datetime, exit_ts: datetime, policy: FeePolicy) -> FeeResult:
    """Charge for a stay between two wall-clock instants.

    FLAT mode, in order:
      1. Crossing midnight replaces everything with overnight_fee. Vehicles are
         not to be left overnight, so this is a violation priced flat rather than
         an unbounded per-hour accrual - at 10 000/h a bike forgotten for a week
         computes to 5 813 000, and that number would reach the revenue report.
      2. Base is night_flat_fee if the stay meets night_basis, else flat_fee.
      3. Each started overtime_block_minutes after curfew_at adds
         overtime_block_fee, accrued only within the entry day.

    BLOCK mode delegates to the original duration-based rules.
    """
    # Normalise both instants to the LOT's zone (Asia/Ho_Chi_Minh, UTC+7) before
    # any comparison or `.date()` call. This has to happen here, once, rather
    # than being left to callers:
    #   - A naive value cannot be placed on a clock at all. Guessing it means
    #     UTC (or local time) would silently produce a plausible but wrong
    #     tariff, so it is rejected instead - loudly, and by name.
    #   - Two aware values with the same instant but different UTC offsets
    #     compare correctly as instants, but `.date()` taken in each value's
    #     own offset can disagree about which calendar day it falls on. A stay
    #     that crosses local midnight in one offset but not the other would
    #     then be misclassified as same-day or overnight depending only on how
    #     the caller happened to serialise the timestamp, not on when the stay
    #     actually happened. Anchoring both instants to ONE reference zone
    #     first makes the tariff depend only on the instant, as it should.
    #   - That reference zone must be the LOT's, not UTC: the tariff's own
    #     boundaries - the 18:00 night rate, the 21:00 curfew, "crossed
    #     midnight" - are Vietnam local wall-clock times (doc 06 rule 6's other
    #     half: "UTC in the database, Asia/Ho_Chi_Minh in the UI"). Every
    #     instant in the database is UTC (`models.base.utcnow`), but evaluating
    #     the tariff on the UTC calendar day/clock instead of the lot's would
    #     price a stay against the wrong country's midnight and curfew.
    entry_ts = _require_aware(entry_ts, "entry_ts").astimezone(LOT_TZ)
    exit_ts = _require_aware(exit_ts, "exit_ts").astimezone(LOT_TZ)

    if exit_ts <= entry_ts:
        return FeeResult(0, policy.currency, "exit not after entry, no charge")

    if policy.mode is FeeMode.BLOCK:
        return _compute_block(int((exit_ts - entry_ts).total_seconds()), policy)

    if entry_ts.date() != exit_ts.date():
        fee = policy.overnight_fee if policy.overnight_fee is not None else policy.flat_fee
        return FeeResult(fee, policy.currency, "crossed midnight: overnight flat rate")

    parts = []
    fee = policy.flat_fee
    if policy.night_flat_fee is not None and policy.night_from is not None:
        if _is_night(entry_ts, exit_ts, policy):
            fee = policy.night_flat_fee
            parts.append(f"night rate from {policy.night_from:%H:%M} = {fee}")
    if not parts:
        parts.append(f"base {fee}")

    if policy.curfew_at is not None and policy.overtime_block_fee:
        curfew = datetime.combine(entry_ts.date(), policy.curfew_at, tzinfo=entry_ts.tzinfo)
        if exit_ts > curfew:
            over_min = (exit_ts - max(curfew, entry_ts)).total_seconds() / 60
            blocks = math.ceil(over_min / policy.overtime_block_minutes)
            fee += blocks * policy.overtime_block_fee
            parts.append(
                f"{blocks} x {policy.overtime_block_minutes} min past "
                f"{policy.curfew_at:%H:%M} = {blocks * policy.overtime_block_fee}"
            )

    return FeeResult(fee, policy.currency, "; ".join(parts))


def _require_aware(ts: datetime, name: str) -> datetime:
    """Reject a naive datetime rather than guess what timezone it means.

    `ts.tzinfo is not None` alone is not sufficient - a fixed-offset tzinfo
    that returns None from utcoffset() is possible in principle - so use the
    same check datetime.timezone itself relies on.
    """
    if ts.tzinfo is None or ts.tzinfo.utcoffset(ts) is None:
        raise ValueError(f"{name} is a naive datetime (no timezone); pass a timezone-aware value")
    return ts


def _is_night(entry_ts: datetime, exit_ts: datetime, policy: FeePolicy) -> bool:
    night_start = datetime.combine(entry_ts.date(), policy.night_from, tzinfo=entry_ts.tzinfo)
    if policy.night_basis is NightBasis.ENTRY:
        return entry_ts >= night_start
    if policy.night_basis is NightBasis.EXIT:
        return exit_ts > night_start
    # OVERLAP: the stay intersects [night_start, end of day]. Because the
    # crossing-midnight case returns earlier, the stay is within one day here,
    # so "intersects [18:00, end of day]" reduces exactly to `exit_ts >
    # night_start`. This comment records why the simpler expression is correct,
    # so nobody "fixes" it back into an interval test.
    return exit_ts > night_start


def _compute_block(duration_s: int, policy: FeePolicy) -> FeeResult:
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
