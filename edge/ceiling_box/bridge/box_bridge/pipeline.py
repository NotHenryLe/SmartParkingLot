"""From the boxes' reports to the platform's messages.

A box's sonar and camera are two branches here. They share the box's silence and
nothing else: neither looks at the other's result. On the platform ten boxes are one
sonar node, and the boxes of one or two zones one camera node. A node is online while
one of its boxes is heard; the bay of a box that is not is unknown.

HTTP, the timer and MQTT call in from many threads, so one lock covers every entry
point. The publisher is called under it, so it must not block or call back into the
pipeline. Photos are judged before the lock is taken and files are written after it is
let go: sixty boxes must not wait for one of them."""

import logging
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel
from sp_schemas.enums import SlotState, Source
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import (
    NodeHealth,
    SensorReading,
    SensorReadings,
    SlotObservation,
    ZoneSlots,
)

from .camera import CameraReading, ChangeDetector
from .config import PHOTO_LIMIT_S, SILENCE_LIMIT_S, BoxConfig, BridgeConfig
from .sonar import sonar_vote, valid_samples
from .store import Store
from .turns import until_turn
from .voting import NEEDED, MajorityVoter

log = logging.getLogger(__name__)

HEARTBEAT_S = 5
#: A confirmed state is sent again this often.
REPEAT_S = 60
#: The sonar needs all its votes to say UNKNOWN; the camera no more than usual.
SONAR_UNKNOWN_NEEDS = 3
CAMERA_UNKNOWN_NEEDS = NEEDED
#: While the camera has no state this many replies ask for a photo at once ...
PHOTO_ASKS = 3
#: ... and after them one in this long, so a broken camera cannot drain the box.
PHOTO_ASK_EVERY_S = 60
LOW_BATTERY_MV = 3400
#: nodes.fw_version in the platform's database.
FW_VERSION_CHARS = 32
#: A fault that lasts is logged again after this long.
WARNING_EVERY_S = 600


@dataclass(frozen=True)
class Report:
    """What the box posts."""

    box_id: str
    seq: int
    mode: Literal["demo", "saver"]
    samples_mm: tuple[int | None, ...]
    battery_mv: int | None
    rssi: int | None
    uptime_s: int
    fw_version: str
    photo: bytes | None


class Reply(BaseModel):
    """What the box is told in return."""

    mode: Literal["demo", "saver"]
    measure_s: float
    report_s: float
    threshold_mm: int
    want_photo: bool
    #: From this reply to its next measurement: its turn (turns.py).
    measure_in_ms: int


class Publisher(Protocol):
    """Sends the messages. It must not raise or block: it is called under the
    pipeline's lock, in the middle of an update."""

    def health(self, node_id: str, message: NodeHealth) -> None: ...

    def readings(self, message: SensorReadings) -> None: ...

    def slots(self, zone_id: int, message: ZoneSlots) -> None: ...


class Occasionally:
    """Lets a message through at most once every WARNING_EVERY_S."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._last: float | None = None

    def due(self) -> bool:
        at = self._clock()
        if self._last is not None and at - self._last < WARNING_EVERY_S:
            return False
        self._last = at
        return True


class _Node:
    """A login on the broker, and the branches of the boxes that share it."""

    def __init__(self, node_id: str) -> None:
        self.node_id = node_id
        self.branches: list[_Branch] = []
        self.online = False
        self.beat_at = 0.0
        #: Send the states once more with the next heartbeat: after a reconnect.
        self.resend = False


class _Branch:
    """One source of one box: its votes and what was last measured in favour."""

    def __init__(self, box: "_Box", node: _Node, source: Source, unknown_needs: int) -> None:
        self.box = box
        self.node = node
        self.source = source
        self.voter = MajorityVoter(unknown_needs)
        #: Distance in mm or fill ratio, from the last vote for the confirmed state.
        self.value: float | None = None
        self.sent_at = 0.0
        node.branches.append(self)

    def vote(self, state: SlotState | None, value: float | None) -> bool:
        """True when the confirmed state has just changed."""
        changed = self.voter.vote(state)
        if state is not None and state is self.voter.state:
            self.value = value
        return changed

    def reset(self) -> None:
        self.voter.reset()
        self.value = None

    def expire(self) -> None:
        self.voter.expire()
        self.value = None


class _Box:
    """One box: what it last said and what became of it."""

    def __init__(
        self,
        config: BoxConfig,
        store: Store,
        detector: ChangeDetector | None,
        clock: Callable[[], float],
    ) -> None:
        self.config = config
        self.store = store
        self.detector = detector
        self.sonar: _Branch | None = None
        self.camera: _Branch | None = None
        self.branches: list[_Branch] = []
        #: The latest report; None until it is heard and after it is lost.
        self.report: Report | None = None
        #: When that came. Until the first one, when the bridge started: the bay may
        #: still show what an earlier run left there.
        self.heard_at = clock()
        self.ever_heard = False
        #: When the last report with a photo came; only read for a confirmed
        #: camera state, which takes photos to reach.
        self.photo_at = 0.0
        self.photo_asks = 0
        self.photo_asked_at = 0.0
        self.battery_warning = Occasionally(clock)

    @property
    def mode(self) -> str:
        return self.report.mode if self.report else self.config.mode


class Pipeline:
    def __init__(
        self,
        config: BridgeConfig,
        publisher: Publisher,
        detectors: Mapping[str, ChangeDetector],
        stores: Mapping[str, Store],
        clock: Callable[[], float],
        now: Callable[[], datetime],
    ) -> None:
        """`clock` counts seconds for the intervals; `now` is the UTC time that
        goes on messages and rows. The detectors and stores are by box id. A box
        without a detector has no camera branch, nor has one whose zone node sends the
        camera's states itself."""
        self._config = config
        self._publisher = publisher
        self._clock = clock
        self._now = now
        self._lock = threading.Lock()
        #: What the current holder of the lock wants written once it is let go.
        self._writes: list[Callable[[], object]] = []
        self._nodes: dict[str, _Node] = {}
        self._boxes: dict[str, _Box] = {}
        for box_config in config.boxes:
            box_id = box_config.box_id
            detector = detectors.get(box_id) if box_config.camera_from == "bridge" else None
            box = self._boxes[box_id] = _Box(box_config, stores[box_id], detector, clock)
            node = self._node(box_config.sonar_node_id)
            box.sonar = _Branch(box, node, Source.ULTRASONIC, SONAR_UNKNOWN_NEEDS)
            box.branches.append(box.sonar)
            if detector is not None:
                node = self._node(box_config.zone_node_id)
                box.camera = _Branch(box, node, Source.CAMERA, CAMERA_UNKNOWN_NEEDS)
                box.branches.append(box.camera)
        self._disk_warning = Occasionally(clock)

    def _node(self, node_id: str) -> _Node:
        return self._nodes.setdefault(node_id, _Node(node_id))

    def handle(self, report: Report) -> Reply:
        """The box must be one of the config's."""
        box = self._boxes[report.box_id]
        camera: CameraReading | None = None
        if report.photo is not None and box.detector is not None:
            camera = box.detector.observe(report.photo)
        with self._update():
            self._take(box, report, camera)
            want_photo = self._ask_for_a_photo(box)
        # Last of all: its turn is counted from the reply.
        wait_s = until_turn(self._clock(), box.config.turn, self._config.measure_s)
        return Reply(
            mode=self._config.mode,
            measure_s=self._config.measure_s,
            report_s=self._config.report_s,
            threshold_mm=box.config.threshold_mm,
            want_photo=want_photo,
            measure_in_ms=round(1000 * wait_s),
        )

    def tick(self) -> None:
        """Call every second: notices the silent boxes and sends what is due."""
        with self._update():
            self._give_up_the_silent()
            for box in self._boxes.values():
                self._expire_the_camera(box)
            self._send_what_is_due()

    def reconnected(self, node_id: str) -> None:
        """Send the node's heartbeat and states again: the broker may have said it
        was offline. All goes once more 5 s later, as the backend may reconnect
        after the bridge and miss it. Nothing is sent for a node none of whose boxes
        is there."""
        with self._update():
            node = self._nodes.get(node_id)
            if node is None or not node.online:
                return
            # A box that has just fallen silent is the timer's to notice.
            missed = {b.box.config.box_id for b in node.branches if self._just_silent(b.box)}
            if all(b.box.report is None or b.box.config.box_id in missed for b in node.branches):
                return
            node.resend = False
            self._beat(node)
            for branch in node.branches:
                if branch.voter.state is not None and branch.box.config.box_id not in missed:
                    self._send_state(branch)
                    node.resend = True

    @contextmanager
    def _update(self) -> Iterator[None]:
        """Hold the lock, then write to the disk what was asked for meanwhile."""
        with self._lock:
            writes = self._writes = []
            try:
                yield
            finally:
                self._writes = []
        for write in writes:
            self._write(write)

    # --- the boxes ------------------------------------------------------------

    def _take(self, box: _Box, report: Report, camera: CameraReading | None) -> None:
        self._give_up_the_silent()
        last = box.report
        if last is not None:
            if report.uptime_s < last.uptime_s:
                self._box_restarted(box)
            elif report.seq <= last.seq:
                return  # sent twice
        box.report = report
        box.heard_at = self._clock()
        if report.photo is not None:
            box.photo_at = box.heard_at
        if last is None:
            log.info("%s is heard (firmware %s)", report.box_id, report.fw_version)
            box.ever_heard = True
            for branch in box.branches:
                branch.reset()  # its bay stays as it is until two votes agree
                if not branch.node.online:
                    branch.node.online = True
                    self._beat(branch.node)  # before any state
            self._give_up_the_silent()  # its neighbours, now that somebody listens
        # Before the heartbeat, which may repeat the state.
        self._expire_the_camera(box)
        self._warn_of_a_low_battery(box)
        self._judge(box, camera)
        self._send_what_is_due()

    def _silent(self, box: _Box) -> bool:
        return self._clock() - box.heard_at > SILENCE_LIMIT_S[box.mode]

    def _just_silent(self, box: _Box) -> bool:
        return box.report is not None and self._silent(box)

    def _give_up_the_silent(self) -> None:
        """Say so once, and forget everything they showed. A box's bay is unknown while
        its node has others to speak for; a node with none goes offline, which says the
        same of all its bays."""
        silent = [box for box in self._boxes.values() if self._silent(box)]
        for box in [box for box in silent if box.report is not None]:
            log.warning(
                "%s is silent: its bay %s is unknown", box.config.box_id, box.config.slot_code
            )
            box.report = None
            box.photo_asks = 0
            for branch in box.branches:
                branch.reset()
                self._write_event(branch, SlotState.UNKNOWN, None)
        self._name_the_never_heard(silent)
        # All is decided before anything is sent: nothing of a lost box may survive.
        gone = [
            node
            for node in self._nodes.values()
            if node.online and all(branch.box.report is None for branch in node.branches)
        ]
        for node in gone:
            node.online = node.resend = False
            for branch in node.branches:
                branch.reset()
        for node in gone:
            # No ts, as in the mock and in the last will.
            self._publisher.health(node.node_id, NodeHealth(online=False))
        for box in silent:
            for branch in box.branches:
                if branch.node.online and branch.voter.state is not SlotState.UNKNOWN:
                    branch.expire()
                    self._send_state(branch)

    def _name_the_never_heard(self, silent: list[_Box]) -> None:
        missing = [box for box in silent if not box.ever_heard]
        if missing:
            log.warning("not heard yet: %s", ", ".join(box.config.box_id for box in missing))
        for box in missing:
            box.ever_heard = True  # once is enough

    def _expire_the_camera(self, box: _Box) -> None:
        """A box can go on measuring with a dead camera. Its last state must not be
        repeated as if it were still seen."""
        camera = box.camera
        if box.report is None or camera is None:
            return
        if camera.voter.state in (None, SlotState.UNKNOWN):
            return
        limit = PHOTO_LIMIT_S[box.mode]
        if self._clock() - box.photo_at <= limit:
            return
        log.warning(
            "%s has sent no photo for over %d s: the camera state is unknown, check the camera",
            box.config.box_id,
            limit,
        )
        camera.expire()
        self._changed(camera)

    def _box_restarted(self, box: _Box) -> None:
        log.info("%s restarted", box.config.box_id)
        box.photo_asks = 0
        for branch in box.branches:
            branch.voter.clear_votes()

    def _warn_of_a_low_battery(self, box: _Box) -> None:
        battery_mv = box.report.battery_mv
        if battery_mv is None or battery_mv >= LOW_BATTERY_MV:
            return
        if box.battery_warning.due():
            log.warning("%s battery is low: %d mV", box.config.box_id, battery_mv)

    # --- the branches -------------------------------------------------------

    def _judge(self, box: _Box, camera: CameraReading | None) -> None:
        """Vote each branch on its own measurement, then write the report down."""
        report = box.report
        sonar = sonar_vote(report.samples_mm, box.config.threshold_mm)
        changed = box.sonar.vote(sonar.vote, sonar.distance_mm)
        if changed:
            self._changed(box.sonar)
        if camera is not None and box.camera.vote(camera.vote, camera.fill_ratio):
            changed = True
            self._changed(box.camera)
        at = self._now()
        if report.photo is not None:
            # Kept even without a detector: this is where references come from.
            self._writes.append(lambda: box.store.photo(report.photo, at, keep=changed))
        self._writes.append(
            lambda: box.store.report(
                at,
                seq=report.seq,
                mode=report.mode,
                median_mm=None if sonar.vote is SlotState.UNKNOWN else sonar.distance_mm,
                valid_samples=len(valid_samples(report.samples_mm)),
                battery_mv=report.battery_mv,
                rssi=report.rssi,
                uptime_s=report.uptime_s,
                fill_ratio=None if camera is None else camera.fill_ratio,
                camera_reason=None if camera is None else camera.reason,
            )
        )

    def _changed(self, branch: _Branch) -> None:
        self._send_state(branch)
        state = branch.voter.state
        # No echo is published as 0 mm, but it is not a measurement to write down.
        self._write_event(branch, state, None if state is SlotState.UNKNOWN else branch.value)

    def _write_event(self, branch: _Branch, state: SlotState, value: float | None) -> None:
        at, store = self._now(), branch.box.store
        self._writes.append(lambda: store.event(at, branch.source, state, value))

    def _write(self, write: Callable[[], object]) -> None:
        """A full disk must not stop the votes or the messages."""
        try:
            write()
        except OSError as error:
            if self._disk_warning.due():
                log.error("could not write to %s: %s", self._config.data_dir, error)

    # --- messages -----------------------------------------------------------

    def _beat(self, node: _Node) -> None:
        """The node's heartbeat, and after it the states a reconnect left to repeat. It
        speaks for all the boxes that are heard: the weakest signal, the shortest uptime
        and every firmware there is."""
        node.beat_at = self._clock()
        reports = [branch.box.report for branch in node.branches if branch.box.report]
        firmware = ",".join(sorted({report.fw_version for report in reports}))
        self._publisher.health(
            node.node_id,
            NodeHealth(
                node_id=node.node_id,
                ts=self._now(),
                online=True,
                sim=False,
                fw_version=firmware[:FW_VERSION_CHARS],
                rssi=min((r.rssi for r in reports if r.rssi is not None), default=None),
                uptime_s=min(report.uptime_s for report in reports),
            ),
        )
        if node.resend:
            node.resend = False
            for branch in node.branches:
                if branch.voter.state is not None:
                    self._send_state(branch)

    def _send_what_is_due(self) -> None:
        for node in self._nodes.values():
            if not node.online:
                continue
            if self._clock() - node.beat_at >= HEARTBEAT_S:
                self._beat(node)
            for branch in node.branches:
                due = self._clock() - branch.sent_at >= REPEAT_S
                if branch.voter.state is not None and due:
                    self._send_state(branch)

    def _send_state(self, branch: _Branch) -> None:
        branch.sent_at = self._clock()
        config, state = branch.box.config, branch.voter.state
        node_id = branch.node.node_id
        envelope = {"event_id": uuid7(), "node_id": node_id, "ts": self._now(), "sim": False}
        if branch.source is Source.ULTRASONIC:
            reading = SensorReading(
                slot_id=config.slot_code,
                sensor_index=config.sonar_index,
                distance_mm=branch.value or 0,  # nothing is known of a silent box
                raw_state=state,
            )
            self._publisher.readings(SensorReadings(**envelope, readings=[reading]))
        else:
            slot = SlotObservation(slot_id=config.slot_code, state=state, fill_ratio=branch.value)
            message = ZoneSlots(**envelope, source=branch.source, slots=[slot])
            self._publisher.slots(config.zone_id, message)

    # --- the reply ----------------------------------------------------------

    def _ask_for_a_photo(self, box: _Box) -> bool:
        if box.camera is None or box.camera.voter.state is not None:
            return False
        at = self._clock()
        if box.photo_asks >= PHOTO_ASKS and at - box.photo_asked_at < PHOTO_ASK_EVERY_S:
            return False
        box.photo_asks += 1
        box.photo_asked_at = at
        return True
