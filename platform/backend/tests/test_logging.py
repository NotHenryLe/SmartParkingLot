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
import io
import json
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


def test_reserved_name_really_does_raise(caplog):
    """Pins the behaviour this whole file guards against, so the rule cannot be
    dismissed later as cargo cult.

    makeRecord only runs once the logger is enabled for the level, so the level
    is set here rather than inherited from root - which stays at WARNING unless
    some other test module happened to import app.main first."""
    logger = logging.getLogger("spl.test.reserved")
    with caplog.at_level(logging.INFO, logger=logger.name), pytest.raises(KeyError):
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


def test_every_alert_can_actually_be_logged(caplog):
    """Exercises the exact call raise_alert makes, for every alert kind, without
    needing a database - the failure was in logging, not in persistence. INFO is
    enabled explicitly for the same reason as above: otherwise the call can
    return before makeRecord and pass without testing anything."""
    from sp_schemas.enums import AlertKind, AlertSeverity

    logger = logging.getLogger("spl.test.alerts")
    caplog.set_level(logging.INFO, logger=logger.name)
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


# --- Bearer tokens must not reach the log -------------------------------------
#
# The browser WebSocket API cannot set an Authorization header, so /ws/admin
# takes its JWT as ?token=. uvicorn logs every handshake with the full path and
# query string, so without redaction each admin connect (and each refused
# reconnect) wrote a live bearer token to stdout.

#: Shaped like a real access token; the value only has to be recognisable.
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIiwidHlwZSI6ImFjY2VzcyJ9.c2lnbmF0dXJlLXZhbHVl"
CLIENT = "172.18.0.1:51234"


@pytest.fixture
def app_log():
    """Root logging exactly as the app configures it; returns the JSON lines.

    The handler configure_logging builds is kept, filters and formatter included,
    and only pointed at a buffer: a stdout bound during fixture setup is not the
    stream capsys reads during the test. Restores the previous handlers and
    level, because root logging is process-wide and every later test would
    inherit them.
    """
    from app.core.logging import configure_logging

    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    configure_logging("INFO")
    (handler,) = root.handlers
    buffer = io.StringIO()
    handler.setStream(buffer)
    try:
        yield lambda: [json.loads(line) for line in buffer.getvalue().splitlines()]
    finally:
        root.handlers[:] = handlers
        root.setLevel(level)


# The format strings are uvicorn's own (websockets, websockets-sansio and
# wsproto all log the handshake this way on uvicorn.error; HTTP requests go
# through uvicorn.access).
@pytest.mark.parametrize(
    ("logger", "fmt", "args", "want"),
    [
        (
            "uvicorn.error",
            '%s - "WebSocket %s" 403',
            (CLIENT, f"/ws/admin?token={JWT}"),
            f'{CLIENT} - "WebSocket /ws/admin?token=[REDACTED]" 403',
        ),
        (
            "uvicorn.error",
            '%s - "WebSocket %s" [accepted]',
            (CLIENT, f"/ws/admin?token={JWT}"),
            f'{CLIENT} - "WebSocket /ws/admin?token=[REDACTED]" [accepted]',
        ),
        (
            "uvicorn.access",
            '%s - "%s %s HTTP/%s" %d',
            (CLIENT, "GET", f"/ws/admin?token={JWT}&probe=1", "1.1", 403),
            f'{CLIENT} - "GET /ws/admin?token=[REDACTED]&probe=1 HTTP/1.1" 403',
        ),
        (
            "uvicorn.error",
            '%s - "WebSocket %s" 403',
            (CLIENT, f"/ws/admin?v=2&token={JWT}"),
            f'{CLIENT} - "WebSocket /ws/admin?v=2&token=[REDACTED]" 403',
        ),
    ],
    ids=["ws-refused", "ws-accepted", "http-access-keeps-other-params", "token-not-first"],
)
def test_token_query_parameter_is_redacted(app_log, logger, fmt, args, want):
    logging.getLogger(logger).info(fmt, *args)

    lines = app_log()
    assert [line["msg"] for line in lines] == [want]
    assert JWT not in json.dumps(lines)


def test_lines_without_a_token_pass_through_unchanged(app_log):
    logging.getLogger("uvicorn.error").info(
        '%s - "WebSocket %s" [accepted]', CLIENT, "/ws/public/availability"
    )
    logging.getLogger("app.api.auth").info("refresh token rejected", extra={"user_id": 7})

    lines = app_log()
    assert [line["msg"] for line in lines] == [
        f'{CLIENT} - "WebSocket /ws/public/availability" [accepted]',
        "refresh token rejected",
    ]
    assert lines[1]["user_id"] == 7
