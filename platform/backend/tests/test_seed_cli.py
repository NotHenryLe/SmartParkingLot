"""The seed's command line - spec 2026-09-19 section 2.4.

`--site-only` is how a geometry change reaches a live database. It must run
seed_site alone: the fleet step can abort a re-run, and the fee-policy step
must never overwrite an operator's edits.
"""

import pytest

from scripts import seed

STEPS = (
    "reset",
    "seed_lot",
    "seed_site",
    "seed_fee_policies",
    "seed_fleet",
    "ensure_topology",
    "generate",
)


class _Session:
    """Stands in for sqlalchemy's Session: a context manager that records commits."""

    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def commit(self):
        self.calls.append("commit")


@pytest.fixture
def calls(monkeypatch):
    recorded = []
    monkeypatch.setattr(seed, "create_engine", lambda url: object())
    monkeypatch.setattr(seed, "Session", lambda engine: _Session(recorded))
    for name in STEPS:
        monkeypatch.setattr(
            seed, name, lambda *args, _name=name, **kwargs: recorded.append(_name) or []
        )
    return recorded


def test_site_only_runs_seed_site_alone_then_commits(calls):
    assert seed.main(["--site-only"]) == 0
    assert calls == ["seed_site", "commit"]


def test_a_plain_seed_still_runs_every_step_in_order(calls):
    assert seed.main([]) == 0
    assert calls == [
        "seed_lot",
        "seed_site",
        "seed_fee_policies",
        "seed_fleet",
        "commit",
        "ensure_topology",
        "generate",
    ]


def test_site_only_refuses_reset(calls):
    with pytest.raises(SystemExit):
        seed.main(["--site-only", "--reset"])
    assert calls == []
