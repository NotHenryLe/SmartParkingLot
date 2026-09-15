"""Which slots a re-seed retires - follow-ups section 1, spec 2026-09-15 section 3.3.

The seed used to retire every slot lot_geometry did not declare, which also
retired a slot an operator had added in the dashboard (NFR-10). It now retires
only the ten codes the pre-plan-1 seed created.
"""

from scripts.seed import RETIRED_SLOT_CODES, slots_to_retire


def test_the_retired_set_is_the_old_seeds_ten_codes():
    assert RETIRED_SLOT_CODES == {f"{row}{n}" for row in "AB" for n in range(1, 6)}


def test_retires_exactly_the_pre_plan_1_codes_present():
    assert slots_to_retire(["A1", "B5", "M1-01"], {"M1-01"}) == {"A1", "B5"}


def test_keeps_an_operator_added_slot():
    assert slots_to_retire(["M1-01", "X9"], {"M1-01"}) == set()


def test_a_declared_code_is_never_retired():
    assert slots_to_retire(["A1"], {"A1"}) == set()


def test_nothing_to_retire():
    assert slots_to_retire([], set()) == set()
