"""What still uses a node, in words, and the order nodes are listed in - spec
2026-10-01 sections 2.1 and 4. Pure: the API and the seed share these."""

from datetime import UTC, datetime
from types import SimpleNamespace as Row

import pytest

from app.services.node_lifecycle import describe_users, in_use_message, sort_key


@pytest.mark.parametrize(
    ("zone_ids", "slot_codes", "words"),
    [
        ([], [], None),
        ([1], [], "zone 1"),
        ([1, 2], [], "zones 1 and 2"),
        ([1, 2, 3], [], "zones 1, 2 and 3"),
        ([], ["M1-01"], "1 active slot (M1-01)"),
        ([], ["M1-01", "M1-02", "M1-03"], "3 active slots (M1-01, M1-02, M1-03)"),
        (
            [],
            [f"M1-{number:02d}" for number in range(1, 11)],
            "10 active slots (M1-01, M1-02, M1-03, …)",
        ),
        ([1], ["M1-01"], "zone 1 and 1 active slot (M1-01)"),
    ],
)
def test_what_uses_a_node_is_said_in_words(zone_ids, slot_codes, words):
    assert describe_users(zone_ids, slot_codes) == words


def test_the_refusal_names_the_node_and_what_to_do():
    assert in_use_message("zone-m-1", "zones 1 and 2") == (
        "Node zone-m-1 is used by zones 1 and 2. "
        "Point them at another node or deactivate them first."
    )


def test_nodes_needing_attention_come_first_and_retired_ones_last():
    seen = datetime(2026, 10, 1, tzinfo=UTC)
    nodes = [
        Row(id="a-online", online=True, last_seen=seen, retired_at=None),
        Row(id="b-unseen", online=False, last_seen=None, retired_at=None),
        Row(id="c-offline", online=False, last_seen=seen, retired_at=None),
        Row(id="a-retired", online=False, last_seen=seen, retired_at=seen),
        Row(id="d-offline", online=False, last_seen=seen, retired_at=None),
    ]
    assert [node.id for node in sorted(nodes, key=sort_key)] == [
        "c-offline", "d-offline", "b-unseen", "a-online", "a-retired",
    ]
