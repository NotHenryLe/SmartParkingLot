"""The hourly sweep's summary line - spec 2026-09-18 section 3.4.

The close loop isolates failures, so the scheduler job never fails and never
escalates; the sweep's own summary must therefore say when sessions failed. The
loop itself is stubbed here - db_scenarios/sim_reset.py runs it on a database.
"""

import asyncio
import logging

import pytest

from app.services import session_engine


@pytest.mark.parametrize(
    ("closed", "failed", "level"),
    [(2, 1, logging.WARNING), (3, 0, logging.INFO)],
    ids=["some failed", "all closed"],
)
def test_the_summary_is_a_warning_when_sessions_failed(monkeypatch, caplog, closed, failed, level):
    async def close_loop(session, entered_before):
        return closed, failed

    monkeypatch.setattr(session_engine, "_close_open_sim_sessions", close_loop)
    with caplog.at_level(logging.INFO, logger=session_engine.log.name):
        assert asyncio.run(session_engine.sweep_open_sim_sessions(None)) == closed
    [record] = [r for r in caplog.records if r.getMessage() == "open simulated sessions closed"]
    assert record.levelno == level


def test_a_sweep_with_nothing_to_close_logs_nothing(monkeypatch, caplog):
    async def close_loop(session, entered_before):
        return 0, 0

    monkeypatch.setattr(session_engine, "_close_open_sim_sessions", close_loop)
    with caplog.at_level(logging.INFO, logger=session_engine.log.name):
        assert asyncio.run(session_engine.sweep_open_sim_sessions(None)) == 0
    assert not [r for r in caplog.records if r.getMessage() == "open simulated sessions closed"]
