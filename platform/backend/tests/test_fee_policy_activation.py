"""Review finding I1: saving any fee policy must not deactivate every OTHER
vehicle class's active policy - only another active policy of the SAME class.

This branch introduces one active policy per vehicle_class (spec section 5),
with Motorbike and Car seeded alongside 0001's class-less default. Before this
fix, `create_fee_policy`/`patch_fee_policy` (admin_misc.py) deactivated every
other policy unconditionally, so saving ANY policy (e.g. the settings page's
Save, which always edits the lowest-id/class-less policy) silently turned off
both class policies - after which `get_active_policy` falls back to the
class-less BLOCK default for every class, and cars get billed 10,000/h instead
of spec section 5.2's explicit 0.

The repo has no DB-backed API test harness (no client fixture, no test_api*.py
- confirmed by listing tests/), so this exercises the extracted pure function
`policies_to_deactivate` directly, with plain in-memory FeePolicy instances
(no database), the same way tests/test_fee.py constructs FeePolicy fixtures.
"""

from sp_schemas import FeeMode, VehicleClass

from app.api.v1.admin_misc import policies_to_deactivate
from app.models import FeePolicy


def _policy(id: int, vehicle_class: VehicleClass | None, is_active: bool = True) -> FeePolicy:
    return FeePolicy(
        id=id, name=f"policy-{id}", vehicle_class=vehicle_class, mode=FeeMode.FLAT,
        flat_fee=0, currency="VND", is_active=is_active,
    )


def test_saving_an_active_motorbike_policy_leaves_car_and_classless_active():
    classless = _policy(1, None)
    moto = _policy(2, VehicleClass.MOTORBIKE)
    car = _policy(3, VehicleClass.CAR)
    active = [classless, moto, car]

    # A brand-new policy being created active for MOTORBIKE (no id yet).
    result = policies_to_deactivate(active, VehicleClass.MOTORBIKE, keep_id=None)

    assert result == [moto]
    assert classless not in result
    assert car not in result


def test_saving_an_active_classless_policy_leaves_both_class_policies_active():
    classless = _policy(1, None)
    moto = _policy(2, VehicleClass.MOTORBIKE)
    car = _policy(3, VehicleClass.CAR)
    active = [classless, moto, car]

    # A brand-new class-less policy being created active (e.g. the settings
    # page's Save, which always POSTs/PATCHes with no vehicle_class - see
    # create_fee_policy's comment on why FeePolicyIn cannot express a class).
    result = policies_to_deactivate(active, None, keep_id=None)

    assert result == [classless]
    assert moto not in result
    assert car not in result


def test_saving_a_second_active_motorbike_deactivates_only_the_first():
    classless = _policy(1, None)
    moto_first = _policy(2, VehicleClass.MOTORBIKE)
    car = _policy(3, VehicleClass.CAR)
    # Already active (e.g. mid-PATCH: this is the row being saved, its
    # is_active was already true before the request body's fields are
    # applied) - keep_id must exclude it even though it is same-class-active.
    moto_second = _policy(4, VehicleClass.MOTORBIKE)
    active = [classless, moto_first, car, moto_second]

    result = policies_to_deactivate(active, VehicleClass.MOTORBIKE, keep_id=4)

    assert result == [moto_first]
    assert moto_second not in result
    assert classless not in result
    assert car not in result


def test_patch_never_deactivates_the_row_being_patched():
    """The row being PATCHed active must never appear in its own deactivation
    list, even though the SQL query that feeds policies_to_deactivate() finds
    it (it is already active, same class as itself, by construction)."""
    moto = _policy(2, VehicleClass.MOTORBIKE)
    active = [moto]

    result = policies_to_deactivate(active, VehicleClass.MOTORBIKE, keep_id=moto.id)

    assert result == []


def test_classless_match_is_null_safe_not_python_falsy():
    """None must match only None - not be treated as "no filter" (which would
    wrongly deactivate every class) or compared away by an is_active-style
    truthiness check."""
    classless = _policy(1, None)
    moto = _policy(2, VehicleClass.MOTORBIKE)
    active = [classless, moto]

    assert policies_to_deactivate(active, None, keep_id=None) == [classless]
    assert policies_to_deactivate(active, VehicleClass.MOTORBIKE, keep_id=None) == [moto]


def test_inactive_policies_are_never_candidates():
    """policies_to_deactivate only ever receives already-ACTIVE rows in
    production (the endpoint queries FeePolicy.is_active.is_(True) first), but
    an inactive same-class row passed in anyway must still never be selected -
    deactivating an already-inactive row is meaningless and would be a poor
    substitute for the endpoint's own is_active filter."""
    inactive_moto = _policy(5, VehicleClass.MOTORBIKE, is_active=False)

    assert policies_to_deactivate([inactive_moto], VehicleClass.MOTORBIKE, keep_id=None) == []
