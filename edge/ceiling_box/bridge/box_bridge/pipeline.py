"""From the box's reports to the platform's messages.

The sonar and the camera are two nodes on the platform and two branches here.
They share the box's silence and nothing else: neither looks at the other's
result. HTTP, the timer and MQTT call in from three threads, so one lock covers
every entry point. The publisher is called under it, so it must not block or call
back into the pipeline."""

import logging
import threading
from collections.abc import Callable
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
from .config import PHOTO_LIMIT_S, SILENCE_LIMIT_S, BridgeConfig
from .sonar import sonar_vote, valid_samples
from .store import Store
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


class Publisher(Protocol):
    """Sends the messages. It must not raise or block: it is called under the
    pipeline's lock, in the middle of an update."""

    def health(self, node_id: str, message: NodeHealth) -> None: ...

    def readings(self, message: SensorReadings) -> None: ...

    def slots(self, message: ZoneSlots) -> None: ...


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


class _Branch:
    """One source's node: its votes and what was last measured in favour."""

    def __init__(self, node_id: str, source: Source, unknown_needs: int) -> None:
        self.node_id = node_id
        self.source = source
        self.voter = MajorityVoter(unknown_needs)
        #: Distance in mm or fill ratio, from the last vote for the confirmed state.
        self.value: float | None = None
        self.sent_at = 0.0
        self.beat_at = 0.0
        #: Send the state once more with the next heartbeat: after a reconnect.
        self.resend = False

    def vote(self, state: SlotState | None, value: float | None) -> bool:
        """True when the confirmed state has just changed."""
        changed = self.voter.vote(state)
        if state is not None and state is self.voter.state:
            self.value = value
        return changed


class Pipeline:
    def __init__(
        self,
        config: BridgeConfig,
        publisher: Publisher,
        detector: ChangeDetector | None,
        store: Store,
        clock: Callable[[], float],
        now: Callable[[], datetime],
    ) -> None:
        """`clock` counts seconds for the intervals; `now` is the UTC time that
        goes on messages and rows. Without a detector there is no camera branch,
        and nothing is ever published for the zone node."""
        self._config = config
        self._publisher = publisher
        self._detector = detector
        self._store = store
        self._clock = clock
        self._now = now
        self._lock = threading.Lock()
        self._sonar = _Branch(config.sonar_node_id, Source.ULTRASONIC, SONAR_UNKNOWN_NEEDS)
        self._camera = _Branch(config.zone_node_id, Source.CAMERA, CAMERA_UNKNOWN_NEEDS)
        self._branches = [self._sonar] if detector is None else [self._sonar, self._camera]
        #: The box's latest report; None until it is heard and after it is lost.
        self._box: Report | None = None
        self._heard_at = 0.0
        #: When the last report with a photo came; only read for a confirmed
        #: camera state, which takes photos to reach.
        self._photo_at = 0.0
        self._photo_asks = 0
        self._photo_asked_at = 0.0
        self._battery_warning = Occasionally(clock)
        self._disk_warning = Occasionally(clock)

    def handle(self, report: Report) -> Reply:
        with self._lock:
            self._drop_a_lost_box()
            last = self._box
            if last is not None:
                if report.uptime_s < last.uptime_s:
                    self._box_restarted()
                elif report.seq <= last.seq:
                    return self._reply()  # sent twice
            self._box = report
            self._heard_at = self._clock()
            if report.photo is not None:
                self._photo_at = self._heard_at
            # Before the heartbeat, which may repeat the state.
            self._expire_the_camera()
            if last is None:
                log.info("%s is heard (firmware %s)", report.box_id, report.fw_version)
                for branch in self._branches:
                    self._beat(branch)  # before any state
            else:
                self._heartbeat_if_due()
            self._warn_of_a_low_battery(report)
            self._judge(report)
            self._repeat_if_due()
            return self._reply()

    def tick(self) -> None:
        """Call every second: notices a lost box and sends what is due."""
        with self._lock:
            self._drop_a_lost_box()
            if self._box is not None:
                self._expire_the_camera()
                self._heartbeat_if_due()
                self._repeat_if_due()

    def reconnected(self, node_id: str) -> None:
        """Send the node's heartbeat and state again: the broker may have said it
        was offline. Both go once more 5 s later, as the backend may reconnect
        after the bridge and miss them. Nothing is sent for a box that is not
        there."""
        with self._lock:
            if self._box is None or self._silent():
                return
            for branch in self._branches:
                if branch.node_id == node_id:
                    branch.resend = False
                    self._beat(branch)
                    if branch.voter.state is not None:
                        self._send_state(branch)
                        branch.resend = True

    # --- the box ------------------------------------------------------------

    def _silent(self) -> bool:
        return self._clock() - self._heard_at > SILENCE_LIMIT_S[self._box.mode]

    def _drop_a_lost_box(self) -> None:
        """Say so once, and forget everything it showed."""
        if self._box is None or not self._silent():
            return
        log.warning("%s is silent: taking its nodes offline", self._config.box_id)
        self._box = None
        self._photo_asks = 0
        at = self._now()
        # Every branch is reset before anything is sent: nothing of the lost box
        # may survive into the next contact.
        for branch in self._branches:
            branch.voter.reset()
            branch.value = None
            self._keep(self._store.event, at, branch.source, SlotState.UNKNOWN, None)
        for branch in self._branches:
            # No ts, as in the mock and in the last will.
            self._publisher.health(branch.node_id, NodeHealth(online=False))

    def _expire_the_camera(self) -> None:
        """A box can go on measuring with a dead camera. Its last state must not be
        repeated as if it were still seen."""
        camera = self._camera
        if camera.voter.state in (None, SlotState.UNKNOWN):
            return
        limit = PHOTO_LIMIT_S[self._box.mode]
        if self._clock() - self._photo_at <= limit:
            return
        log.warning(
            "%s has sent no photo for over %d s: the camera state is unknown, check the camera",
            self._config.box_id,
            limit,
        )
        camera.voter.expire()
        camera.value = None
        self._changed(camera, self._now())

    def _box_restarted(self) -> None:
        log.info("%s restarted", self._config.box_id)
        self._photo_asks = 0
        for branch in self._branches:
            branch.voter.clear_votes()

    def _warn_of_a_low_battery(self, report: Report) -> None:
        if report.battery_mv is None or report.battery_mv >= LOW_BATTERY_MV:
            return
        if self._battery_warning.due():
            log.warning("%s battery is low: %d mV", report.box_id, report.battery_mv)

    # --- the branches -------------------------------------------------------

    def _judge(self, report: Report) -> None:
        """Vote each branch on its own measurement, then write the report down."""
        at = self._now()
        sonar = sonar_vote(report.samples_mm, self._config.threshold_mm)
        if self._sonar.vote(sonar.vote, sonar.distance_mm):
            self._changed(self._sonar, at)
        camera: CameraReading | None = None
        if report.photo is not None:
            # Kept even without a detector: this is where references come from.
            self._keep(self._store.photo, report.photo, at)
            if self._detector is not None:
                camera = self._detector.observe(report.photo)
                if self._camera.vote(camera.vote, camera.fill_ratio):
                    self._changed(self._camera, at)
        self._keep(
            self._store.report,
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

    def _changed(self, branch: _Branch, at: datetime) -> None:
        self._send_state(branch)
        state = branch.voter.state
        # No echo is published as 0 mm, but it is not a measurement to write down.
        value = None if state is SlotState.UNKNOWN else branch.value
        self._keep(self._store.event, at, branch.source, state, value)

    def _keep(self, write: Callable, *args, **kwargs) -> None:
        """A full disk must not stop the votes or the messages."""
        try:
            write(*args, **kwargs)
        except OSError as error:
            if self._disk_warning.due():
                log.error("could not write to %s: %s", self._config.data_dir, error)

    # --- messages -----------------------------------------------------------

    def _beat(self, branch: _Branch) -> None:
        """The node's heartbeat, and after it the state a reconnect left to repeat."""
        branch.beat_at = self._clock()
        box = self._box
        self._publisher.health(
            branch.node_id,
            NodeHealth(
                node_id=branch.node_id,
                ts=self._now(),
                online=True,
                sim=False,
                fw_version=box.fw_version,
                rssi=box.rssi,
                uptime_s=box.uptime_s,
            ),
        )
        if branch.resend:
            branch.resend = False
            if branch.voter.state is not None:
                self._send_state(branch)

    def _heartbeat_if_due(self) -> None:
        for branch in self._branches:
            if self._clock() - branch.beat_at >= HEARTBEAT_S:
                self._beat(branch)

    def _send_state(self, branch: _Branch) -> None:
        branch.sent_at = self._clock()
        envelope = {"event_id": uuid7(), "node_id": branch.node_id, "ts": self._now(), "sim": False}
        if branch.source is Source.ULTRASONIC:
            reading = SensorReading(
                slot_id=self._config.slot_code,
                sensor_index=self._config.sonar_index,
                distance_mm=branch.value,
                raw_state=branch.voter.state,
            )
            self._publisher.readings(SensorReadings(**envelope, readings=[reading]))
        else:
            slot = SlotObservation(
                slot_id=self._config.slot_code,
                state=branch.voter.state,
                fill_ratio=branch.value,
            )
            self._publisher.slots(ZoneSlots(**envelope, source=branch.source, slots=[slot]))

    def _repeat_if_due(self) -> None:
        for branch in self._branches:
            if branch.voter.state is not None and self._clock() - branch.sent_at >= REPEAT_S:
                self._send_state(branch)

    # --- the reply ----------------------------------------------------------

    def _reply(self) -> Reply:
        config = self._config
        return Reply(
            mode=config.mode,
            measure_s=config.measure_s,
            report_s=config.report_s,
            threshold_mm=config.threshold_mm,
            want_photo=self._ask_for_a_photo(),
        )

    def _ask_for_a_photo(self) -> bool:
        if self._detector is None or self._camera.voter.state is not None:
            return False
        at = self._clock()
        if self._photo_asks >= PHOTO_ASKS and at - self._photo_asked_at < PHOTO_ASK_EVERY_S:
            return False
        self._photo_asks += 1
        self._photo_asked_at = at
        return True
