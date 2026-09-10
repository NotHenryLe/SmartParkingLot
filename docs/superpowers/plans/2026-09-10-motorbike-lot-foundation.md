# Motorbike Lot — Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the platform's contract, data model, fee engine and seed describe a
50-motorbike + 10-car lot with four gate lanes, so that every later task has correct
types and correct data to build on.

**Architecture:** `vehicle_class` is added orthogonally to the existing
`vehicle_type`, so no code path is duplicated. The plate corrector is narrowed to
the positions that are unambiguous across all legal plate shapes. The fee engine
gains a flat mode driven by wall-clock times rather than duration alone. A single
`nodes.yaml` becomes the source for the MQTT ACL, `MQTT_USERS` and the `nodes` seed.

**Tech Stack:** Python 3.12, Pydantic v2, SQLModel, Alembic, PostgreSQL 16 +
TimescaleDB, pytest.

**Spec:** `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md`
**Related:** `docs/08-gate-camera-options.md` (gate optics; no software impact)

**This is plan 1 of 3.** Plan 2 covers session/RFID, availability, the lot-map API
and the UI. Plan 3 covers the Unity rebuild. Neither is started until this one is
green.

## Global Constraints

- **Python 3.12.** Pydantic `>=2.9,<3`.
- **`SPModel` sets `extra="forbid"`.** Any new MQTT field must be added to the model
  or publishing breaks.
- **Every timestamp is `timestamptz`, stored UTC** (doc 06 rule 6). Use
  `models.base.utcnow`, never `datetime.now()` bare.
- **Enum columns use `enum_column(...)`, never a native PostgreSQL ENUM** — adding a
  value must stay an ordinary migration.
- **Four contract gates must stay clean** after every task that touches
  `sp_schemas`:
  - `python -m sp_schemas.export_jsonschema platform/shared/schemas`
  - `python sim/unity/tools/generate_csharp_dtos.py --check`
  - `npx openapi-typescript ../backend/openapi.json -o src/types/api.d.ts`
  - `npx tsc --noEmit`
- **Slot codes:** `M1-01` … `M5-10` (west row `01`–`05`, east row `06`–`10`),
  `C1-1` … `C2-5`.
- **Node ids:** `gate-moto-in`, `gate-moto-out`, `gate-car-in`, `gate-car-out`,
  `zone-m-1`, `zone-m-2`, `zone-m-3`, `zone-c-1`, `sonar-m1` … `sonar-m5`,
  `sonar-c1`, `board-1`.
- **Geometry (metres):** motorbike bay `1.0 × 2.2`, aisle `2.5`, inter-finger gap
  `1.5`; car bay `2.5 × 5.0`, aisle `6.0`.
- **Fee (motorbike):** 2,000 base; 3,000 when the session overlaps 18:00 → end of
  day; +10,000 per started hour after 21:00; **50,000 flat once the session crosses
  23:59:59**. Car: `flat_fee = 0`, an explicit policy.

---

## File Structure

| File | Responsibility |
|---|---|
| `platform/shared/sp_schemas/sp_schemas/plate.py` | Plate grammar and positional correction. Modified. |
| `platform/shared/sp_schemas/sp_schemas/enums.py` | `VehicleClass`, extended `VehicleType`, `VEHICLE_TYPE_CLASS`. Modified. |
| `platform/shared/sp_schemas/sp_schemas/mqtt.py` | `GateEvent.vehicle_class` + consistency validator. Modified. |
| `platform/backend/app/models/core.py` | New columns on `FeePolicy`, `Slot`, `Zone`, `Vehicle`, `Card`, `ParkingSession`. Modified. |
| `platform/backend/app/services/fee.py` | Fee engine. Rewritten around wall-clock times. |
| `platform/backend/alembic/versions/0002_motorbike_lot.py` | One migration for every column above. Created. |
| `platform/nodes.yaml` | Single source for ACL, `MQTT_USERS`, `nodes` seed. Created. |
| `platform/backend/scripts/gen_nodes.py` | Generator + `--check`. Created. |
| `platform/backend/scripts/lot_geometry.py` | Bay codes and `map_polygon` maths, importable by the seed and by tests. Created. |
| `platform/backend/scripts/seed.py` | Seeds the new lot. Modified. |

`lot_geometry.py` is separate from `seed.py` deliberately: the geometry is asserted
by tests, and a test that has to run the whole seed to check one polygon is a test
nobody runs.

---

### Task 0: Put the project under version control

Every later task ends in a commit, and `.github/workflows/contract.yml` has never
run because there is no repository for it to run in.

**Files:**
- Create: `.git/` (via `git init`)

- [ ] **Step 1: Confirm there is no repository**

Run: `git -C D:/SmartParkingLot rev-parse --is-inside-work-tree`
Expected: `fatal: not a git repository`

If it instead prints `true`, the project is already tracked — skip to Task 1.

- [ ] **Step 2: Check what `.gitignore` already covers**

Run: `cat D:/SmartParkingLot/.gitignore`
Expected: it exists. Confirm it ignores `platform/.venv/`, `__pycache__/`,
`node_modules/`, `.env`. Add any that are missing.

- [ ] **Step 3: Initialise and make the first commit**

```bash
cd D:/SmartParkingLot
git init -b main
git add -A
git status --short | head -30
```

Check the staged list contains no `.venv`, no `node_modules`, and **no `.env`**.
If `.env` appears, add it to `.gitignore` and re-run `git add -A` before committing.

- [ ] **Step 4: Commit**

```bash
git commit -m "chore: put the project under version control

The contract workflow and .gitignore were written for a repository that was
never initialised, so none of the four contract gates could ever run.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 1: Fix the plate corrector

`59-F1 234.56` normalises to `59F123456`, and `correct_positional` rewrites it to
`59FL23456` while `is_valid_plate` still returns `True`. A corrupted plate flows on
silently and surfaces as a false mismatch at the exit barrier.

**Land this task first even if the rest of the plan is deferred.** The same defect
already corrupts car plates: `51AB-1234` becomes `51A81234`, because at length 8 the
code assumes one series letter and five digits and force-maps the `B` to `8`. This
is a fix to shipped behaviour, it depends on nothing, and it is the only task here
that is urgent on its own.

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/plate.py:45` (`_PLATE_RE`), `:61-88` (`correct_positional`)
- Test: `platform/shared/sp_schemas/tests/test_plate.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `normalise_plate(raw: str | None) -> str | None`,
  `correct_positional(plate_norm: str) -> str`,
  `is_valid_plate(plate_norm: str | None) -> bool` — **all signatures unchanged**.
  No `vehicle_class` parameter is added.

- [ ] **Step 1: Write the failing tests**

Append to `platform/shared/sp_schemas/tests/test_plate.py`:

```python
import pytest

from sp_schemas.plate import correct_positional, is_valid_plate, normalise_plate

# Doc 03 section 2 plus the 2026-09-09 design note. Two-line plates normalise to
# the same string as one-line plates, so the grammar is:
#     NN  series(1-2 chars, 2nd may be a letter OR a digit)  4-5 digits
PRINTED_FORMS = [
    ("51K-123.45", "51K12345", "NN-A / NNN.NN, car, 5 digits"),
    ("51AB-123.45", "51AB12345", "NN-AA / NNN.NN, two series letters"),
    ("51K-1234", "51K1234", "NN-A / NNNN, older 4-digit"),
    ("51AB-1234", "51AB1234", "NN-AA / NNNN"),
    ("59-F1 234.56", "59F123456", "motorbike: series is a letter AND a digit"),
]


@pytest.mark.parametrize("raw,expected,why", PRINTED_FORMS)
def test_every_printed_form_normalises(raw, expected, why):
    assert normalise_plate(raw) == expected, why


@pytest.mark.parametrize("raw,norm,why", PRINTED_FORMS)
def test_correction_never_damages_a_valid_plate(raw, norm, why):
    assert correct_positional(norm) == norm, why
    assert is_valid_plate(norm), why


def test_motorbike_series_digit_survives():
    """The regression. 59F123456 used to become 59FL23456 and still validate."""
    assert correct_positional("59F123456") == "59F123456"
    assert correct_positional("29X123456") == "29X123456"


def test_two_letter_car_plate_survives():
    """The bug is NOT motorbike-only, and this is the case that proves it.

    51AB-1234 is an ordinary car plate: two series letters, four digits. The
    pre-fix code read it as one series letter plus five digits, so the B at
    index 3 was force-mapped to 8 and the plate became 51A81234 - which still
    passes is_valid_plate. This has been mangling car plates all along; the
    motorbike work only exposed it.
    """
    assert correct_positional("51AB1234") == "51AB1234"


@pytest.mark.parametrize(
    "misread,expected,why",
    [
        ("5IK12345", "51K12345", "I -> 1 in the province code"),
        ("59F1Z3456", "59F123456", "Z -> 2 inside the digit block"),
        ("29X1234S6", "29X123456", "S -> 5 inside the digit block"),
        ("510123456", "51D123456", "0 -> D in the series slot, index 3 left alone"),
    ],
)
def test_determined_positions_are_still_corrected(misread, expected, why):
    assert correct_positional(misread) == expected, why


def test_index_three_is_never_rewritten():
    """Index 3 is a digit in one legal reading and a letter in another, at both
    length 8 and length 9, for BOTH vehicle classes, so any correction there is a
    coin flip.

    Every case below is corrupted by the pre-fix code, which is what makes them
    worth asserting:
        51AB1234  -> 51A81234   car,       B at index 3 forced to a digit
        59F123456 -> 59FL23456  motorbike, 1 at index 3 forced to a letter
        59F1L3456 -> 59FL13456  index 3 rewritten AND the real error at index 4 missed
    """
    assert correct_positional("51AB1234")[3] == "B"
    assert correct_positional("59F123456")[3] == "1"
    assert correct_positional("59F1L3456") == "59F113456"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd platform/shared/sp_schemas && python -m pytest tests/test_plate.py -v`
Expected: FAIL. `test_motorbike_series_digit_survives` reports
`assert '59FL23456' == '59F123456'`, and the `59-F1 234.56` row of
`test_correction_never_damages_a_valid_plate` fails the same way.

- [ ] **Step 3: Widen the grammar**

In `platform/shared/sp_schemas/sp_schemas/plate.py`, replace `_PLATE_RE`:

```python
#: NN + series + digits. The series is one letter, optionally followed by a
#: second letter OR a digit: 51K, 51AB and 59F1 are all legal. Doc 03 section 2.
_PLATE_RE = re.compile(r"^(\d{2})([A-Z][A-Z0-9]?)(\d{4,5})$")
```

- [ ] **Step 4: Narrow the corrector to the determined positions**

Replace the body of `correct_positional`:

```python
#: Where the run of trailing digits starts, per total length:
#:
#:     7 = NN A NNNN                       -> digits from index 3
#:     8 = NN A NNNNN  or  NN AA NNNN      -> index 3 is a digit in one reading,
#:                                            a letter in the other
#:     9 = NN AA NNNNN                     -> index 3 is the 2nd series char,
#:                                            which may be a letter or a digit
#:
#: So index 3 is the one position whose character class is not determined, and it
#: is left untouched. Knowing the vehicle class does NOT resolve it: 51K12345 and
#: 51AB1234 are both cars; 59F123456 and 59AB23456 are both motorbikes.
_FIRST_DIGIT_INDEX = {7: 3, 8: 4, 9: 4}


def correct_positional(plate_norm: str) -> str:
    """Stage 1 of doc 03 section 2.1 - directional confusion mapping.

    Applies the confusion map only at positions whose character class is the same
    in every legal reading of a string this long. A silent wrong correction is
    worse than no correction: it produces a plate that still validates, and the
    error surfaces later as a false mismatch at a barrier with a driver waiting.
    """
    if not plate_norm:
        return plate_norm

    chars = list(plate_norm.upper())
    first_digit = _FIRST_DIGIT_INDEX.get(len(chars))
    if first_digit is None:
        return "".join(chars)

    chars[0] = _TO_DIGIT.get(chars[0], chars[0])
    chars[1] = _TO_DIGIT.get(chars[1], chars[1])
    chars[2] = _TO_LETTER.get(chars[2], chars[2])
    for i in range(first_digit, len(chars)):
        chars[i] = _TO_DIGIT.get(chars[i], chars[i])
    return "".join(chars)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd platform/shared/sp_schemas && python -m pytest tests/ -v`
Expected: PASS, all of them. The pre-existing plate tests must also still pass — if
one now fails, read it: it may have been asserting the old buggy behaviour, in which
case fix the assertion and say so in the commit message.

- [ ] **Step 6: Commit**

```bash
git add platform/shared/sp_schemas/sp_schemas/plate.py platform/shared/sp_schemas/tests/test_plate.py
git commit -m "fix: stop the plate corrector damaging motorbike plates

correct_positional inferred the series length from the total string length, so
a 9-character motorbike plate (NN L N NNNNN) was read as NN LL NNNNN and the
series digit was forced to a letter: 59F123456 -> 59FL23456, which still passed
is_valid_plate. Corrections are now applied only where the character class is
the same in every legal reading.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 2: Add `VehicleClass` to the contract

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/enums.py:61-71` (`VehicleType`)
- Modify: `platform/shared/sp_schemas/sp_schemas/mqtt.py:51-71` (`GateEvent`)
- Modify: `platform/shared/sp_schemas/sp_schemas/__init__.py` (exports)
- Test: `platform/shared/sp_schemas/tests/test_contract.py`
- Regenerate: `platform/shared/schemas/*.json`, `sim/unity/Assets/SmartParkingSim/Scripts/Bridge/SplSchemas.generated.cs`

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces:
  - `VehicleClass` (`StrEnum`): `MOTORBIKE = "motorbike"`, `CAR = "car"`
  - `VehicleType` gains `SCOOTER`, `UNDERBONE`, `MANUAL_MOTO`, `BIG_BIKE`, `ELECTRIC_MOTO`
  - `VEHICLE_TYPE_CLASS: dict[VehicleType, VehicleClass | None]`
  - `GateEvent.vehicle_class: VehicleClass | None = None`

- [ ] **Step 1: Write the failing tests**

Append to `platform/shared/sp_schemas/tests/test_contract.py`:

```python
import pytest
from pydantic import ValidationError

from sp_schemas import VEHICLE_TYPE_CLASS, VehicleClass, VehicleType
from sp_schemas.mqtt import GateEvent


def test_every_vehicle_type_has_a_class_entry():
    """A new type without a mapping would silently become unclassifiable."""
    assert set(VEHICLE_TYPE_CLASS) == set(VehicleType)


def test_other_is_deliberately_unclassed():
    """OTHER exists in both taxonomies, so it cannot name one class."""
    assert VEHICLE_TYPE_CLASS[VehicleType.OTHER] is None


@pytest.mark.parametrize(
    "vtype,vclass",
    [
        (VehicleType.SEDAN, VehicleClass.CAR),
        (VehicleType.TRUCK, VehicleClass.CAR),
        (VehicleType.SCOOTER, VehicleClass.MOTORBIKE),
        (VehicleType.BIG_BIKE, VehicleClass.MOTORBIKE),
    ],
)
def test_type_maps_to_expected_class(vtype, vclass):
    assert VEHICLE_TYPE_CLASS[vtype] is vclass


def _gate_event(**extra):
    return dict(
        event_id="01923456-789a-7bcd-8ef0-123456789abc",
        node_id="gate-moto-in",
        ts="2026-09-10T08:00:00Z",
        direction="entry",
        **extra,
    )


def test_gate_event_accepts_a_vehicle_class():
    ev = GateEvent(**_gate_event(vehicle_class="motorbike"))
    assert ev.vehicle_class is VehicleClass.MOTORBIKE


def test_gate_event_class_defaults_to_none():
    """FR-1.5: a failed inference must still admit the vehicle."""
    assert GateEvent(**_gate_event()).vehicle_class is None


def test_gate_event_rejects_an_inconsistent_pair():
    with pytest.raises(ValidationError, match="vehicle_class"):
        GateEvent(**_gate_event(vehicle_class="car", vehicle_type="scooter"))


def test_gate_event_allows_other_with_any_class():
    """OTHER has no class, so it can never contradict one."""
    ev = GateEvent(**_gate_event(vehicle_class="motorbike", vehicle_type="other"))
    assert ev.vehicle_type is VehicleType.OTHER
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd platform/shared/sp_schemas && python -m pytest tests/test_contract.py -v`
Expected: FAIL with `ImportError: cannot import name 'VehicleClass'`.

- [ ] **Step 3: Add the enums**

In `platform/shared/sp_schemas/sp_schemas/enums.py`, after `CardStatus`:

```python
class VehicleClass(StrEnum):
    """Doc 02 section 4.1 as amended 2026-09-09.

    Orthogonal to VehicleType. The gate LANE determines this physically, so it is
    known even when type classification fails or ANPR returns nothing at all. It
    drives lane, slot compatibility and tariff - it has no role in plate parsing.
    """

    MOTORBIKE = "motorbike"
    CAR = "car"
```

Extend `VehicleType` (keep `OTHER` last so the existing ordering assumption holds):

```python
class VehicleType(StrEnum):
    """Doc 02 section 4.1 - twelve classes since 2026-09-09. OTHER is mandatory."""

    # Cars
    SEDAN = "sedan"
    SUV_CROSSOVER = "suv_crossover"
    HATCHBACK = "hatchback"
    PICKUP = "pickup"
    VAN_MINIBUS = "van_minibus"
    TRUCK = "truck"
    # Motorbikes
    SCOOTER = "scooter"
    UNDERBONE = "underbone"
    MANUAL_MOTO = "manual_moto"
    BIG_BIKE = "big_bike"
    ELECTRIC_MOTO = "electric_moto"
    OTHER = "other"


#: OTHER maps to None on purpose: it is a member of both taxonomies, so it names
#: no class and can never contradict one.
VEHICLE_TYPE_CLASS: dict[VehicleType, VehicleClass | None] = {
    VehicleType.SEDAN: VehicleClass.CAR,
    VehicleType.SUV_CROSSOVER: VehicleClass.CAR,
    VehicleType.HATCHBACK: VehicleClass.CAR,
    VehicleType.PICKUP: VehicleClass.CAR,
    VehicleType.VAN_MINIBUS: VehicleClass.CAR,
    VehicleType.TRUCK: VehicleClass.CAR,
    VehicleType.SCOOTER: VehicleClass.MOTORBIKE,
    VehicleType.UNDERBONE: VehicleClass.MOTORBIKE,
    VehicleType.MANUAL_MOTO: VehicleClass.MOTORBIKE,
    VehicleType.BIG_BIKE: VehicleClass.MOTORBIKE,
    VehicleType.ELECTRIC_MOTO: VehicleClass.MOTORBIKE,
    VehicleType.OTHER: None,
}
```

- [ ] **Step 4: Add the field and validator to `GateEvent`**

In `mqtt.py`, add the import and the field after `vehicle_type`:

```python
from .enums import VEHICLE_TYPE_CLASS, VehicleClass  # add to the existing import
from pydantic import model_validator                  # add to the existing import
```

```python
    vehicle_class: VehicleClass | None = Field(
        default=None,
        description="Coarse class. The gate lane determines it, so it survives an ANPR failure.",
    )
```

and on the class body:

```python
    @model_validator(mode="after")
    def _class_matches_type(self) -> "GateEvent":
        if self.vehicle_type is None or self.vehicle_class is None:
            return self
        expected = VEHICLE_TYPE_CLASS[self.vehicle_type]
        if expected is not None and expected is not self.vehicle_class:
            raise ValueError(
                f"vehicle_class {self.vehicle_class.value} contradicts "
                f"vehicle_type {self.vehicle_type.value}"
            )
        return self
```

- [ ] **Step 5: Export the new names**

In `platform/shared/sp_schemas/sp_schemas/__init__.py`, add `VehicleClass` and
`VEHICLE_TYPE_CLASS` to the `from .enums import (...)` list and to `__all__`.

- [ ] **Step 6: Run to verify they pass**

Run: `cd platform/shared/sp_schemas && python -m pytest tests/ -v`
Expected: PASS.

- [ ] **Step 7: Regenerate both downstream contracts**

```bash
cd D:/SmartParkingLot
python -m sp_schemas.export_jsonschema platform/shared/schemas
python sim/unity/tools/generate_csharp_dtos.py
git diff --stat platform/shared/schemas sim/unity
```

Expected: `gate_event.json` gains `vehicle_class`, and `SplSchemas.generated.cs`
gains the matching C# constants. If the DTO generator exits non-zero it has met a
construct it refuses to guess at — read the node it names and extend the generator
rather than hand-editing the C#.

- [ ] **Step 8: Verify the gates are clean**

```bash
python sim/unity/tools/generate_csharp_dtos.py --check
```
Expected: `SplSchemas.generated.cs is up to date`

- [ ] **Step 9: Commit**

```bash
git add platform/shared/sp_schemas platform/shared/schemas sim/unity/Assets/SmartParkingSim/Scripts/Bridge/SplSchemas.generated.cs
git commit -m "feat: add VehicleClass to the contract

Twelve-class VehicleType, an orthogonal VehicleClass, and a GateEvent validator
that rejects a class contradicting its type. OTHER maps to no class because it
belongs to both taxonomies.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 3: Rewrite the fee engine around wall-clock times

`compute_fee(duration_s, policy)` cannot express "overlaps 18:00" or "past the
21:00 curfew" — those are properties of *when* the stay happened, not how long it
lasted. The signature changes, and the two call sites change with it.

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/enums.py` (add `FeeMode`, `NightBasis`)
- Modify: `platform/backend/app/models/core.py:209-226` (`FeePolicy`)
- Rewrite: `platform/backend/app/services/fee.py`
- Modify: `platform/backend/app/services/session_engine.py:481-483`
- Modify: `platform/backend/app/api/v1/admin_misc.py:240-262` (`fee_quote`)
- Modify: `platform/shared/sp_schemas/sp_schemas/api.py:500-505` (`FeeQuote`)
- Test: `platform/backend/tests/test_fee.py`

**Interfaces:**
- Consumes: `VehicleClass` from Task 2.
- Produces:
  - `FeeMode` (`StrEnum`): `FLAT = "flat"`, `BLOCK = "block"`
  - `NightBasis` (`StrEnum`): `ENTRY`, `EXIT`, `OVERLAP`
  - `compute_fee(entry_ts: datetime, exit_ts: datetime, policy: FeePolicy) -> FeeResult`
  - `FeeResult(fee: int, currency: str, breakdown: str)` — unchanged shape
  - `FeePolicy` gains `mode`, `vehicle_class`, `flat_fee`, `night_flat_fee`,
    `night_from`, `night_basis`, `curfew_at`, `overtime_block_minutes`,
    `overtime_block_fee`, `overnight_fee`

- [ ] **Step 1: Write the failing tests**

Replace `platform/backend/tests/test_fee.py` with:

```python
"""Fee calculation - doc 06 rule 9, spec 2026-09-09 section 5.

The tariff is a property of WHEN the stay happened, not only how long it lasted,
so these tests are written against wall-clock entry and exit times.
"""

from datetime import date, datetime, time, timezone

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
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd platform/backend && python -m pytest tests/test_fee.py -v`
Expected: FAIL with `ImportError: cannot import name 'FeeMode'`.

- [ ] **Step 3: Add the two enums**

In `platform/shared/sp_schemas/sp_schemas/enums.py`:

```python
class FeeMode(StrEnum):
    """FLAT charges per visit; BLOCK is the original per-hour model, retained."""

    FLAT = "flat"
    BLOCK = "block"


class NightBasis(StrEnum):
    """Which moment decides whether the night rate applies."""

    ENTRY = "entry"
    EXIT = "exit"
    OVERLAP = "overlap"
```

Export both from `__init__.py` alongside `VehicleClass`.

- [ ] **Step 4: Add the columns to `FeePolicy`**

In `platform/backend/app/models/core.py`, inside `class FeePolicy`, after `name`:

```python
    vehicle_class: VehicleClass | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleClass), index=True)
    )
    mode: FeeMode = Field(
        default=FeeMode.BLOCK,
        sa_column=sa.Column(enum_column(FeeMode), nullable=False, server_default=FeeMode.BLOCK.value),
    )
    flat_fee: int = Field(default=0, sa_column=sa.Column(sa.Integer, nullable=False, server_default="0"))
    night_flat_fee: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    night_from: time | None = Field(default=None, sa_column=sa.Column(sa.Time))
    night_basis: NightBasis = Field(
        default=NightBasis.OVERLAP,
        sa_column=sa.Column(enum_column(NightBasis), nullable=False, server_default=NightBasis.OVERLAP.value),
    )
    curfew_at: time | None = Field(default=None, sa_column=sa.Column(sa.Time))
    overtime_block_minutes: int = Field(default=60, sa_column=sa.Column(sa.Integer, nullable=False, server_default="60"))
    overtime_block_fee: int = Field(default=0, sa_column=sa.Column(sa.Integer, nullable=False, server_default="0"))
    overnight_fee: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
```

Add `from datetime import time` and the three enum imports at the top of the file.

- [ ] **Step 5: Rewrite the fee engine**

Replace the body of `platform/backend/app/services/fee.py` below `FeeResult`:

```python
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


def _is_night(entry_ts: datetime, exit_ts: datetime, policy: FeePolicy) -> bool:
    night_start = datetime.combine(entry_ts.date(), policy.night_from, tzinfo=entry_ts.tzinfo)
    if policy.night_basis is NightBasis.ENTRY:
        return entry_ts >= night_start
    if policy.night_basis is NightBasis.EXIT:
        return exit_ts > night_start
    # OVERLAP: the stay intersects [night_start, end of day].
    return exit_ts > night_start
```

Rename the existing duration-based function to `_compute_block(duration_s, policy)`,
leaving its rules untouched, and add
`from datetime import datetime` plus the `FeeMode` / `NightBasis` imports.

> On OVERLAP: because the crossing-midnight case returns earlier, the stay is
> within one day here, so "intersects [18:00, end of day]" reduces exactly to
> `exit_ts > night_start`. The comment records why the simpler expression is
> correct, so nobody "fixes" it back into an interval test.

- [ ] **Step 6: Run the fee tests**

Run: `cd platform/backend && python -m pytest tests/test_fee.py -v`
Expected: PASS, including `test_fee_never_decreases_as_the_stay_grows`.

- [ ] **Step 7: Update the two call sites**

`session_engine.py` around line 483:

```python
    policy = await get_active_policy(session, ps.vehicle_class)
    if policy is not None:
        ps.fee = compute_fee(entry, at, policy).fee
```

Widen `get_active_policy` (line 71) to prefer a policy for the class, falling back
to a class-less one:

```python
async def get_active_policy(
    session: AsyncSession, vehicle_class: VehicleClass | None = None
) -> FeePolicy | None:
    """The active policy for this class, else the class-less default."""
    rows = (
        await session.execute(
            select(FeePolicy).where(FeePolicy.is_active.is_(True)).order_by(FeePolicy.id)
        )
    ).scalars().all()
    for policy in rows:
        if vehicle_class is not None and policy.vehicle_class == vehicle_class:
            return policy
    for policy in rows:
        if policy.vehicle_class is None:
            return policy
    return rows[0] if rows else None
```

> `ps.vehicle_class` is added by the Task 4 migration. Until then this reads `None`
> and falls back, which is exactly the behaviour the fallback exists for.

`admin_misc.py` `fee_quote` — replace `duration_s` with the two instants:

```python
@router.get("/settings/fee_quote", response_model=FeeQuote)
async def fee_quote(
    session: DbSession,
    user: CurrentUser,
    entry_ts: datetime = Query(description="Stay start, ISO 8601 with timezone"),
    exit_ts: datetime = Query(description="Stay end, ISO 8601 with timezone"),
    vehicle_class: VehicleClass | None = Query(default=None),
) -> FeeQuote:
    """What the active policy would charge. The tariff depends on time of day, so
    a duration alone is no longer enough to answer this."""
    policy = await get_active_policy(session, vehicle_class)
    if policy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No active fee policy")
    result = compute_fee(entry_ts, exit_ts, policy)
    return FeeQuote(
        duration_s=max(0, int((exit_ts - entry_ts).total_seconds())),
        fee=result.fee,
        currency=result.currency,
        policy_id=policy.id,
        breakdown=result.breakdown,
    )
```

- [ ] **Step 8: Run the whole backend suite**

Run: `cd platform/backend && python -m pytest tests/ -v`
Expected: PASS. `test_response_models.py` must stay green — if `FeeQuote` gained a
field without a default it will catch it here rather than as a 500 in production.

- [ ] **Step 9: Regenerate the API types**

```bash
cd platform/backend
JWT_SECRET=ci-only-secret-value-at-least-32-characters-long POSTGRES_PASSWORD=ci \
  python -c "import json,pathlib; from app.main import app; pathlib.Path('openapi.json').write_text(json.dumps(app.openapi(), indent=2, sort_keys=True), encoding='utf-8')"
cd ../frontend && npx --yes openapi-typescript ../backend/openapi.json -o src/types/api.d.ts && npx tsc --noEmit
```

Expected: `tsc` clean. If a frontend caller of `fee_quote` now type-errors, fix the
call — it is the contract gate doing its job.

- [ ] **Step 10: Commit**

```bash
git add platform/shared/sp_schemas platform/shared/schemas platform/backend platform/frontend/src/types/api.d.ts
git commit -m "feat: four-tier flat fee driven by wall-clock times

2000 base, 3000 when the stay overlaps 18:00, +10000 per started hour past the
21:00 curfew, and a flat 50000 once it crosses midnight. The overnight flat is
what bounds the schedule. A property test asserts the fee never decreases as the
stay grows, so leaving a bike overnight can never be cheaper than collecting it.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 4: Migration 0002

**Files:**
- Create: `platform/backend/alembic/versions/0002_motorbike_lot.py`
- Modify: `platform/backend/app/models/core.py` (the remaining columns)

**Interfaces:**
- Consumes: `VehicleClass`, `FeeMode`, `NightBasis` from Tasks 2–3.
- Produces: `slots.accepts`, `slots.map_polygon`, `zones.accepts`, `zones.map_label`,
  `vehicles.vehicle_class`, `vehicles.owner_name`, `vehicles.owner_ref`,
  `cards.kind`, `cards.vehicle_id`, `sessions.vehicle_class`, and the `fee_policy`
  columns from Task 3.

- [ ] **Step 1: Add `CardKind` and the remaining model columns**

In `enums.py`:

```python
class CardKind(StrEnum):
    """GUEST is dispensed at entry and returned at exit (doc 01 AD-8).
    REGISTERED is bound permanently to one vehicle."""

    GUEST = "guest"
    REGISTERED = "registered"
```

In `models/core.py`:

```python
# Slot
    accepts: VehicleClass = Field(
        default=VehicleClass.CAR,
        sa_column=sa.Column(enum_column(VehicleClass), nullable=False,
                            server_default=VehicleClass.CAR.value, index=True),
    )
    #: Four [x, z] points in METRES on the lot plan. Deliberately separate from
    #: `polygon`, which is normalised 0-1 CAMERA-IMAGE space: with seven cameras
    #: every zone occupies the same 0-1 square, so a lot map drawn from `polygon`
    #: would stack them on top of each other.
    map_polygon: list | None = Field(default=None, sa_column=sa.Column(JSONB))

# Zone
    accepts: VehicleClass = Field(
        default=VehicleClass.CAR,
        sa_column=sa.Column(enum_column(VehicleClass), nullable=False,
                            server_default=VehicleClass.CAR.value),
    )
    map_label: str | None = Field(default=None, sa_column=sa.Column(sa.String(32)))

# Vehicle
    vehicle_class: VehicleClass | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleClass), index=True))
    owner_name: str | None = Field(default=None, sa_column=sa.Column(sa.String(128)))
    owner_ref: str | None = Field(default=None, sa_column=sa.Column(sa.String(64), index=True))

# Card
    kind: CardKind = Field(
        default=CardKind.GUEST,
        sa_column=sa.Column(enum_column(CardKind), nullable=False,
                            server_default=CardKind.GUEST.value),
    )
    vehicle_id: int | None = Field(
        default=None,
        sa_column=sa.Column(sa.Integer, sa.ForeignKey("vehicles.id", ondelete="SET NULL"), index=True),
    )

# ParkingSession
    vehicle_class: VehicleClass | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleClass), index=True))
```

- [ ] **Step 2: Write the migration**

Create `platform/backend/alembic/versions/0002_motorbike_lot.py`:

```python
"""Motorbike lot: vehicle class, lot-plan geometry, registered cards, flat fees.

Spec: docs/superpowers/specs/2026-09-09-motorbike-lot-design.md

Every enum column is VARCHAR + CHECK (models.base.enum_column), never a native
PostgreSQL ENUM, so adding a class later stays an ordinary migration.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

VEHICLE_CLASS = sa.Enum("motorbike", "car", name="vehicleclass", native_enum=False)
CARD_KIND = sa.Enum("guest", "registered", name="cardkind", native_enum=False)
FEE_MODE = sa.Enum("flat", "block", name="feemode", native_enum=False)
NIGHT_BASIS = sa.Enum("entry", "exit", "overlap", name="nightbasis", native_enum=False)


def upgrade() -> None:
    op.add_column("slots", sa.Column("accepts", VEHICLE_CLASS, nullable=False, server_default="car"))
    op.create_index("ix_slots_accepts", "slots", ["accepts"])
    op.add_column("slots", sa.Column("map_polygon", JSONB(), nullable=True))

    op.add_column("zones", sa.Column("accepts", VEHICLE_CLASS, nullable=False, server_default="car"))
    op.add_column("zones", sa.Column("map_label", sa.String(32), nullable=True))

    op.add_column("vehicles", sa.Column("vehicle_class", VEHICLE_CLASS, nullable=True))
    op.create_index("ix_vehicles_vehicle_class", "vehicles", ["vehicle_class"])
    op.add_column("vehicles", sa.Column("owner_name", sa.String(128), nullable=True))
    op.add_column("vehicles", sa.Column("owner_ref", sa.String(64), nullable=True))
    op.create_index("ix_vehicles_owner_ref", "vehicles", ["owner_ref"])

    op.add_column("cards", sa.Column("kind", CARD_KIND, nullable=False, server_default="guest"))
    op.add_column("cards", sa.Column("vehicle_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_cards_vehicle_id", "cards", "vehicles", ["vehicle_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_cards_vehicle_id", "cards", ["vehicle_id"])

    op.add_column("sessions", sa.Column("vehicle_class", VEHICLE_CLASS, nullable=True))
    op.create_index("ix_sessions_vehicle_class", "sessions", ["vehicle_class"])

    op.add_column("fee_policy", sa.Column("vehicle_class", VEHICLE_CLASS, nullable=True))
    op.create_index("ix_fee_policy_vehicle_class", "fee_policy", ["vehicle_class"])
    op.add_column("fee_policy", sa.Column("mode", FEE_MODE, nullable=False, server_default="block"))
    op.add_column("fee_policy", sa.Column("flat_fee", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("fee_policy", sa.Column("night_flat_fee", sa.Integer(), nullable=True))
    op.add_column("fee_policy", sa.Column("night_from", sa.Time(), nullable=True))
    op.add_column("fee_policy", sa.Column("night_basis", NIGHT_BASIS, nullable=False, server_default="overlap"))
    op.add_column("fee_policy", sa.Column("curfew_at", sa.Time(), nullable=True))
    op.add_column("fee_policy", sa.Column("overtime_block_minutes", sa.Integer(), nullable=False, server_default="60"))
    op.add_column("fee_policy", sa.Column("overtime_block_fee", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("fee_policy", sa.Column("overnight_fee", sa.Integer(), nullable=True))


def downgrade() -> None:
    for index, table in [
        ("ix_fee_policy_vehicle_class", "fee_policy"),
        ("ix_sessions_vehicle_class", "sessions"),
        ("ix_cards_vehicle_id", "cards"),
        ("ix_vehicles_owner_ref", "vehicles"),
        ("ix_vehicles_vehicle_class", "vehicles"),
        ("ix_slots_accepts", "slots"),
    ]:
        op.drop_index(index, table_name=table)
    op.drop_constraint("fk_cards_vehicle_id", "cards", type_="foreignkey")
    for table, columns in [
        ("fee_policy", ["overnight_fee", "overtime_block_fee", "overtime_block_minutes",
                        "curfew_at", "night_basis", "night_from", "night_flat_fee",
                        "flat_fee", "mode", "vehicle_class"]),
        ("sessions", ["vehicle_class"]),
        ("cards", ["vehicle_id", "kind"]),
        ("vehicles", ["owner_ref", "owner_name", "vehicle_class"]),
        ("zones", ["map_label", "accepts"]),
        ("slots", ["map_polygon", "accepts"]),
    ]:
        for column in columns:
            op.drop_column(table, column)
```

- [ ] **Step 3: Bring the stack up and apply it**

```bash
cd platform
docker compose up -d db redis mosquitto
docker compose run --rm backend alembic upgrade head
```
Expected: `Running upgrade 0001 -> 0002`.

- [ ] **Step 4: Verify the schema really changed**

```bash
docker compose exec db psql -U postgres -d smartparking -c "\d slots" | grep -E "accepts|map_polygon"
docker compose exec db psql -U postgres -d smartparking -c "\d fee_policy" | grep -E "mode|overnight_fee"
```
Expected: `accepts` and `map_polygon` on `slots`; `mode` and `overnight_fee` on
`fee_policy`.

- [ ] **Step 5: Verify the downgrade works**

```bash
docker compose run --rm backend alembic downgrade 0001
docker compose run --rm backend alembic upgrade head
```
Expected: both succeed. A migration that cannot be reversed is one you cannot
safely apply.

- [ ] **Step 6: Commit**

```bash
git add platform/backend/alembic/versions/0002_motorbike_lot.py platform/backend/app/models/core.py platform/shared/sp_schemas
git commit -m "feat: migration 0002 for the motorbike lot

vehicle_class on slots, zones, vehicles, sessions and fee_policy; lot-plan
map_polygon separate from the camera-image polygon; registered-card binding;
the flat-fee columns. Downgrade verified.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 5: `nodes.yaml` as the single source for the ACL

The ACL is written one device at a time with no wildcard, which is correct — a
`topic write spl/v1/#` rule would make FR-7.2's guarantee false while looking tidy.
But the lot goes from 4 nodes to 15, and fifteen hand-maintained blocks will drift.

**Files:**
- Create: `platform/nodes.yaml`
- Create: `platform/backend/scripts/gen_nodes.py`
- Modify: `platform/mosquitto/acl` (generated from now on)
- Modify: `.github/workflows/contract.yml`
- Test: `platform/backend/tests/test_gen_nodes.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `scripts.gen_nodes.load_nodes() -> list[NodeSpec]`,
  `scripts.gen_nodes.render_acl(nodes) -> str`,
  `scripts.gen_nodes.render_mqtt_users(nodes) -> str`;
  `NodeSpec` is a dataclass with `id: str`, `kind: str`, `label: str`,
  `zones: list[int]`.

- [ ] **Step 1: Write the failing test**

Create `platform/backend/tests/test_gen_nodes.py`:

```python
"""The ACL is security-critical, so its generator is tested, not trusted."""

import pytest

from scripts.gen_nodes import load_nodes, render_acl


@pytest.fixture(scope="module")
def acl() -> str:
    return render_acl(load_nodes())


def test_fifteen_nodes_are_declared():
    assert len(load_nodes()) == 15


def test_every_node_has_its_own_block(acl):
    for node in load_nodes():
        assert f"user {node.id}\n" in acl, node.id


def test_no_node_gets_a_wildcard_topic(acl):
    """FR-7.2: a gate node's credentials must not reach a slot topic. A rule like
    'topic write spl/v1/#' would look tidy and make that claim false.

    Only `backend` may hold a tree-wide rule. Every other named node is walked
    here, and `+` is tolerated only in a read (the board reads slot/+/state).
    """
    node_ids = {node.id for node in load_nodes()}
    current = None
    for raw in acl.splitlines():
        line = raw.strip()
        if line.startswith("user "):
            current = line.removeprefix("user ").strip()
        elif line.startswith("topic ") and current in node_ids:
            topic = line.split(None, 2)[-1]
            assert "#" not in topic, f"{current}: tree wildcard in {line!r}"
            if line.startswith("topic write"):
                assert "+" not in topic, f"{current}: wildcard in a write rule: {line!r}"


def test_a_gate_cannot_write_a_sensor_topic(acl):
    block = acl.split("user gate-moto-in\n")[1].split("\nuser ")[0]
    assert "sensor/" not in block
    assert "zone/" not in block


def test_a_sonar_cannot_write_a_zone_topic(acl):
    block = acl.split("user sonar-m1\n")[1].split("\nuser ")[0]
    assert "zone/" not in block
    assert "spl/v1/sensor/sonar-m1/readings" in block


def test_the_board_writes_nothing(acl):
    block = acl.split("user board-1\n")[1].split("\nuser ")[0]
    assert "topic write" not in block


def test_zone_node_reaches_only_its_own_zones(acl):
    block = acl.split("user zone-m-1\n")[1].split("\nuser ")[0]
    assert "spl/v1/zone/1/slots" in block
    assert "spl/v1/zone/2/slots" in block
    assert "spl/v1/zone/3/slots" not in block


def test_committed_acl_matches_the_generator():
    """The CI gate, run locally."""
    from pathlib import Path

    committed = Path(__file__).resolve().parents[2] / "mosquitto" / "acl"
    assert committed.read_text(encoding="utf-8") == render_acl(load_nodes())
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd platform/backend && python -m pytest tests/test_gen_nodes.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'scripts.gen_nodes'`.

- [ ] **Step 3: Write `nodes.yaml`**

Create `platform/nodes.yaml`:

```yaml
# Single source for the Mosquitto ACL, MQTT_USERS and the `nodes` table seed.
#
# Adding a node means adding it HERE and nowhere else:
#     python -m scripts.gen_nodes            # write mosquitto/acl
#     python -m scripts.gen_nodes --check    # CI gate
#
# Spec: docs/superpowers/specs/2026-09-09-motorbike-lot-design.md section 3.4

nodes:
  - {id: gate-moto-in,  kind: gate, label: Motorbike entry lane}
  - {id: gate-moto-out, kind: gate, label: Motorbike exit lane}
  - {id: gate-car-in,   kind: gate, label: Car entry lane}
  - {id: gate-car-out,  kind: gate, label: Car exit lane}

  - {id: zone-m-1, kind: zone, label: Motorbike fingers M1-M2, zones: [1, 2]}
  - {id: zone-m-2, kind: zone, label: Motorbike fingers M3-M4, zones: [3, 4]}
  - {id: zone-m-3, kind: zone, label: Motorbike finger M5,     zones: [5]}
  - {id: zone-c-1, kind: zone, label: Car rows C1-C2,          zones: [6, 7]}

  - {id: sonar-m1, kind: sonar, label: Sonar finger M1}
  - {id: sonar-m2, kind: sonar, label: Sonar finger M2}
  - {id: sonar-m3, kind: sonar, label: Sonar finger M3}
  - {id: sonar-m4, kind: sonar, label: Sonar finger M4}
  - {id: sonar-m5, kind: sonar, label: Sonar finger M5}
  - {id: sonar-c1, kind: sonar, label: Sonar car rows}

  - {id: board-1, kind: board, label: Entrance LED board}
```

- [ ] **Step 4: Write the generator**

Create `platform/backend/scripts/gen_nodes.py`:

```python
"""Generate mosquitto/acl and MQTT_USERS from nodes.yaml.

Fifteen hand-maintained ACL blocks drift. One source that CI checks does not.
Mirrors the three contract gates already in .github/workflows/contract.yml.
"""

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PLATFORM = Path(__file__).resolve().parents[2]
NODES_YAML = PLATFORM / "nodes.yaml"
ACL_PATH = PLATFORM / "mosquitto" / "acl"

HEADER = """# Per-device topic ACL - FR-7.2, doc 06 section 5.2.
#
# GENERATED FROM nodes.yaml - DO NOT EDIT BY HAND.
#     python -m scripts.gen_nodes            # write
#     python -m scripts.gen_nodes --check    # CI
#
# There is deliberately no wildcard allow below the backend: the requirement is
# that a gate node's credentials cannot publish to a slot topic, and a rule like
# "topic write spl/v1/#" would make that claim false while looking tidy.

# --- the platform itself ---------------------------------------------------
user backend
topic readwrite spl/v1/#
"""


@dataclass
class NodeSpec:
    id: str
    kind: str
    label: str = ""
    zones: list[int] = field(default_factory=list)


def load_nodes(path: Path = NODES_YAML) -> list[NodeSpec]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [NodeSpec(**entry) for entry in data["nodes"]]


def _rules(node: NodeSpec) -> list[str]:
    if node.kind == "gate":
        return [
            f"topic write spl/v1/gate/{node.id}/event",
            f"topic write spl/v1/gate/{node.id}/card",
            f"topic write spl/v1/gate/{node.id}/status",
            f"topic write spl/v1/node/{node.id}/health",
            f"topic read spl/v1/gate/{node.id}/cmd",
            f"topic read spl/v1/node/{node.id}/cmd",
        ]
    if node.kind == "zone":
        rules = [f"topic write spl/v1/zone/{z}/slots" for z in node.zones]
        rules.append(f"topic write spl/v1/node/{node.id}/health")
        rules += [f"topic read spl/v1/zone/{z}/config" for z in node.zones]
        rules.append(f"topic read spl/v1/node/{node.id}/cmd")
        return rules
    if node.kind == "sonar":
        return [
            f"topic write spl/v1/sensor/{node.id}/readings",
            f"topic write spl/v1/node/{node.id}/health",
            f"topic read spl/v1/node/{node.id}/cmd",
        ]
    if node.kind == "board":
        return [
            f"topic read spl/v1/board/{node.id}/display",
            "topic read spl/v1/slot/+/state",
        ]
    raise ValueError(f"unknown node kind {node.kind!r} for {node.id}")


def render_acl(nodes: list[NodeSpec]) -> str:
    out = [HEADER]
    for node in nodes:
        out.append(f"\n# --- {node.label or node.id} " + "-" * max(0, 60 - len(node.label or node.id)))
        out.append(f"user {node.id}")
        out.extend(_rules(node))

    out.append("\n# --- simulator (mock publisher and the Unity SimBridge) --------------------")
    out.append("# Everything it publishes carries sim=true, which every evaluation query")
    out.append("# filters out (FR-10, Phase 6 DoD).")
    out.append("user simulator")
    for node in nodes:
        out.extend(rule for rule in _rules(node) if rule.startswith("topic write"))
    out.extend([
        "topic read spl/v1/gate/+/cmd",
        "topic read spl/v1/zone/+/config",
        "topic read spl/v1/node/+/cmd",
        "topic read spl/v1/slot/+/state",
    ])
    return "\n".join(out) + "\n"


def render_mqtt_users(nodes: list[NodeSpec]) -> str:
    """The MQTT_USERS names for platform/.env. Passwords are never generated here."""
    return ",".join(["backend", "simulator", *(n.id for n in nodes)])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="exit 1 if the committed ACL differs")
    args = parser.parse_args()

    rendered = render_acl(load_nodes())
    if args.check:
        if ACL_PATH.read_text(encoding="utf-8") != rendered:
            print("error: mosquitto/acl is out of date.", file=sys.stderr)
            print("Run: python -m scripts.gen_nodes", file=sys.stderr)
            return 1
        print("mosquitto/acl is up to date")
        return 0

    ACL_PATH.write_text(rendered, encoding="utf-8")
    print(f"wrote {ACL_PATH}")
    print(f"MQTT_USERS names: {render_mqtt_users(load_nodes())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 5: Generate the ACL and read it**

```bash
cd platform/backend && python -m scripts.gen_nodes
cat ../mosquitto/acl
```
Expected: 15 blocks plus `backend` and `simulator`. **Read it** — this is a security
boundary, and the test in step 1 checks structure, not intent.

- [ ] **Step 6: Run the tests**

Run: `cd platform/backend && python -m pytest tests/test_gen_nodes.py -v`
Expected: PASS, including `test_committed_acl_matches_the_generator`.

- [ ] **Step 7: Update `MQTT_USERS` and wire the CI gate**

Add the 15 node names with passwords to `MQTT_USERS` in `platform/.env` (names from
step 5's output). **Do not commit `.env`.**

In `.github/workflows/contract.yml`, in the `schemas` job after the Unity DTO step:

```yaml
      - name: Mosquitto ACL matches nodes.yaml
        run: pip install pyyaml && cd platform/backend && python -m scripts.gen_nodes --check
```

- [ ] **Step 8: Commit**

```bash
git add platform/nodes.yaml platform/backend/scripts/gen_nodes.py platform/mosquitto/acl platform/backend/tests/test_gen_nodes.py .github/workflows/contract.yml
git commit -m "feat: generate the MQTT ACL from nodes.yaml

The lot goes from 4 nodes to 15 and the ACL has no wildcards by design, so
fifteen hand-maintained blocks would drift. One source, a generator, and a CI
gate alongside the three existing contract gates.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 6: Seed the 60-slot lot

**Files:**
- Create: `platform/backend/scripts/lot_geometry.py`
- Modify: `platform/backend/scripts/seed.py:131-175`
- Test: `platform/backend/tests/test_lot_geometry.py`

**Interfaces:**
- Consumes: `VehicleClass` (Task 2), the migration columns (Task 4),
  `load_nodes()` (Task 5), `FeeMode`/`NightBasis` (Task 3).
- Produces: `lot_geometry.ZONES: list[ZoneSpec]`,
  `lot_geometry.slots_for(zone: ZoneSpec) -> list[SlotSpec]`;
  `SlotSpec(code: str, sonar_node_id: str, sonar_index: int, map_polygon: list[list[float]])`,
  `ZoneSpec(id: int, name: str, accepts: VehicleClass, map_label: str, node_id: str)`.

- [ ] **Step 1: Write the failing test**

Create `platform/backend/tests/test_lot_geometry.py`:

```python
"""The lot plan is arithmetic, so it is asserted rather than eyeballed."""

import pytest

from scripts.lot_geometry import ZONES, slots_for
from sp_schemas import VehicleClass

ALL = [slot for zone in ZONES for slot in slots_for(zone)]


def test_sixty_slots():
    assert len(ALL) == 60


def test_fifty_motorbike_and_ten_car():
    by_class = {vc: 0 for vc in VehicleClass}
    for zone in ZONES:
        by_class[zone.accepts] += len(slots_for(zone))
    assert by_class[VehicleClass.MOTORBIKE] == 50
    assert by_class[VehicleClass.CAR] == 10


def test_codes_are_unique():
    codes = [slot.code for slot in ALL]
    assert len(set(codes)) == len(codes)


def test_code_format():
    assert "M1-01" in {s.code for s in ALL}
    assert "M5-10" in {s.code for s in ALL}
    assert "C1-1" in {s.code for s in ALL}
    assert "C2-5" in {s.code for s in ALL}


def test_six_sonar_nodes_of_exactly_ten():
    counts: dict[str, int] = {}
    for slot in ALL:
        counts[slot.sonar_node_id] = counts.get(slot.sonar_node_id, 0) + 1
    assert len(counts) == 6
    assert set(counts.values()) == {10}, "10 per node is what keeps the sweep at 3.0 s"


def test_sonar_indices_are_zero_to_nine_within_each_node():
    per_node: dict[str, list[int]] = {}
    for slot in ALL:
        per_node.setdefault(slot.sonar_node_id, []).append(slot.sonar_index)
    for node, indices in per_node.items():
        assert sorted(indices) == list(range(10)), node


@pytest.mark.parametrize("slot", ALL, ids=lambda s: s.code)
def test_polygon_is_four_xz_points(slot):
    assert len(slot.map_polygon) == 4
    assert all(len(point) == 2 for point in slot.map_polygon)


def test_bay_dimensions_match_the_spec():
    def size(slot):
        xs = [p[0] for p in slot.map_polygon]
        zs = [p[1] for p in slot.map_polygon]
        return round(max(xs) - min(xs), 3), round(max(zs) - min(zs), 3)

    moto = next(s for s in ALL if s.code.startswith("M"))
    car = next(s for s in ALL if s.code.startswith("C"))
    assert size(moto) == (2.2, 1.0), "motorbike bay is 1.0 wide x 2.2 deep"
    assert size(car) == (5.0, 2.5), "car bay is 2.5 wide x 5.0 deep"


def test_no_two_bays_overlap():
    """A polygon typo would otherwise show up as two cars in one bay on the map."""
    boxes = [
        (min(p[0] for p in s.map_polygon), max(p[0] for p in s.map_polygon),
         min(p[1] for p in s.map_polygon), max(p[1] for p in s.map_polygon), s.code)
        for s in ALL
    ]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            overlap = not (a[1] <= b[0] or b[1] <= a[0] or a[3] <= b[2] or b[3] <= a[2])
            assert not overlap, f"{a[4]} overlaps {b[4]}"


def test_zone_node_ids_exist_in_nodes_yaml():
    from scripts.gen_nodes import load_nodes

    known = {node.id for node in load_nodes()}
    for zone in ZONES:
        assert zone.node_id in known, zone.node_id
    for slot in ALL:
        assert slot.sonar_node_id in known, slot.sonar_node_id
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd platform/backend && python -m pytest tests/test_lot_geometry.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'scripts.lot_geometry'`.

- [ ] **Step 3: Write the geometry module**

Create `platform/backend/scripts/lot_geometry.py`:

```python
"""The lot plan, in metres, as the single source for slot codes and map polygons.

Spec: docs/superpowers/specs/2026-09-09-motorbike-lot-design.md section 2.

Origin is the west end of the central road's south edge; +x east, +z north.
A finger is one aisle with a row of bays either side, and it is the unit that
makes everything line up:

    one finger = one aisle = 10 bays = one zone = one camera = one sonar node

Kept out of seed.py because these numbers are asserted by tests, and a test that
must run the whole seed to check one polygon is a test nobody runs.
"""

from dataclasses import dataclass

from sp_schemas import VehicleClass

MOTO_BAY_WIDTH = 1.0     # along the row
MOTO_BAY_DEPTH = 2.2     # away from the aisle
MOTO_AISLE = 2.5
CAR_BAY_WIDTH = 2.5
CAR_BAY_DEPTH = 5.0
CAR_Z0 = -12.5


@dataclass(frozen=True)
class SlotSpec:
    code: str
    sonar_node_id: str
    sonar_index: int
    map_polygon: list[list[float]]


@dataclass(frozen=True)
class ZoneSpec:
    id: int
    name: str
    accepts: VehicleClass
    map_label: str
    node_id: str
    sonar_node_id: str
    #: Motorbike finger: (x of the west row's outer edge, z of the first bay).
    #: Car row pair: (x of C1's outer edge, unused).
    origin: tuple[float, float]


ZONES: list[ZoneSpec] = [
    ZoneSpec(1, "Finger M1", VehicleClass.MOTORBIKE, "M1", "zone-m-1", "sonar-m1", (0.0, -5.0)),
    ZoneSpec(2, "Finger M2", VehicleClass.MOTORBIKE, "M2", "zone-m-1", "sonar-m2", (8.4, -5.0)),
    ZoneSpec(3, "Finger M3", VehicleClass.MOTORBIKE, "M3", "zone-m-2", "sonar-m3", (16.8, -5.0)),
    ZoneSpec(4, "Finger M4", VehicleClass.MOTORBIKE, "M4", "zone-m-2", "sonar-m4", (0.0, 6.0)),
    ZoneSpec(5, "Finger M5", VehicleClass.MOTORBIKE, "M5", "zone-m-3", "sonar-m5", (8.4, 6.0)),
    ZoneSpec(6, "Row C1", VehicleClass.CAR, "C1", "zone-c-1", "sonar-c1", (26.0, CAR_Z0)),
    ZoneSpec(7, "Row C2", VehicleClass.CAR, "C2", "zone-c-1", "sonar-c1", (37.0, CAR_Z0)),
]


def slots_for(zone: ZoneSpec) -> list[SlotSpec]:
    if zone.accepts is VehicleClass.MOTORBIKE:
        return _motorbike_finger(zone)
    return _car_row(zone)


def _motorbike_finger(zone: ZoneSpec) -> list[SlotSpec]:
    """Ten bays: 01-05 on the west row, 06-10 on the east row across the aisle."""
    x0, z0 = zone.origin
    east_x = x0 + MOTO_BAY_DEPTH + MOTO_AISLE
    slots = []
    for index in range(10):
        row_x = x0 if index < 5 else east_x
        z = z0 + MOTO_BAY_WIDTH * (index % 5)
        slots.append(
            SlotSpec(
                code=f"{zone.map_label}-{index + 1:02d}",
                sonar_node_id=zone.sonar_node_id,
                sonar_index=index,
                map_polygon=[
                    [row_x, z],
                    [row_x + MOTO_BAY_DEPTH, z],
                    [row_x + MOTO_BAY_DEPTH, z + MOTO_BAY_WIDTH],
                    [row_x, z + MOTO_BAY_WIDTH],
                ],
            )
        )
    return slots


def _car_row(zone: ZoneSpec) -> list[SlotSpec]:
    """Five bays. Both car rows share sonar-c1, so C1 takes indices 0-4 and C2 5-9."""
    x0, _ = zone.origin
    offset = 0 if zone.map_label == "C1" else 5
    slots = []
    for index in range(5):
        z = CAR_Z0 + CAR_BAY_WIDTH * index
        slots.append(
            SlotSpec(
                code=f"{zone.map_label}-{index + 1}",
                sonar_node_id=zone.sonar_node_id,
                sonar_index=offset + index,
                map_polygon=[
                    [x0, z],
                    [x0 + CAR_BAY_DEPTH, z],
                    [x0 + CAR_BAY_DEPTH, z + CAR_BAY_WIDTH],
                    [x0, z + CAR_BAY_WIDTH],
                ],
            )
        )
    return slots
```

- [ ] **Step 4: Run the geometry tests**

Run: `cd platform/backend && python -m pytest tests/test_lot_geometry.py -v`
Expected: PASS, all 70-odd cases including `test_no_two_bays_overlap`.

- [ ] **Step 5: Rewrite the seed's lot section**

In `platform/backend/scripts/seed.py`, replace the nodes/zones/slots block
(around lines 131–175) with:

```python
from scripts.gen_nodes import load_nodes
from scripts.lot_geometry import ZONES, slots_for
from sp_schemas import CardKind, FeeMode, NightBasis, VehicleClass


def seed_lot(session) -> None:
    """Nodes, zones, slots, cards and fee policies. Idempotent."""
    for spec in load_nodes():
        if session.get(Node, spec.id) is None:
            session.add(Node(id=spec.id, kind=NodeKind(spec.kind), label=spec.label))
    session.flush()

    for zone_spec in ZONES:
        zone = session.get(Zone, zone_spec.id)
        if zone is None:
            zone = Zone(id=zone_spec.id, name=zone_spec.name, node_id=zone_spec.node_id)
            session.add(zone)
        zone.accepts = zone_spec.accepts
        zone.map_label = zone_spec.map_label
        session.flush()

        for slot_spec in slots_for(zone_spec):
            slot = session.execute(
                select(Slot).where(Slot.code == slot_spec.code)
            ).scalars().first()
            if slot is None:
                slot = Slot(zone_id=zone.id, code=slot_spec.code)
                session.add(slot)
            slot.accepts = zone_spec.accepts
            slot.map_polygon = slot_spec.map_polygon
            slot.sonar_node_id = slot_spec.sonar_node_id
            slot.sonar_index = slot_spec.sonar_index
            # Doc 04: the camera is the primary source; ultrasonic is the
            # comparison arm that FR-10 measures against it.
            slot.primary_source = PrimarySource.CAMERA
    session.flush()


def seed_fee_policies(session) -> None:
    """One active policy per class. The car policy is an explicit zero, not an
    absent one: fee == 0 means free by policy, fee IS NULL means could not be
    computed, and the revenue report has to tell them apart."""
    wanted = [
        dict(
            name="Motorbike", vehicle_class=VehicleClass.MOTORBIKE, mode=FeeMode.FLAT,
            flat_fee=2_000, night_flat_fee=3_000, night_from=time(18, 0),
            night_basis=NightBasis.OVERLAP, curfew_at=time(21, 0),
            overtime_block_minutes=60, overtime_block_fee=10_000, overnight_fee=50_000,
        ),
        dict(
            name="Car (not charged yet)", vehicle_class=VehicleClass.CAR,
            mode=FeeMode.FLAT, flat_fee=0,
        ),
    ]
    for fields in wanted:
        existing = session.execute(
            select(FeePolicy).where(FeePolicy.vehicle_class == fields["vehicle_class"])
        ).scalars().first()
        policy = existing or FeePolicy()
        for key, value in fields.items():
            setattr(policy, key, value)
        policy.is_active = True
        policy.currency = "VND"
        if existing is None:
            session.add(policy)
```

Call both from the seed's entry point, and add `from datetime import time`.

- [ ] **Step 6: Run the seed against a clean database**

```bash
cd platform
docker compose down -v && docker compose up -d db redis mosquitto
docker compose run --rm backend alembic upgrade head
docker compose run --rm backend python -m scripts.seed
docker compose run --rm backend python -m scripts.seed   # idempotence
```
Expected: both runs succeed; the second changes nothing.

- [ ] **Step 7: Verify the seeded data**

```bash
docker compose exec db psql -U postgres -d smartparking -c \
  "SELECT accepts, count(*) FROM slots GROUP BY accepts ORDER BY 1;"
docker compose exec db psql -U postgres -d smartparking -c \
  "SELECT sonar_node_id, count(*) FROM slots GROUP BY 1 ORDER BY 1;"
docker compose exec db psql -U postgres -d smartparking -c \
  "SELECT vehicle_class, mode, flat_fee, night_flat_fee, overnight_fee FROM fee_policy ORDER BY id;"
```
Expected: `car 10` / `motorbike 50`; six sonar nodes with 10 each; two policies, the
car one showing `flat_fee = 0` rather than being absent.

- [ ] **Step 8: Run the whole suite**

```bash
cd platform/shared/sp_schemas && python -m pytest tests -q
cd ../../backend && python -m pytest tests -q
```
Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add platform/backend/scripts/lot_geometry.py platform/backend/scripts/seed.py platform/backend/tests/test_lot_geometry.py
git commit -m "feat: seed the 60-slot motorbike lot

Five motorbike fingers of ten plus two car rows of five, with lot-plan polygons
in metres and six sonar nodes of exactly ten sensors each. Geometry lives in its
own module so the overlap and dimension checks are unit tests rather than
something you notice on the map later.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

## Self-Review

**Spec coverage.** §2 layout → Task 6. §3.4 node registry → Task 5. §4.1 vehicle
class → Task 2. §4.3–4.4 plate grammar → Task 1. §5 fee → Task 3. §7 database →
Task 4. Deferred to plans 2 and 3 and *not* silently dropped: §3.1–3.3 sensing
(Unity, plan 3), §6 RFID session flow (plan 2), §8 lot map (plan 2), §9 Unity
(plan 3), §10 remaining tests, §11 doc amendments (plan 2, after behaviour is
settled).

**Type consistency.** `VehicleClass`, `FeeMode`, `NightBasis` and `CardKind` are
defined in Task 2/3/4 and imported by the same names in Tasks 3–6.
`compute_fee(entry_ts, exit_ts, policy)` is used with three arguments at every call
site. `SlotSpec`/`ZoneSpec` field names match between `lot_geometry.py` and its test.
`load_nodes()`/`NodeSpec.id` are used identically in Tasks 5 and 6.

**One risk to watch.** Task 3 changes `finalise` to read `ps.vehicle_class`, but
Task 3 only adds columns to `FeePolicy` — `ParkingSession.vehicle_class` is added
by **Task 4**. So between the two commits `finalise()` would raise
`AttributeError` if it ran. No test exercises it, and Task 4 closes the window
immediately, but the intermediate commit is genuinely incoherent. **Do not reorder
Tasks 3 and 4, and do not stop between them.**

---

## Execution Handoff

Plan complete and saved to
`docs/superpowers/plans/2026-09-10-motorbike-lot-foundation.md`.
