"""Docs 02 and 07 state facts that mirror the code exactly - spec 2026-10-04
section 10. A later change to an enum, or to the lot's topology, fails here
until the docs follow, and the failure names the doc and the section to edit.

Prose is checked by review, not here. Without docs/ - the backend image ships
none - every test skips."""

import re
from pathlib import Path

import pytest
from sp_schemas.enums import VEHICLE_TYPE_CLASS, ColorName, VehicleClass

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
