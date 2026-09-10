"""Every list handler's response model must validate against its own table row.

The pattern throughout app/api is:

    item = SomeOut.model_validate(row)   # row is the SQLModel table object
    item.joined_field = value_from_join  # filled in afterwards

which fails at the first line if `joined_field` is required. In Pydantic a
nullable annotation does NOT imply a default: `str | None` with no `= None` is
required and merely accepts null. AuditOut.username was declared that way and
made every audit page a 500 - the page FR-8.11 exists to provide.

This test builds a stub exposing exactly the columns each table has, and asserts
the response model accepts it. That is precisely what the handlers do, so a
field added to a response model without either a column or a default fails here
rather than in production.
"""

from enum import Enum

import pytest
from sp_schemas import api

from app import models

#: (response model, table model). Only pairs where a handler validates one
#: directly from the other.
PAIRS = [
    (api.AuditOut, models.AuditLog),
    (api.AlertOut, models.Alert),
    (api.SessionOut, models.ParkingSession),
    (api.VehicleOut, models.Vehicle),
    (api.CardOut, models.Card),
    (api.NodeOut, models.Node),
    (api.ZoneOut, models.Zone),
    (api.SlotOut, models.Slot),
    (api.UserOut, models.User),
    (api.FeePolicyOut, models.FeePolicy),
    (api.SlotHistoryPoint, models.SlotEvent),
    (api.NodeHealthPoint, models.NodeHealthRow),
]

#: Only for fields whose type alone cannot produce an acceptable value - the
#: response models constrain these with a pattern or an exact length. Keyed by
#: name, so it must contain nothing ambiguous: `id` is an int on Alert and a
#: string on Node, `kind` is a NodeKind on one table and an AlertKind on
#: another. Everything else is derived from the annotation.
SAMPLES: dict[str, object] = {
    "color_hex": "#B7BCC0",
    "currency": "VND",
    "plate_norm": "51K12345",
}


def _by_type(annotation):
    """A plausible value for a column the SAMPLES table does not name.

    Nullable columns get None, which is the interesting case; non-nullable ones
    get a value of the right type, because feeding None to a non-nullable column
    would test the stub rather than the model.
    """
    text = str(annotation)
    if "None" in text:
        return None
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return next(iter(annotation)).value
    if "bool" in text:
        return False
    if "datetime" in text:
        return "2026-09-07T08:00:00Z"
    if "float" in text:
        return 0.5
    if "int" in text:
        return 0
    if "UUID" in text:
        return "0192f0c1-0000-7000-8000-000000000001"
    if "dict" in text or "list" in text:
        return None
    return "x"


def _stub(table_model):
    """An object exposing exactly the columns the table declares, and nothing
    else - the same surface a real ORM row presents."""
    values = {}
    for field, info in table_model.model_fields.items():
        values[field] = SAMPLES.get(field, _by_type(info.annotation))

    # A primary key is declared `int | None` because it is unset before the
    # insert, but a row read back from the database always has one. Leaving it
    # None would test a row that cannot exist.
    for column in table_model.__table__.primary_key.columns:
        if values.get(column.name) is None:
            values[column.name] = 1 if "INT" in str(column.type).upper() else "x"

    for column in table_model.__table__.columns:
        values.setdefault(column.name, SAMPLES.get(column.name))
    return type("Row", (), values)()


@pytest.mark.parametrize(
    "response_model,table_model", PAIRS, ids=[p[0].__name__ for p in PAIRS]
)
def test_response_model_validates_from_its_table_row(response_model, table_model):
    instance = response_model.model_validate(_stub(table_model))
    assert instance is not None


@pytest.mark.parametrize(
    "response_model,table_model", PAIRS, ids=[p[0].__name__ for p in PAIRS]
)
def test_fields_absent_from_the_table_are_optional(response_model, table_model):
    """Anything the response model adds on top of the table is, by definition,
    filled in after validation and therefore must not be required."""
    columns = set(table_model.model_fields) | {
        c.name for c in table_model.__table__.columns
    }
    required_extras = [
        field
        for field, info in response_model.model_fields.items()
        if field not in columns and info.is_required()
    ]
    assert not required_extras, (
        f"{response_model.__name__}: {required_extras} are not columns of "
        f"{table_model.__name__} and are required, so model_validate(row) will "
        "raise before the handler can populate them."
    )
