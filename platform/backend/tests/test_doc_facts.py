"""Docs 02 and 07 state facts that mirror the code exactly - spec 2026-10-04
section 10. A later change to an enum, or to the lot's topology, fails here
until the docs follow, and the failure names the doc and the section to edit.
Doc 06 is checked one way only: it must name every value of the gate checks'
enums, but a value it names that the code no longer has is not noticed.

Prose is checked by review, not here. Without docs/ - the backend image ships
none - every test skips."""

import re
from collections import Counter
from pathlib import Path

import pytest
from sp_schemas.enums import (
    VEHICLE_TYPE_CLASS,
    ColorName,
    DuplicateOutcome,
    ExitHoldReason,
    ExitVerdict,
    PlateIssue,
    VehicleClass,
)

from scripts.gen_nodes import load_nodes
from scripts.lot_geometry import GATES, ZONES, slots_for

_PARENTS = Path(__file__).resolve().parents

#: The repository's docs/, three levels above platform/backend/tests. In the
#: backend image the test sits at /app/tests, with no such level above it.
DOCS = _PARENTS[3] / "docs" if len(_PARENTS) > 3 else None

pytestmark = pytest.mark.skipif(
    DOCS is None or not DOCS.is_dir(), reason="no docs/: not a source checkout"
)

#: A `snake_case` word in backticks: a taxonomy value as the docs print it.
CODE = re.compile(r"`([a-z][a-z_]*)`")

#: How doc 02 section 4.1 names each class in its first column.
CLASS_LABELS: dict[str, VehicleClass | None] = {
    "Car": VehicleClass.CAR,
    "Motorbike": VehicleClass.MOTORBIKE,
    "Either": None,
}


def section(doc: str, prefix: str) -> list[str]:
    """The lines of one section of a doc: after the heading that starts with
    `prefix` (for example "### 4.1 "), up to the next heading of the same or a
    higher level."""
    lines = (DOCS / doc).read_text(encoding="utf-8").splitlines()
    level = len(prefix) - len(prefix.lstrip("#"))
    start = next((i for i, line in enumerate(lines) if line.startswith(prefix)), None)
    assert start is not None, f"docs/{doc}: no heading starting {prefix.strip()!r}"
    body = []
    for line in lines[start + 1:]:
        hashes = len(line) - len(line.lstrip("#"))
        if 0 < hashes <= level and line[hashes:hashes + 1] == " ":
            break
        body.append(line)
    return body


def table_rows(lines: list[str]) -> list[list[str]]:
    """The cells of every markdown table row in `lines`, without the header row
    and the separator row."""
    rows = []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        rows.append(cells)
    return rows[1:]


def test_doc_02_lists_every_vehicle_type_under_its_class():
    listed: dict[str, VehicleClass | None] = {}
    for cells in table_rows(section("02-requirements.md", "### 4.1 ")):
        label, types = cells[0], cells[1]
        assert label in CLASS_LABELS, f"doc 02 section 4.1: unknown class {label!r}"
        for name in CODE.findall(types):
            listed[name] = CLASS_LABELS[label]
    expected = {member.value: vehicle_class for member, vehicle_class in VEHICLE_TYPE_CLASS.items()}
    assert listed == expected, (
        "doc 02 section 4.1 must list exactly the VehicleType values, each under the "
        f"class VEHICLE_TYPE_CLASS gives it.\n  doc:  {listed}\n  code: {expected}"
    )


def test_doc_02_lists_exactly_the_colour_names():
    listed = set(CODE.findall("\n".join(section("02-requirements.md", "### 4.2 "))))
    expected = {member.value for member in ColorName}
    assert listed == expected, (
        "doc 02 section 4.2 must list exactly the ColorName values.\n"
        f"  doc:  {sorted(listed)}\n  code: {sorted(expected)}"
    )


DOC_06 = "06-iot-platform-claude-code-guide.md"


@pytest.mark.parametrize("values", [ExitHoldReason, ExitVerdict, DuplicateOutcome, PlateIssue])
def test_doc_06_names_every_value_of_the_gate_checks(values):
    text = "\n".join(section(DOC_06, "## 4. Data model"))
    missing = [v.value for v in values if f"'{v.value}'" not in text]
    assert not missing, f"doc 06 section 4 does not name {missing} of {values.__name__}"


#: The pilot: finger M1 and its class's two lanes (spec 2026-10-04 decision S6).
PILOT_ZONES = {"M1"}

#: Doc 07's Quantities rows, in the order the doc lists them.
QUANTITY_ROWS = [
    "Motorbike bays",
    "Car bays",
    "Ultrasonic sensors",
    "Sonar nodes",
    "Zone cameras",
    "Zone nodes",
    "Gate lanes",
]


def quantities_from_code() -> dict[str, tuple[int, int]]:
    """Each Quantities row's (lot, pilot) count, from nodes.yaml and lot_geometry."""
    kinds = Counter(node.kind for node in load_nodes())
    pilot = [zone for zone in ZONES if zone.map_label in PILOT_ZONES]
    pilot_classes = {zone.accepts for zone in pilot}

    def bays(zones, vehicle_class: VehicleClass) -> int:
        return sum(len(slots_for(zone)) for zone in zones if zone.accepts is vehicle_class)

    def sensors(zones) -> int:
        return sum(1 for zone in zones for slot in slots_for(zone) if slot.sonar_node_id)

    return {
        "Motorbike bays": (
            bays(ZONES, VehicleClass.MOTORBIKE), bays(pilot, VehicleClass.MOTORBIKE)
        ),
        "Car bays": (bays(ZONES, VehicleClass.CAR), bays(pilot, VehicleClass.CAR)),
        "Ultrasonic sensors": (sensors(ZONES), sensors(pilot)),
        "Sonar nodes": (kinds["sonar"], len({zone.sonar_node_id for zone in pilot})),
        "Zone cameras": (len(ZONES), len(pilot)),
        "Zone nodes": (kinds["zone"], len({zone.node_id for zone in pilot})),
        "Gate lanes": (
            kinds["gate"], sum(1 for gate in GATES if gate.accepts in pilot_classes)
        ),
    }


@pytest.mark.parametrize("label", QUANTITY_ROWS)
def test_doc_07_quantities_match_the_lot(label):
    lines = section("07-hardware-bom.md", "### Quantities")
    rows = {cells[0]: cells for cells in table_rows(lines)}
    assert label in rows, f"doc 07 section 2, Quantities: no row {label!r}"
    listed = (int(rows[label][1]), int(rows[label][2]))
    expected = quantities_from_code()[label]
    assert listed == expected, (
        f"doc 07 section 2, Quantities, row {label!r}: (lot, pilot) must match nodes.yaml "
        f"and lot_geometry.py.\n  doc:  {listed}\n  code: {expected}"
    )
