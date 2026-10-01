"""Response models must survive being validated from an ORM row.

Regression. Every list handler does `Out.model_validate(row)` and then fills in
the fields that came from a join. In Pydantic, `str | None` WITHOUT a default is
a required field that merely accepts null - so a joined field declared that way
raises ValidationError the moment a real row is passed in. AuditOut.username was
declared that way and turned every audit page into a 500, which is also the page
FR-8.11 exists for.

The general form of this check - every response model validating cleanly
against the columns its table actually has - lives in the backend suite,
which can import both halves. Here we pin the specific regression.
"""

from datetime import time

import pytest
from pydantic import ValidationError

from sp_schemas import AlertKind, FeeMode, LotFeatureKind, VehicleClass, api


def test_audit_out_validates_without_the_joined_username():
    """The exact shape the handler passes in: an ORM row with no username."""

    class Row:
        id = 1
        ts = "2026-09-07T08:00:00Z"
        user_id = 3
        action = "gate.open"
        entity = "gate"
        entity_id = "gate-in-01"
        detail = {"reason": "manual"}
        ip = "10.0.0.4"

    out = api.AuditOut.model_validate(Row())
    assert out.username is None
    out.username = "admin"
    assert out.username == "admin"


# ---------------------------------------------------------------------------
# Plan 2b (spec 2026-09-17 sections 4.1, 4.2 and 4.5)
# ---------------------------------------------------------------------------
def _flat(**overrides) -> dict:
    fields = dict(
        name="Motorbike", vehicle_class=VehicleClass.MOTORBIKE, mode=FeeMode.FLAT,
        flat_fee=2_000, night_flat_fee=3_000, night_from=time(18, 0),
        curfew_at=time(21, 0), overtime_block_fee=10_000, overnight_fee=50_000,
    )
    fields.update(overrides)
    return fields


def test_the_tag_vehicle_mismatch_alert_kind_exists():
    assert AlertKind("tag_vehicle_mismatch") is AlertKind.TAG_VEHICLE_MISMATCH


def test_a_complete_flat_policy_validates():
    policy = api.FeePolicyIn(**_flat())
    assert (policy.mode, policy.overnight_fee) == (FeeMode.FLAT, 50_000)


@pytest.mark.parametrize(
    "missing",
    ["flat_fee", "night_from", "curfew_at", "overnight_fee"],
)
def test_a_flat_policy_names_the_field_it_is_missing(missing):
    with pytest.raises(ValidationError, match=f"{missing}: "):
        api.FeePolicyIn(**_flat(**{missing: None}))


def test_a_block_policy_needs_only_its_name():
    policy = api.FeePolicyIn(name="Default hourly")
    assert policy.mode is FeeMode.BLOCK
    assert (policy.free_minutes, policy.first_block_fee, policy.flat_fee) == (15, 10_000, None)


def test_a_draft_quote_carries_a_whole_policy():
    draft = api.FeeQuoteDraft(
        policy=_flat(), entry_ts="2026-09-17T20:00:00+07:00", exit_ts="2026-09-17T23:30:00+07:00"
    )
    assert draft.policy.vehicle_class is VehicleClass.MOTORBIKE


def test_a_quote_may_have_no_policy_id():
    quote = api.FeeQuote(duration_s=60, fee=2_000, currency="VND", breakdown="base 2000")
    assert quote.policy_id is None


def test_a_registration_needs_a_plate_and_a_class():
    with pytest.raises(ValidationError):
        api.CardRegistration(plate="", vehicle_class=VehicleClass.MOTORBIKE)
    registration = api.CardRegistration(
        plate="59F1-234.56", vehicle_class="motorbike", owner_ref="2213456"
    )
    assert registration.owner_name is None


def test_a_guest_card_out_has_no_vehicle():
    class Row:
        uid = "0401B7C1"
        label = None
        status = "available"
        kind = "guest"
        issued_at = "2026-09-17T08:00:00Z"
        blocked_reason = None

    out = api.CardOut.model_validate(Row())
    assert (out.kind, out.vehicle, out.open_session_id) == ("guest", None, None)


def test_a_lane_feature_carries_an_open_path_in_driving_order():
    """Spec 2026-09-19 section 2.2: for a lane, `polygon` is an open path."""
    lane = api.LotFeature(
        kind="lane", label="Traffic lane", polygon=[[-3, 26], [-3, 3], [45, 3], [45, 26]]
    )
    assert lane.kind is LotFeatureKind.LANE
    assert lane.polygon == [(-3.0, 26.0), (-3.0, 3.0), (45.0, 3.0), (45.0, 26.0)]


# ---------------------------------------------------------------------------
# Plan 2c-3 (spec 2026-09-26 section 3.3)
# ---------------------------------------------------------------------------
def test_the_patch_model_has_exactly_the_create_models_fields():
    assert list(api.FeePolicyPatch.model_fields) == list(api.FeePolicyIn.model_fields)


def test_an_empty_patch_is_valid():
    assert api.FeePolicyPatch().model_dump(exclude_unset=True) == {}


def test_a_partial_flat_patch_is_valid_on_its_own():
    """Only the merged policy has to be a complete flat policy."""
    patch = api.FeePolicyPatch(mode=FeeMode.FLAT)
    assert patch.model_dump(exclude_unset=True) == {"mode": FeeMode.FLAT}


@pytest.mark.parametrize(
    ("field", "value"),
    [("name", ""), ("flat_fee", -1), ("overtime_block_minutes", 0), ("currency", "VN")],
)
def test_a_patch_keeps_the_per_field_limits(field, value):
    with pytest.raises(ValidationError, match=field):
        api.FeePolicyPatch(**{field: value})


# --- plan 2c-4: the zone's class and a slot's plan position (spec 2026-10-01) ---


def test_a_zone_needs_a_class():
    with pytest.raises(ValidationError):
        api.ZoneCreate(name="Z1")
    assert api.ZoneCreate(name="Z1", accepts="car").accepts is VehicleClass.CAR


def test_a_zone_class_cannot_be_patched_to_null():
    with pytest.raises(ValidationError):
        api.ZonePatch.model_validate({"accepts": None})
    assert api.ZonePatch.model_validate({}).accepts is None


QUAD = [[0.0, 0.0], [2.2, 0.0], [2.2, 1.0], [0.0, 1.0]]


@pytest.mark.parametrize("model", [api.SlotCreate, api.SlotPatch])
def test_a_plan_position_is_four_finite_points(model):
    base = {"zone_id": 1, "code": "M1-11"} if model is api.SlotCreate else {}
    placed = model.model_validate({**base, "map_polygon": QUAD})
    assert placed.map_polygon == [tuple(point) for point in QUAD]
    assert model.model_validate({**base, "map_polygon": None}).map_polygon is None
    for bad in (
        QUAD[:3],
        [*QUAD, [1.0, 1.0]],
        [[float("nan"), 0.0], *QUAD[1:]],
        [[float("inf"), 0.0], *QUAD[1:]],
    ):
        with pytest.raises(ValidationError):
            model.model_validate({**base, "map_polygon": bad})
