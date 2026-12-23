"""Static drift guard: SQLModel metadata vs. migrations 0001+0002 (task 4 brief).

Runs with no database. Migration 0002 (fix round 2) names every column it
adds via ``_add_column_if_missing("<table>", sa.Column("<name>", ...))``
calls - a guard helper that wraps ``op.add_column`` with an inspector check,
see 0002's own module comment for why the guards exist (until plan 2a froze
it, 0001's ``upgrade()`` built tables from LIVE model metadata, so a database
it created after plan 1's model changes already has these columns and a bare
``op.add_column`` would raise DuplicateColumn there).
``_add_column_if_missing`` keeps the exact same ``(table, column)``
positional shape ``op.add_column`` had, so this is
still checkable statically: this test parses ``upgrade()`` with ``ast``
rather than a regex, since each call is a plain ``ast.Call`` node with
positional, string-literal arguments - walking the parsed tree finds every
call regardless of how a line wraps or is reformatted, whereas a regex would
need separate tuning for each formatting variation and could silently miss a
reformatted line.

Migration 0001 was frozen in plan 2a: its tables come from
0001_initial_schema.sql, captured from the models of commit a721d07, and the
tests at the end of this file parse that DDL. PRE_EXISTING_COLUMNS_BY_TABLE
predates the freeze; it is kept because the parsed DDL must agree with it.

Before the freeze, "every column is in 0001 or 0002" could not be verified
end-to-end by source inspection alone: 0001 had no column list to parse, only
a create_all() call. An earlier version of this test worked around that
gap by treating anything outside a hardcoded new-columns set as "presumed
pre-existing", which silently absorbed any column at all, including one on
the model that no migration actually creates (a mutation test proved this -
see task 4's fix report). The fix below pins 0001's side down explicitly
instead of presuming it: ``PRE_EXISTING_COLUMNS_BY_TABLE`` is a frozen
snapshot of the columns each of these six tables had immediately before this
task, verified with ``git diff 2f7b3d9 1a7eb42 -- app/models/core.py``
(2f7b3d9 is the commit this task started from) rather than re-derived from
the live model - re-deriving it live is exactly what created the original
blind spot, since it can only ever grow to match whatever the model
currently says. A column on the live model that is in neither this pinned
snapshot nor migration 0002's parsed ``add_column`` calls is unaccounted for
and fails the test by name.

For each table this task touches, the test checks:
  * every column the task's brief says migration 0002 must add
    (``NEW_COLUMNS_BY_TABLE``) is declared on the live SQLModel table,
  * migration 0002's ``add_column`` calls for that table are EXACTLY that
    set - no less (a forgotten column) and no more (a stale or mistyped one),
    and
  * every column the model declares for that table is EXACTLY the union of
    ``PRE_EXISTING_COLUMNS_BY_TABLE`` and what 0002 actually adds - nothing
    on the model left unexplained, and nothing expected left dangling.
"""

import ast
import importlib.util
import inspect
import re
from pathlib import Path

import pytest
from sqlmodel import SQLModel

from app import models  # noqa: F401  - registers every table on SQLModel.metadata

MIGRATION_0002_PATH = (
    Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0002_motorbike_lot.py"
)

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "alembic" / "versions"
MIGRATION_0001_PATH = MIGRATIONS_DIR / "0001_initial.py"
SCHEMA_0001_SQL = MIGRATIONS_DIR / "0001_initial_schema.sql"

#: Migrations after the freeze create tables with plain op.create_table().
LATER_CREATE_TABLE_MIGRATIONS = [
    MIGRATIONS_DIR / "0003_lot_features.py",
    MIGRATIONS_DIR / "0006_recognitions.py",
    MIGRATIONS_DIR / "0008_gate_guard.py",
]

#: Migrations after 0002 that add columns with a plain op.add_column() (plan 2c-4).
LATER_ADD_COLUMN_MIGRATIONS = [
    MIGRATIONS_DIR / "0005_node_lifecycle_and_session_card.py",
    MIGRATIONS_DIR / "0007_gate_integration.py",
    MIGRATIONS_DIR / "0008_gate_guard.py",
    MIGRATIONS_DIR / "0009_gate_photo.py",
]


def _columns_created_by_create_table(path: Path) -> dict[str, set[str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    upgrade = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "upgrade")
    created: dict[str, set[str]] = {}
    for node in ast.walk(upgrade):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "create_table"
        ):
            columns = {
                arg.args[0].value
                for arg in node.args[1:]
                if isinstance(arg, ast.Call)
                and isinstance(arg.func, ast.Attribute)
                and arg.func.attr == "Column"
            }
            created[node.args[0].value] = columns
    return created


def _columns_added_by_add_column(path: Path) -> dict[str, set[str]]:
    """{table: columns} for every op.add_column("<table>", sa.Column("<name>", ...))
    in a migration's upgrade(), parsed like create_table above."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    upgrade = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "upgrade")
    added: dict[str, set[str]] = {}
    for node in ast.walk(upgrade):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_column"
        ):
            column = node.args[1]
            added.setdefault(node.args[0].value, set()).add(column.args[0].value)
    return added


def _columns_added_after_0002() -> dict[str, set[str]]:
    """Every column the migrations after 0002 add with op.add_column, by table."""
    added: dict[str, set[str]] = {}
    for path in LATER_ADD_COLUMN_MIGRATIONS:
        for table, columns in _columns_added_by_add_column(path).items():
            added.setdefault(table, set()).update(columns)
    return added


#: The sixteen tables migration 0001 creates: the dev database's own table list
#: (2026-09-14 backup), minus alembic_version, which Alembic creates itself.
TABLES_0001 = {
    "alerts", "audit_log", "cards", "detections", "fee_policy", "gate_status",
    "node_health", "nodes", "sensor_readings", "sessions", "slot_events",
    "slot_state", "slots", "users", "vehicles", "zones",
}

_CREATE_TABLE = re.compile(r"^CREATE TABLE public\.(\w+) \((.*?)\n\);", re.MULTILINE | re.DOTALL)


def _columns_created_by_0001() -> dict[str, set[str]]:
    """{table: columns} parsed from the frozen DDL. pg_dump writes one column
    per line inside CREATE TABLE and every constraint as a separate ALTER TABLE,
    so the first word of each line in the parenthesised body is a column name."""
    sql = SCHEMA_0001_SQL.read_text(encoding="utf-8")
    tables: dict[str, set[str]] = {}
    for name, body in _CREATE_TABLE.findall(sql):
        columns = set()
        for line in body.splitlines():
            line = line.strip().rstrip(",")
            if not line or line.upper().startswith(
                ("CONSTRAINT", "PRIMARY KEY", "UNIQUE", "CHECK", "FOREIGN KEY")
            ):
                continue
            columns.add(line.split()[0].strip('"'))
        tables[name] = columns
    return tables


def _load_migration_0001():
    spec = importlib.util.spec_from_file_location("spl_migration_0001", MIGRATION_0001_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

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

#: Columns each of these six tables already had immediately before this task,
#: i.e. exactly what the frozen migration 0001 creates for them
#: (test_frozen_0001_agrees_with_the_pinned_pre_plan_1_columns checks that).
#: Pinned as a literal rather than computed as "the live model minus
#: NEW_COLUMNS_BY_TABLE": when this was written, 0001 built its tables with
#: create_all() and had no column list to parse (see the module docstring),
#: and computing this set from the live model would silently re-absorb any
#: stray column added later - exactly the blind spot this test used to have.
#: Verified with
#: ``git diff 2f7b3d9 1a7eb42 -- app/models/core.py`` (2f7b3d9 is the commit
#: this task started from): these are precisely the columns core.py already
#: declared on each of these tables at that commit.
PRE_EXISTING_COLUMNS_BY_TABLE: dict[str, set[str]] = {
    "slots": {
        "id", "zone_id", "code", "polygon", "sonar_node_id", "sonar_index",
        "primary_source", "is_active", "created_at",
    },
    "zones": {"id", "name", "camera_url", "calibration_frame_ref", "node_id", "created_at"},
    "vehicles": {
        "id", "plate_norm", "plate_text", "vehicle_type", "color_name", "color_hex",
        "first_seen", "last_seen", "visit_count", "inconsistent",
    },
    "cards": {"uid", "label", "status", "issued_at", "blocked_reason"},
    "sessions": {
        "id", "card_uid", "vehicle_id", "slot_id", "link_confidence", "plate_in",
        "plate_in_conf", "plate_out", "plate_out_conf", "plate_in_original",
        "vehicle_type", "color_name", "color_hex", "entry_gate", "exit_gate",
        "entry_ts", "exit_ts", "duration_s", "fee", "status", "needs_review",
        "mismatch_flag", "sim", "image_in_ref", "image_out_ref",
        "plate_crop_in_ref", "plate_crop_out_ref", "created_at",
    },
    "fee_policy": {
        "id", "name", "free_minutes", "first_block_minutes", "first_block_fee",
        "additional_block_minutes", "additional_block_fee", "daily_cap",
        "currency", "is_active",
    },
}


def _load_migration_0002():
    """Import 0002 by file path - alembic/versions is not an importable package."""
    spec = importlib.util.spec_from_file_location("spl_migration_0002", MIGRATION_0002_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _added_columns_by_table() -> dict[str, set[str]]:
    """Every {table: {column, ...}} pair added via _add_column_if_missing in
    upgrade().

    Only the columns actually created with ``_add_column_if_missing`` count -
    index and foreign-key helper calls (``_create_index_if_missing``,
    ``_create_fk_if_missing``) are deliberately not matched. Matches the
    helper by name (an ``ast.Name`` call), not ``op.add_column`` (an
    ``ast.Attribute`` call on ``op``) - after fix round 2, 0002 never calls
    ``op.add_column`` directly; see the module docstring.
    """
    module = _load_migration_0002()
    source = inspect.getsource(module.upgrade)
    tree = ast.parse(source)

    added: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        is_add_column_call = (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_add_column_if_missing"
        )
        if not is_add_column_call:
            continue

        table_node, column_node = node.args[0], node.args[1]
        assert isinstance(table_node, ast.Constant), (
            "_add_column_if_missing table name must be a string literal"
        )

        is_sa_column_call = (
            isinstance(column_node, ast.Call)
            and isinstance(column_node.func, ast.Attribute)
            and column_node.func.attr == "Column"
        )
        assert is_sa_column_call, (
            f"_add_column_if_missing({table_node.value!r}, ...) second arg must be sa.Column(...)"
        )

        name_node = column_node.args[0]
        assert isinstance(name_node, ast.Constant), "sa.Column name must be a string literal"
        added.setdefault(table_node.value, set()).add(name_node.value)
    return added


@pytest.fixture(scope="module")
def added_by_0002() -> dict[str, set[str]]:
    return _added_columns_by_table()


def _created_fks_by_table() -> dict[str, list[tuple[str, tuple[str, ...]]]]:
    """Every {table: [(fk_name, (local_col, ...)), ...]} triple created via
    _create_fk_if_missing in upgrade() - the FK counterpart of
    _added_columns_by_table above, matched the same way (an ast.Name call,
    positional string/list literal arguments) and for the same reason: after
    fix round 2 (I2), 0002 never calls op.create_foreign_key directly.
    """
    module = _load_migration_0002()
    source = inspect.getsource(module.upgrade)
    tree = ast.parse(source)

    created: dict[str, list[tuple[str, tuple[str, ...]]]] = {}
    for node in ast.walk(tree):
        is_create_fk_call = (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_create_fk_if_missing"
        )
        if not is_create_fk_call:
            continue

        fk_name_node, table_node, _referent_node, local_cols_node = node.args[:4]
        assert isinstance(fk_name_node, ast.Constant), (
            "_create_fk_if_missing fk_name must be a string literal"
        )
        assert isinstance(table_node, ast.Constant), (
            "_create_fk_if_missing table name must be a string literal"
        )
        assert isinstance(local_cols_node, ast.List), (
            "_create_fk_if_missing local_cols must be a list literal"
        )
        local_cols = tuple(elt.value for elt in local_cols_node.elts)
        created.setdefault(table_node.value, []).append((fk_name_node.value, local_cols))
    return created


@pytest.fixture(scope="module")
def fks_created_by_0002() -> dict[str, list[tuple[str, tuple[str, ...]]]]:
    return _created_fks_by_table()


def test_migration_0002_fk_names_match_the_model(fks_created_by_0002):
    """I2 fix-round regression: the model's FK must be named EXACTLY what
    0002's guard looks for - not merely present.

    core.py's cards.vehicle_id FK once had no name on the model, so the
    unfrozen 0001's create_all() (which then built a fresh database from the
    LIVE model) let PostgreSQL default it to `cards_vehicle_id_fkey`, while
    0002's `_create_fk_if_missing("fk_cards_vehicle_id", ...)` guard looked
    for `fk_cards_vehicle_id` by that exact name, missed the differently-named
    one, and created a second FK - PostgreSQL does not error on a duplicate
    FK over the same columns the way it does for a duplicate column. Naming
    the FK on the model is what let that create_all() and 0002's guard agree.
    The frozen 0001 creates no such FK (0002 does, under the guard's name),
    but the databases the unfrozen 0001 built hold the model's name, and the
    guard can only skip an FK it finds by name. This test pins that agreement
    so an unnamed (or renamed) model FK cannot diverge from 0002 silently again:
    unlike a column, a missing/mismatched FK name is invisible to
    test_every_model_column_is_in_migration_0001_or_0002 above, which only
    ever looks at column names.
    """
    for table, fks in fks_created_by_0002.items():
        sa_table = SQLModel.metadata.tables[table]
        for fk_name, local_cols in fks:
            matching = [
                fk for fk in sa_table.foreign_keys if fk.parent.name in local_cols
            ]
            assert matching, (
                f"{table}: migration 0002 creates FK {fk_name!r} on {local_cols}, "
                "but the live model declares no ForeignKey on any of those columns"
            )
            for fk in matching:
                assert fk.constraint is not None and fk.constraint.name == fk_name, (
                    f"{table}.{fk.parent.name}: migration 0002's guard creates/looks for "
                    f"the FK named {fk_name!r}, but the model's ForeignKey is named "
                    f"{fk.constraint.name if fk.constraint else None!r} - give it "
                    f"`name={fk_name!r}` on the model's sa.ForeignKey(...), or the model "
                    "and 0002's guard will disagree on the FK's name"
                )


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
    assert not extra, (
        f"{table}: migration 0002 adds {sorted(extra)}, which is outside this task's column set"
    )


@pytest.mark.parametrize("table", sorted(NEW_COLUMNS_BY_TABLE))
def test_every_model_column_is_in_migration_0001_or_0002(table, added_by_0002):
    """The check the task brief asks for directly: every column the SQLModel
    declares for this table is either pre-existing (pinned in
    PRE_EXISTING_COLUMNS_BY_TABLE - the frozen migration 0001 creates it) or
    is one of the columns migration 0002 explicitly adds.
    Nothing on the model is left unexplained, and nothing expected is left
    dangling.

    Unlike the earlier version of this test, "pre-existing" is a frozen
    snapshot, not "whatever isn't in the new-columns set" - so a column added
    to the model without a matching migration entry shows up as unaccounted
    for instead of silently passing (proven by the mutation test in task 4's
    fix report)."""
    model_columns = set(SQLModel.metadata.tables[table].columns.keys())
    # Plan 2c-4: a later migration's add_column calls count too - 0005 adds
    # the session's card columns.
    expected = (
        PRE_EXISTING_COLUMNS_BY_TABLE[table]
        | added_by_0002.get(table, set())
        | _columns_added_after_0002().get(table, set())
    )

    unaccounted = model_columns - expected
    assert not unaccounted, (
        f"{table}: {sorted(unaccounted)} are on the model but neither migration 0001 nor 0002 "
        "creates them"
    )

    stale = expected - model_columns
    assert not stale, (
        f"{table}: {sorted(stale)} are expected (pinned in PRE_EXISTING_COLUMNS_BY_TABLE, or "
        "added by migration 0002) but are not actually on the SQLModel - "
        "PRE_EXISTING_COLUMNS_BY_TABLE is stale, or migration 0002 adds a column the model no "
        "longer has"
    )


# ---------------------------------------------------------------------------
# Guard-completeness (task 4 fix round 2): every mutating/dropping call in
# 0002's upgrade()/downgrade() must be routed through a guard helper
# (_add_column_if_missing, _create_index_if_missing, _create_fk_if_missing,
# _drop_column_if_exists, _drop_index_if_exists, _drop_constraint_if_exists)
# instead of calling `op` directly. Directly calling e.g. op.add_column would
# reintroduce the DuplicateColumn failure this fix round exists to close: on
# a database the unfrozen 0001 created after plan 1's model changes, its
# create_all() already created these columns/indexes/FK from the live
# SQLModel metadata (plan 2a froze 0001, but those databases remain - see
# 0002's own module comment), so an unguarded op.add_column /
# op.create_index / op.create_foreign_key in 0002 fails with "already
# exists" there, and an unguarded op.drop_column / op.drop_index /
# op.drop_constraint in downgrade() fails with "does not exist" on a
# database where the thing is already gone.
#
# These two tests are what stops someone "simplifying" a call back to a bare
# op.* statement later - they parse the migration source with ast and fail,
# naming the offending statement and its line in the source file, if any
# banned bare call is found inside upgrade() or downgrade().
# ---------------------------------------------------------------------------

#: op.<attr> methods that must never appear directly inside upgrade() - each
#: has a guard helper (_add_column_if_missing, _create_index_if_missing,
#: _create_fk_if_missing) that must be used instead.
BANNED_BARE_CALLS_IN_UPGRADE = {"add_column", "create_index", "create_foreign_key"}

#: op.<attr> methods that must never appear directly inside downgrade() -
#: each has a guard helper (_drop_column_if_exists, _drop_index_if_exists,
#: _drop_constraint_if_exists) that must be used instead.
BANNED_BARE_CALLS_IN_DOWNGRADE = {"drop_column", "drop_index", "drop_constraint"}


def _bare_op_calls(func, banned_attrs: set[str]) -> list[str]:
    """Every ``op.<attr>(...)`` call directly inside ``func``'s source, for
    ``<attr>`` in ``banned_attrs``, formatted as ``"line N: op.<attr>(...)"``
    using the call's real line number in the migration file (not the
    line-within-the-isolated-function-source ``ast`` would otherwise report,
    which is why this uses ``inspect.getsourcelines`` - it returns the
    function's starting line in the file, so the offset can be added back).
    Calls to a guard helper (an ``ast.Name`` call, e.g.
    ``_add_column_if_missing(...)``) are a different AST shape entirely
    (``ast.Name`` vs. ``ast.Attribute``) and are never matched here, by
    construction - only ``op.<attr>(...)`` (``ast.Attribute`` on a
    ``op`` ``ast.Name``) counts as "bare". An empty return means every
    matching call in ``func`` is routed through a guard helper.
    """
    source_lines, start_line = inspect.getsourcelines(func)
    tree = ast.parse("".join(source_lines))

    offenders = []
    for node in ast.walk(tree):
        is_bare_op_call = (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "op"
            and node.func.attr in banned_attrs
        )
        if is_bare_op_call:
            file_line = start_line + node.lineno - 1
            offenders.append(f"line {file_line}: op.{node.func.attr}(...)")
    return offenders


def test_upgrade_never_calls_op_mutation_methods_directly():
    """Every op.add_column / op.create_index / op.create_foreign_key call in
    upgrade() must go through a guard helper (_add_column_if_missing /
    _create_index_if_missing / _create_fk_if_missing), never call `op`
    directly - see the module-level comment above for why. Fails naming the
    exact offending statement and line if a bare call is found."""
    module = _load_migration_0002()
    offenders = _bare_op_calls(module.upgrade, BANNED_BARE_CALLS_IN_UPGRADE)
    assert not offenders, (
        "upgrade() must route every add_column/create_index/create_foreign_key call "
        "through a guard helper (_add_column_if_missing / _create_index_if_missing / "
        "_create_fk_if_missing) instead of calling op directly - on a database the "
        "unfrozen migration 0001 created after plan 1's model changes these already "
        "exist, so a bare call here raises DuplicateColumn (or the index/FK "
        "equivalent). Unguarded call(s) found:\n"
        + "\n".join(offenders)
    )


def test_downgrade_never_calls_op_drop_methods_directly():
    """Symmetrical to test_upgrade_never_calls_op_mutation_methods_directly:
    every op.drop_column / op.drop_index / op.drop_constraint call in
    downgrade() must go through a guard helper (_drop_column_if_exists /
    _drop_index_if_exists / _drop_constraint_if_exists), never call `op`
    directly - a bare drop can be reached on a database where the thing is
    already gone, and would fail with "does not exist". Fails naming the exact offending
    statement and line if a bare call is found."""
    module = _load_migration_0002()
    offenders = _bare_op_calls(module.downgrade, BANNED_BARE_CALLS_IN_DOWNGRADE)
    assert not offenders, (
        "downgrade() must route every drop_column/drop_index/drop_constraint call "
        "through a guard helper (_drop_column_if_exists / _drop_index_if_exists / "
        "_drop_constraint_if_exists) instead of calling op directly - a bare drop can "
        "fail with 'does not exist' on a database where upgrade() correctly skipped "
        "creating the thing. Unguarded call(s) found:\n"
        + "\n".join(offenders)
    )


# ---------------------------------------------------------------------------
# Plan 2a task 1: migration 0001 is frozen. It no longer builds tables from the
# live models, so its columns can now be read from its own DDL, and every model
# table can be accounted for - not only the six tables task 4 of plan 1 pinned.
# ---------------------------------------------------------------------------


def _is_live_model_module(name: str) -> bool:
    """sqlmodel or app.models, or anything under either."""
    return any(name == root or name.startswith(f"{root}.") for root in ("sqlmodel", "app.models"))


def _live_model_dependencies(source: str) -> list[str]:
    """What in a migration's source ties it to the live models: an import of
    app.models or sqlmodel in any form, or a create_all() call. `from X import
    Y` counts as both X and X.Y, which is how `from app import models` is caught.
    The first version of this guard missed `from app.models.core import ...`,
    `import app.models` and sqlmodel (plan 2a follow-ups)."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names if _is_live_model_module(alias.name)]
        elif isinstance(node, ast.ImportFrom) and node.module:
            dotted = [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
            found += [name for name in dotted if _is_live_model_module(name)]
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "create_all":
                found.append("create_all()")
    return found


def test_migration_0001_does_not_depend_on_the_live_models():
    assert _live_model_dependencies(MIGRATION_0001_PATH.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "source",
    [
        "from app.models import Zone",
        "from app import models",
        "from app.models.core import Zone",
        "import app.models",
        "import app.models.core as core",
        "from sqlmodel import SQLModel",
        "import sqlmodel",
        "SQLModel.metadata.create_all(connection)",
    ],
)
def test_the_frozen_migration_guard_catches_every_form(source):
    assert _live_model_dependencies(source), source


def test_the_frozen_migration_guard_allows_what_0001_uses():
    source = "import sqlalchemy as sa\nfrom alembic import op\nfrom pathlib import Path\n"
    assert _live_model_dependencies(source) == []


def test_frozen_0001_creates_exactly_the_0001_era_tables():
    assert set(_columns_created_by_0001()) == TABLES_0001


def test_frozen_0001_agrees_with_the_pinned_pre_plan_1_columns():
    """PRE_EXISTING_COLUMNS_BY_TABLE was pinned by hand in plan 1; the capture
    must reproduce it exactly, which cross-checks both."""
    parsed = _columns_created_by_0001()
    for table, columns in PRE_EXISTING_COLUMNS_BY_TABLE.items():
        assert parsed[table] == columns, table


def test_frozen_0001_sql_splits_into_statements():
    module = _load_migration_0001()
    sql = SCHEMA_0001_SQL.read_text(encoding="utf-8")
    statements = module._statements(sql)
    assert statements and all(s.rstrip().endswith(";") for s in statements)
    assert sum(s.startswith("CREATE TABLE") for s in statements) == len(TABLES_0001)
    assert set(module._tables(sql)) == TABLES_0001
    assert "%" not in sql, "exec_driver_sql would treat % as a placeholder"


def test_frozen_0001_refuses_a_dollar_quoted_body():
    module = _load_migration_0001()
    with pytest.raises(ValueError, match="dollar-quoted"):
        module._statements("CREATE FUNCTION f() RETURNS int AS $$ SELECT 1; $$ LANGUAGE sql;\n")


def test_frozen_0001_refuses_sql_that_stops_inside_a_statement():
    module = _load_migration_0001()
    with pytest.raises(ValueError, match="middle of a statement"):
        module._statements("CREATE TABLE public.t (\n    id integer\n);\nCREATE TABLE public.u (\n")


def test_frozen_0001_skips_comments_and_blank_lines():
    module = _load_migration_0001()
    sql = (
        "-- a comment\n\nCREATE TABLE public.t (\n    id integer\n);\n"
        "  -- an indented comment\nALTER TABLE public.t OWNER TO spl;\n"
    )
    assert module._statements(sql) == [
        "CREATE TABLE public.t (\n    id integer\n);",
        "ALTER TABLE public.t OWNER TO spl;",
    ]


def _all_created_columns() -> dict[str, set[str]]:
    created: dict[str, set[str]] = {}
    sources = [_columns_created_by_0001(), _added_columns_by_table()]
    sources += [_columns_created_by_create_table(path) for path in LATER_CREATE_TABLE_MIGRATIONS]
    sources += [_columns_added_by_add_column(path) for path in LATER_ADD_COLUMN_MIGRATIONS]
    for source in sources:
        for table, columns in source.items():
            created.setdefault(table, set()).update(columns)
    return created


def test_every_model_column_is_created_by_a_migration():
    created = _all_created_columns()
    for table_name, table in SQLModel.metadata.tables.items():
        model_columns = set(table.columns.keys())
        assert table_name in created, f"no migration creates table {table_name}"
        assert model_columns == created[table_name], (
            f"{table_name}: on the model but created by no migration: "
            f"{sorted(model_columns - created[table_name])}; created but not on the model: "
            f"{sorted(created[table_name] - model_columns)}"
        )


def test_migration_0005_adds_exactly_the_2c4_columns():
    """Spec 2026-10-01 section 9.1: one node column, three session columns."""
    added = _columns_added_by_add_column(MIGRATIONS_DIR / "0005_node_lifecycle_and_session_card.py")
    assert added == {
        "nodes": {"retired_at"},
        "sessions": {"card_kind", "tag_plate", "tag_mismatch"},
    }


def test_migration_0007_adds_exactly_the_4d_columns():
    """Plan 4d decision 1: the gate-integration columns, nothing else."""
    assert _columns_added_by_add_column(MIGRATIONS_DIR / "0007_gate_integration.py") == {
        "sessions": {
            "plate_in_readable", "plate_in_issues", "plate_in_source",
            "plate_out_readable", "plate_out_issues",
            "exit_hold_reason", "exit_capture_missing",
            "appearance_verdict", "appearance_score",
            "released_by", "released_by_sim", "released_at",
        },
        "detections": {"origin", "recognition_id", "plate_issues"},
        "recognitions": {"sent_gate_id", "sent_direction", "sent_event_id", "sent_session_id"},
    }


def test_migration_0006_creates_the_recognition_tables():
    """Plan 4c: exactly the two recognition tables, with the columns of the spec."""
    created = _columns_created_by_create_table(MIGRATIONS_DIR / "0006_recognitions.py")
    assert created == {
        "recognitions": {
            "id", "created_at", "uploaded_by", "image_ref", "original_name", "model_set",
            "analysis", "embeddings", "plate_norm", "plate_conf", "vehicle_class",
            "vehicle_type", "color", "label_plate", "label_line_type", "label_class",
            "label_type", "label_color", "label_unusable", "labelled_by", "labelled_at",
        },
        "recognition_settings": {"id", "values", "updated_at", "updated_by"},
    }
