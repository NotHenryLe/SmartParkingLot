"""Structured JSON logging - NFR-12.

One line of JSON per record, so `docker compose logs` can be piped straight into
jq during the 72 h soak test instead of being read by eye.
"""

import json
import logging
import re
import sys
from datetime import datetime, timezone

_RESERVED = {
    "args", "asctime", "created", "exc_info", "exc_text", "filename", "funcName",
    "levelname", "levelno", "lineno", "module", "msecs", "message", "msg", "name",
    "pathname", "process", "processName", "relativeCreated", "stack_info",
    "thread", "threadName", "taskName",
}


#: The value of a `token` query parameter, up to the next parameter, space or
#: closing quote of the request line.
_TOKEN_PARAM = re.compile(r'([?&]token=)[^&#\s"]+')


class RedactTokens(logging.Filter):
    """Blanks `?token=` values before a record is written.

    /ws/admin authenticates with a query parameter, because the browser
    WebSocket API cannot set an Authorization header, and uvicorn logs every
    handshake and request with its full query string. On the handler rather than
    on the uvicorn loggers: a logger's filters never see records propagated from
    its children, while every record the app writes passes through this handler.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = _TOKEN_PARAM.sub(r"\1[REDACTED]", message)
        if redacted != message:
            record.msg, record.args = redacted, None
        return True


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        # Anything passed via logger.info("...", extra={...}) rides along.
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JSONFormatter())
    handler.addFilter(RedactTokens())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    # uvicorn brings its own handlers; make them use ours so every line is JSON.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    logging.getLogger("aiosqlite").setLevel("WARNING")
    logging.getLogger("sqlalchemy.engine").setLevel("WARNING")
