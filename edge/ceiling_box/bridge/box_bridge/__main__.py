"""python -m box_bridge --config config.yaml, run where .env is."""

import argparse
import logging
import signal
import socket
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
import yaml
from pydantic import ValidationError

from .camera import MIN_TEXTURE_SHARE, ChangeDetector, load_references
from .config import BridgeConfig, Secrets, load_config
from .mqtt import MqttPublisher
from .pipeline import Occasionally, Pipeline
from .server import PATH, create_app
from .store import Store

log = logging.getLogger("box_bridge")

TICK_S = 1.0
PURGE_EVERY_S = 24 * 60 * 60
PURGE_RETRY_S = 60 * 60
#: Longer than the box ever stays quiet, so it keeps one connection.
KEEP_ALIVE_S = 30
#: What uvicorn gives a request still running at shutdown: longer than a body may
#: take (server.BODY_TIMEOUT_S), so a stalled upload ends by itself and is not
#: cancelled with a traceback.
SHUTDOWN_GRACE_S = 5


class StartupError(Exception):
    """A setup the bridge cannot run with. The message is for the person at the
    console and holds no secret."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _fields(error: ValidationError) -> str:
    """Which fields are wrong and why, without what was in them."""
    return "; ".join(
        f"{'.'.join(map(str, item['loc'])) or 'the file'}: {item['msg']}"
        for item in error.errors(include_input=False, include_url=False)
    )


def _config(path: Path) -> BridgeConfig:
    try:
        return load_config(path)
    except OSError as error:
        raise StartupError(f"cannot read {path}: {error.strerror}") from None
    except yaml.MarkedYAMLError as error:
        line = f" at line {error.problem_mark.line + 1}" if error.problem_mark else ""
        raise StartupError(f"{path} is not YAML: {error.problem}{line}") from None
    except ValidationError as error:
        raise StartupError(f"wrong {path}: {_fields(error)}") from None
    except (yaml.YAMLError, ValueError) as error:
        raise StartupError(f"cannot read {path}: {' '.join(str(error).split())}") from None


def _secrets() -> Secrets:
    where = Path.cwd() / ".env"
    try:
        return Secrets()
    except ValidationError as error:
        raise StartupError(f"wrong secrets (environment or {where}): {_fields(error)}") from None
    except (OSError, ValueError) as error:  # e.g. a .env that is not UTF-8
        raise StartupError(f"cannot read {where}: {type(error).__name__}") from None


def detector_for(config: BridgeConfig) -> ChangeDetector | None:
    """The camera branch, or None when the sonar has to work alone."""
    folder = config.data_dir / "references"
    references = load_references(folder)
    if not references:
        log.warning("no reference photos in %s: running with the sonar only", folder)
        return None
    detector = ChangeDetector(references, config)
    if detector.texture_share < MIN_TEXTURE_SHARE:
        log.error(
            "the floor in the reference photos is too smooth (texture in %.0f%% of the bay, "
            "%.0f%% needed): an empty bay would read unknown and a car could read free. "
            "Paint or tape markings on the floor, then take new reference photos. Running "
            "with the sonar only",
            100 * detector.texture_share,
            100 * MIN_TEXTURE_SHARE,
        )
        return None
    return detector


def run_ticks(
    pipeline: Pipeline,
    store: Store,
    stop: threading.Event,
    clock: Callable[[], float] = time.monotonic,
    every_s: float = TICK_S,
) -> None:
    """Until `stop`: tick the pipeline every second, and purge now and daily, or
    in an hour after a purge that failed. A fault is logged and the next round
    goes on."""
    tick_failures, purge_failures = Occasionally(clock), Occasionally(clock)
    purge_at = clock()
    while not stop.is_set():
        if clock() >= purge_at:
            try:
                store.purge(_utc_now())
                purge_at = clock() + PURGE_EVERY_S
            except Exception:
                purge_at = clock() + PURGE_RETRY_S
                if purge_failures.due():
                    log.exception("could not purge old data; trying again in an hour")
        try:
            pipeline.tick()
        except Exception:
            if tick_failures.due():
                log.exception("the timer failed; it goes on")
        stop.wait(every_s)


def _listen(port: int) -> socket.socket:
    """Taken before the broker is told anything, so that a second bridge on this
    PC stops here instead of taking over the first one's connections."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # On Windows the option would let two programs share the port.
    if sys.platform != "win32":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("0.0.0.0", port))
    except OSError as error:
        sock.close()
        raise StartupError(f"cannot listen on port {port}: {error.strerror}") from None
    return sock


def server_for(app) -> uvicorn.Server:
    return uvicorn.Server(
        uvicorn.Config(
            app,
            lifespan="off",
            log_config=None,
            log_level="warning",
            access_log=False,
            timeout_keep_alive=KEEP_ALIVE_S,
            timeout_graceful_shutdown=SHUTDOWN_GRACE_S,
        )
    )


def _serve(config: BridgeConfig) -> None:
    """Run until Ctrl+C."""
    secrets = _secrets()
    try:
        detector = detector_for(config)
        store = Store(config.data_dir)
    except (OSError, ValueError) as error:
        raise StartupError(f"cannot use the data in {config.data_dir}: {error}") from None
    sock = _listen(config.http_port)
    publisher = MqttPublisher(config, secrets, lambda node_id: pipeline.reconnected(node_id))
    pipeline = Pipeline(config, publisher, detector, store, time.monotonic, _utc_now)
    server = server_for(create_app(pipeline, config, secrets.box_token))
    stop = threading.Event()
    ticker = threading.Thread(target=run_ticks, args=(pipeline, store, stop), daemon=True)
    # uvicorn raises the signal again once it has shut down. These two would then
    # end the process on the spot, with nothing said to the broker.
    for name in ("SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.default_int_handler)
    try:
        publisher.start()
        ticker.start()
        log.info(
            "listening on 0.0.0.0:%d: the box posts to http://<this PC>:%d%s",
            config.http_port,
            config.http_port,
            PATH,
        )
        server.run(sockets=[sock])
    except KeyboardInterrupt:
        pass
    finally:
        log.info("stopping")
        stop.set()
        if ticker.is_alive():
            ticker.join(timeout=5)
        publisher.stop()
        sock.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m box_bridge", description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # It warns about a malformed body with bytes from it.
    logging.getLogger("python_multipart").setLevel(logging.ERROR)
    try:
        _serve(_config(args.config))
    except KeyboardInterrupt:  # while starting, or a second one while stopping
        pass
    except StartupError as error:
        print(f"box_bridge: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
