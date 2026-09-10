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

from sp_schemas import api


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
