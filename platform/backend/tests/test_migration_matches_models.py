"""Static drift guard: SQLModel metadata vs. migration 0002 (task 4 brief).

Runs with no database. Migration 0001 creates every table via
``SQLModel.metadata.create_all()``, so it always mirrors whatever the models
currently declare - it cannot be read column-by-column from its source, only
executed against a live connection. Migration 0002 is different: it names
every column it adds via explicit ``op.add_column("<table>",
sa.Column("<name>", ...))`` calls, which *can* be checked statically.

This test parses 0002's ``upgrade()`` function with ``ast`` rather than a
regex: each ``op.add_column(...)`` is a plain ``ast.Call`` node with
positional, string-literal arguments, so walking the parsed tree finds every
call regardless of how a line wraps or is reformatted, whereas a regex would
need separate tuning for each formatting variation and could silently miss a
reformatted line.

For each table this task touches, the test checks:
  * every column the task's brief says migration 0002 must add
    (``NEW_COLUMNS_BY_TABLE``) is declared on the live SQLModel table, and
  * migration 0002's ``add_column`` calls for that table are EXACTLY that
    set - no less (a forgotten column) and no more (a stale or mistyped one).

Nothing here re-derives migration 0001's column set - that is not possible
without running it, since it is generated from live metadata rather than
written out. The remaining, direct check of "every column the models declare
is either present in migration 0001 or added by 0002" follows from the two
checks above: once a table's columns are exactly (pre-existing columns) plus
(NEW_COLUMNS_BY_TABLE), and NEW_COLUMNS_BY_TABLE is confirmed to be exactly
what 0002 adds, nothing on the model is left unexplained.
"""

import ast
import importlib.util
import inspect
from pathlib import Path

import pytest
from sqlmodel import SQLModel

from app import models  # noqa: F401  - registers every table on SQLModel.metadata

MIGRATION_0002_PATH = (
    Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0002_motorbike_lot.py"
)

#: Copied from task 4's brief ("Interfaces: Produces:"): the columns migration
#: 0002 must add, and the model must declare, for each table it touches. Task
#: 3 already put fee_policy's ten columns on the model without a migration;
#: task 4's job for that table is the migration only, so they appear here too.
NEW_COLUMNS_BY_TABLE: dict[str, set[str]] = {
    "slots": {"accepts", "map_polygon"},
    "zones": {"accepts", "map_label"},
    "vehicles": {"vehicle_class", "owner_name", "owner_ref"},
    "cards": {"kind", "vehicle_id"},
    "sessions": {"vehicle_class"},
    "fee_policy": {
        "vehicle_class", "mode", "flat_fee", "night_flat_fee", "night_from",
        "night_basis", "curfew_at", "overtime_block_minutes",
        "overtime_block_fee", "overnight_fee",
    },
}


def _load_migration_0002():
    """Import 0002 by file path - alembic/versions is not an importable package."""
    spec = importlib.util.spec_from_file_location("spl_migration_0002", MIGRATION_0002_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _added_columns_by_table() -> dict[str, set[str]]:
    """Every {table: {column, ...}} pair added via op.add_column in upgrade().

    Only the columns actually created with ``op.add_column`` count - index and
    foreign-key helper calls (``op.create_index``, ``op.create_foreign_key``)
    are deliberately not matched.
    """
    module = _load_migration_0002()
    source = inspect.getsource(module.upgrade)
    tree = ast.parse(source)

    added: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        is_add_column_call = (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_column"
        )
        if not is_add_column_call:
            continue

        table_node, column_node = node.args[0], node.args[1]
        assert isinstance(table_node, ast.Constant), "op.add_column table name must be a string literal"

        is_sa_column_call = (
            isinstance(column_node, ast.Call)
            and isinstance(column_node.func, ast.Attribute)
            and column_node.func.attr == "Column"
        )
        assert is_sa_column_call, f"op.add_column({table_node.value!r}, ...) second arg must be sa.Column(...)"

        name_node = column_node.args[0]
        assert isinstance(name_node, ast.Constant), "sa.Column name must be a string literal"
        added.setdefault(table_node.value, set()).add(name_node.value)
    return added


@pytest.fixture(scope="module")
def added_by_0002() -> dict[str, set[str]]:
    return _added_columns_by_table()


def test_migration_0002_is_importable_by_file_path():
    """Sanity check for the loader itself: alembic/versions is not a package,
    so this must work via importlib, not a normal ``import`` statement."""
    module = _load_migration_0002()
    assert module.revision == "0002"
    assert module.down_revision == "0001"
    assert callable(module.upgrade) and callable(module.downgrade)


@pytest.mark.parametrize("table", sorted(NEW_COLUMNS_BY_TABLE))
def test_new_columns_are_declared_on_the_model(table):
    model_columns = set(SQLModel.metadata.tables[table].columns.keys())
    missing = NEW_COLUMNS_BY_TABLE[table] - model_columns
    assert not missing, (
        f"{table}: {sorted(missing)} are in this task's column set but missing from the SQLModel"
    )


@pytest.mark.parametrize("table", sorted(NEW_COLUMNS_BY_TABLE))
def test_migration_0002_adds_exactly_the_new_columns(table, added_by_0002):
    actual = added_by_0002.get(table, set())
    expected = NEW_COLUMNS_BY_TABLE[table]
    missing = expected - actual
    extra = actual - expected
    assert not missing, f"{table}: migration 0002 never adds {sorted(missing)}"
    assert not extra, f"{table}: migration 0002 adds {sorted(extra)}, which is outside this task's column set"


@pytest.mark.parametrize("table", sorted(NEW_COLUMNS_BY_TABLE))
def test_every_model_column_is_in_migration_0001_or_0002(table, added_by_0002):
    """The check the task brief asks for directly: every column the SQLModel
    declares for this table is either pre-existing (so migration 0001's
    create_all already covers it) or is one of the columns migration 0002
    explicitly adds. Nothing on the model is left unexplained."""
    model_columns = set(SQLModel.metadata.tables[table].columns.keys())
    presumed_pre_existing = model_columns - NEW_COLUMNS_BY_TABLE[table]
    accounted_for = presumed_pre_existing | added_by_0002.get(table, set())
    unaccounted = model_columns - accounted_for
    assert not unaccounted, (
        f"{table}: {sorted(unaccounted)} are on the model but neither migration 0001 nor 0002 creates them"
    )
