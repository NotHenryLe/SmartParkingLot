"""Where a recognition's photo came from, and which vehicle and plate it is about.

Plan 5b:

- recognitions: origin (upload, or a gate camera; default upload), and subject_vehicle and
  subject_plate (decision 9). uq_recognitions_camera_event lets one event have one camera
  photo, however often the gate sends it.

An upload already sent to a gate was judged on its main vehicle, the first one, so it gets
subject_vehicle 0: empty would mean no vehicle was chosen.

The downgrade first removes the two plate issues 0008's code does not know, because it
answers 500 on them. Camera photos then look like uploads.

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=32)


DETECTION_ORIGIN = ("camera", "upload")
NEW_PLATE_ISSUES = "array['plate_not_on_vehicle', 'several_plates']"
ISSUE_COLUMNS = (
    ("sessions", "plate_in_issues"),
    ("sessions", "plate_out_issues"),
    ("detections", "plate_issues"),
)


def upgrade() -> None:
    op.add_column(
        "recognitions",
        sa.Column(
            "origin", _enum("detectionorigin", *DETECTION_ORIGIN), nullable=False,
            server_default="upload",
        ),
    )
    op.add_column("recognitions", sa.Column("subject_vehicle", sa.Integer(), nullable=True))
    op.add_column("recognitions", sa.Column("subject_plate", sa.Integer(), nullable=True))
    op.execute(
        "UPDATE recognitions SET subject_vehicle = 0 "
        "WHERE sent_event_id IS NOT NULL AND jsonb_array_length(analysis->'vehicles') > 0"
    )
    op.create_index(
        "uq_recognitions_camera_event", "recognitions", ["sent_event_id"], unique=True,
        postgresql_where=sa.text("origin = 'camera'"),
    )


def downgrade() -> None:
    # A column may also hold a JSON null, and removing something from that is an error. The
    # removal runs only on rows that pass the WHERE, whichever of its tests PostgreSQL does
    # first: neither is an error on a JSON null, and both are false for it.
    for table, column in ISSUE_COLUMNS:
        op.execute(
            f"UPDATE {table} SET {column} = {column} - {NEW_PLATE_ISSUES} "
            f"WHERE jsonb_typeof({column}) = 'array' AND {column} ?| {NEW_PLATE_ISSUES}"
        )

    op.drop_index("uq_recognitions_camera_event", table_name="recognitions")
    op.drop_column("recognitions", "subject_plate")
    op.drop_column("recognitions", "subject_vehicle")
    op.drop_column("recognitions", "origin")
