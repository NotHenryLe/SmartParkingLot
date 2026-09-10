"""Structured-logging call sites must not collide with LogRecord attributes.

Regression. `log.info("alert", extra={"message": ...})` raises KeyError inside
logging.Logger.makeRecord, because `message` is a reserved LogRecord attribute.
That killed raise_alert, which killed sweep_offline and sweep_abandoned on every
scheduler tick - so nodes were never marked offline and slots never went
UNKNOWN. The board went on reporting ten free slots after every node had died,
which is the single failure mode doc 06 rule 3 exists to prevent.

The scheduler caught and logged the exception, exactly as designed, and the
system kept running while two safety sweeps were dead. A permanently-failing
background job is therefore worth testing for directly, not just guarding.
"""

import ast
import logging
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "app"

#: Set by logging.Logger.makeRecord itself. Passing any of these through
#: `extra=` is an immediate KeyError, not a silently ignored field.
RESERVED = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "message", "asctime", "taskName",
}


def _extra_keys(path: Path):
    """Every literal key passed via `extra={...}` in one module."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg != "extra" or not isinstance(keyword.value, ast.Dict):
                continue
            for key in keyword.value.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    yield key.value, node.lineno


def test_reserved_name_really_does_raise():
    """Pins the behaviour this whole file guards against, so the rule cannot be
    dismissed later as cargo cult."""
    logger = logging.getLogger("spl.test.reserved")
    with pytest.raises(KeyError):
        logger.info("boom", extra={"message": "this collides"})


@pytest.mark.parametrize(
    "module", sorted(APP.rglob("*.py")), ids=lambda p: str(p.relative_to(APP))
)
def test_no_log_extra_uses_a_reserved_name(module: Path):
    offenders = [
        (key, line) for key, line in _extra_keys(module) if key in RESERVED
    ]
    assert not offenders, (
        f"{module.relative_to(APP)} passes reserved LogRecord attribute(s) through "
        f"extra=, which raises KeyError at call time: {offenders}"
    )


def test_every_alert_can_actually_be_logged():
    """Exercises the exact call raise_alert makes, for every alert kind, without
    needing a database - the failure was in logging, not in persistence."""
    from sp_schemas.enums import AlertKind, AlertSeverity

    logger = logging.getLogger("spl.test.alerts")
    for kind in AlertKind:
        for severity in AlertSeverity:
            logger.info(
                "alert",
                extra={
                    "kind": kind.value,
                    "severity": severity.value,
                    "alert_message": "a message containing anything at all",
                },
            )
