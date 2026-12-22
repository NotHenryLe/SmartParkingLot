"""Stand-ins for the broker and the clock, and a driver that plays the box."""

from datetime import UTC, datetime, timedelta

from box_bridge.pipeline import Pipeline, Report

#: The five sonar samples of a report: a car roof, and the bare floor.
CAR_MM = [1150] * 5
EMPTY_MM = [2600] * 5


class FakeClock:
    """Seconds that pass only when told to, read as the pipeline's clock and now."""

    def __init__(self) -> None:
        self.seconds = 0.0

    def __call__(self) -> float:
        return self.seconds

    def now(self) -> datetime:
        return datetime(2026, 12, 22, 8, 0, tzinfo=UTC) + timedelta(seconds=self.seconds)


class FakePublisher:
    """Keeps every message in the order it was published, as (kind, node_id, message)."""

    def __init__(self) -> None:
        self.log: list[tuple] = []

    def health(self, node_id, message) -> None:
        self.log.append(("health", node_id, message))

    def readings(self, message) -> None:
        self.log.append(("readings", message.node_id, message))

    def slots(self, message) -> None:
        self.log.append(("slots", message.node_id, message))

    def clear(self) -> None:
        self.log.clear()

    @property
    def readings_sent(self) -> list:
        return [message for kind, _, message in self.log if kind == "readings"]

    @property
    def slots_sent(self) -> list:
        return [message for kind, _, message in self.log if kind == "slots"]


class Box:
    """The box as the pipeline sees it. It numbers its reports, and its uptime is
    the clock's."""

    #: keep_reporting sends a report this often.
    EVERY_S = 2

    def __init__(self, pipeline: Pipeline, published: FakePublisher, clock: FakeClock) -> None:
        self.pipeline, self.published, self.clock = pipeline, published, clock
        self._seq = 0
        self._last: dict = {}

    def report(self, samples, photo=None, seq=None, uptime_s=None, mode="demo", battery_mv=3900):
        self._seq = self._seq + 1 if seq is None else seq
        self._last = {"samples": samples, "photo": photo, "mode": mode, "battery_mv": battery_mv}
        return self.pipeline.handle(
            Report(
                box_id="box-1",
                seq=self._seq,
                mode=mode,
                samples_mm=tuple(samples),
                battery_mv=battery_mv,
                rssi=-60,
                uptime_s=100 + int(self.clock()) if uptime_s is None else uptime_s,
                fw_version="box-0.1",
                photo=photo,
            )
        )

    def advance(self, seconds: float) -> None:
        self.clock.seconds += seconds

    def tick(self) -> None:
        self.pipeline.tick()

    def settle(self, samples, **report) -> None:
        """Two reports 2 s apart: enough to confirm FREE or OCCUPIED."""
        self.report(samples, **report)
        self.advance(self.EVERY_S)
        self.report(samples, **report)

    def keep_reporting(self, seconds: int) -> None:
        """Seconds of the last report over again, with the bridge ticking every second."""
        for second in range(1, seconds + 1):
            self.advance(1)
            if second % self.EVERY_S == 0:
                self.report(**self._last)
            self.tick()

    def states(self) -> list[tuple]:
        """Every published state as (node, state, distance in mm or fill ratio)."""
        found = []
        for kind, node_id, message in self.published.log:
            if kind == "readings":
                found += [(node_id, r.raw_state.value, r.distance_mm) for r in message.readings]
            elif kind == "slots":
                found += [(node_id, s.state.value, s.fill_ratio) for s in message.slots]
        return found

    def last(self, node_id: str) -> str:
        return [state for node, state, _ in self.states() if node == node_id][-1]

    def health(self, node_id: str | None = None) -> list:
        return [
            message
            for kind, node, message in self.published.log
            if kind == "health" and node_id in (None, node)
        ]

    def last_health(self, node_id: str):
        return self.health(node_id)[-1]

    def count_online(self, node_id: str | None = None) -> int:
        return sum(message.online for message in self.health(node_id))

    def count_offline(self, node_id: str | None = None) -> int:
        return sum(not message.online for message in self.health(node_id))

    def nodes_heard(self) -> set[str]:
        """The nodes anything was published for."""
        return {node_id for _, node_id, _ in self.published.log}
