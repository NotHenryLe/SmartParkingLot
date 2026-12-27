"""Trials with a real car: was each source right, and how long did it take?

    python -m tools.trial run       run in the bridge's folder, while the bridge runs
    python -m tools.trial report    the score so far; needs no sign-in

Add --box ID when the config has more than one: a trial is about one bay. Press Enter the
moment the car has stopped, or its tail has left the line. That is a trial: a time and
the truth. It goes to the box's trials.csv at once, and ten seconds later to the platform
as ground truth. Posted at once, the truth would be compared with the state from before
the car moved, and count as wrong.

The score comes from trials.csv and from the bridge's events.csv. Both hold this PC's
clock, in UTC."""

import argparse
import csv
import getpass
import sys
import time
from bisect import bisect_right
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime, timedelta
from operator import attrgetter
from pathlib import Path
from typing import NamedTuple

import httpx
import yaml
from sp_schemas.enums import SlotState, Source

from box_bridge.config import BoxConfig, load_config
from box_bridge.store import append_row, newest_reports

#: A source is judged on its state this long after the Enter.
SETTLE = timedelta(seconds=10)
#: Before the first trial, each source must have judged something in this time.
RECENT = timedelta(minutes=1)
SOURCES = (Source.ULTRASONIC, Source.CAMERA)
TRIAL_COLUMNS = ("at", "truth", "note")
KEYS = {"v": SlotState.OCCUPIED, "r": SlotState.FREE}
#: The platform keeps no more of a note.
NOTE_LENGTH = 256


class Trial(NamedTuple):
    #: When the car had stopped, or its tail had left the line.
    at: datetime
    truth: SlotState
    note: str


class Event(NamedTuple):
    """A line of the bridge's events.csv: a source's confirmed state changed."""

    at: datetime
    source: Source
    state: SlotState


class SourceScore(NamedTuple):
    right: int
    total: int
    #: Only of the trials whose change the source showed after the Enter.
    latencies_s: list[float]
    p95_s: float | None
    max_s: float | None


class Verdict(NamedTuple):
    """One source on one trial."""

    #: Its state SETTLE after the Enter; None if it had not shown any.
    state: SlotState | None
    #: From the Enter to its first event with the right state.
    latency_s: float | None


# --- the score --------------------------------------------------------------------


def judge(trial: Trial, until: datetime | None, events: Sequence[Event]) -> Verdict:
    """`events` are one source's, in order; `until` is the next trial, whose events
    say nothing about this one.

    A source that was right at the Enter and stayed so until SETTLE has no latency: it
    saw the car roll in, and what it says later is only a repeat. For any other the
    latency is to its first event after the Enter with the right state."""

    def state_at(moment: datetime) -> SlotState | None:
        before = bisect_right(events, moment, key=attrgetter("at"))
        return events[before - 1].state if before else None

    settled = state_at(trial.at + SETTLE)
    if state_at(trial.at) is trial.truth and all(
        event.state is trial.truth
        for event in events
        if trial.at < event.at <= trial.at + SETTLE
    ):
        return Verdict(settled, None)
    for event in events:
        if until is not None and event.at >= until:
            break
        if event.at > trial.at and event.state is trial.truth:
            return Verdict(settled, (event.at - trial.at).total_seconds())
    return Verdict(settled, None)


def judge_all(trials: Iterable[Trial], events: Iterable[Event], source: Source) -> list[Verdict]:
    """One source on every trial, in the order of time."""
    trials = sorted(trials, key=attrgetter("at"))
    seen = sorted((event for event in events if event.source is source), key=attrgetter("at"))
    untils = [trial.at for trial in trials[1:]] + [None]
    return [judge(trial, until, seen) for trial, until in zip(trials, untils, strict=False)]


def score(trials: list[Trial], events: list[Event]) -> dict[Source, SourceScore]:
    """Unknown, or nothing yet, is wrong. p95 is the nearest rank."""
    scores = {}
    truths = [trial.truth for trial in sorted(trials, key=attrgetter("at"))]
    for source in SOURCES:
        verdicts = judge_all(trials, events, source)
        right = sum(v.state is truth for v, truth in zip(verdicts, truths, strict=True))
        latencies = [v.latency_s for v in verdicts if v.latency_s is not None]
        ranked = sorted(latencies)
        # The rank is 95 % of the count, rounded up; whole numbers keep it exact.
        p95 = ranked[-(-95 * len(ranked) // 100) - 1] if ranked else None
        scores[source] = SourceScore(
            right, len(verdicts), latencies, p95, ranked[-1] if ranked else None
        )
    return scores


# --- the files --------------------------------------------------------------------


def _rows(path: Path, read: Callable[[dict], NamedTuple]) -> list:
    """Every row of a CSV file, or none if there is no file yet."""
    if not path.exists():
        return []
    found = []
    with path.open(newline="", encoding="utf-8-sig") as file:
        for row in (reader := csv.DictReader(file)):
            try:
                found.append(read(row))
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"{path}, line {reader.line_num}: not as it was written") from None
    return found


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def load_trials(path: Path) -> list[Trial]:
    return _rows(path, lambda row: Trial(_time(row["at"]), SlotState(row["truth"]), row["note"]))


def load_events(path: Path) -> list[Event]:
    """The bridge's events.csv."""
    return _rows(
        path, lambda row: Event(_time(row["ts"]), Source(row["source"]), SlotState(row["state"]))
    )


def _camera_reasons(data_dir: Path, start: datetime, end: datetime) -> list[str]:
    """What the camera said with each report after `start` and up to `end`, the newest
    first: ok, or why it did not vote; empty for a report whose photo it did not judge."""
    found = []
    for row in newest_reports(data_dir):
        try:
            at, reason = _time(row["ts"]), row["camera_reason"]
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"a line in the reports of {data_dir} is spoilt") from None
        if at <= start:
            break
        if at <= end:
            found.append(reason or "")
    return found


def save(path: Path, trial: Trial) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    row = (trial.at.astimezone(UTC).isoformat(), trial.truth.value, trial.note)
    append_row(path, TRIAL_COLUMNS, row)


# --- the platform -----------------------------------------------------------------


class PlatformError(Exception):
    """For the person at the console. It holds nothing that was sent."""


class Platform:
    """The platform's API, used by the person who signs in. The password is asked for
    without showing it, and neither it nor a token is kept outside this object."""

    def __init__(
        self,
        client: httpx.Client,
        ask: Callable[[str], str],
        ask_secret: Callable[[str], str],
    ) -> None:
        self._client = client
        self._ask = ask
        self._ask_secret = ask_secret
        self._access = self._refresh = ""

    def sign_in(self) -> None:
        body = {
            "username": self._ask("Platform user name: ").strip(),
            "password": self._ask_secret("Password (not shown): "),
        }
        response = self._post("/api/v1/auth/login", body)
        if response.status_code in (401, 422):  # 422: one of them was empty
            raise PlatformError("wrong user name or password")
        self._take_tokens(response)

    def ground_truth(self, slot_code: str, trial: Trial) -> None:
        """Say what was true SETTLE after the Enter, however late this is called."""
        body = {
            "slot_code": slot_code,
            "state": trial.truth.value,
            "ts": (trial.at + SETTLE).isoformat(),
            "note": trial.note[:NOTE_LENGTH],
        }
        response = self._post("/api/v1/evaluation/ground_truth", body)
        if response.status_code == 401:  # an access token lives for 30 minutes
            self._renew()
            response = self._post("/api/v1/evaluation/ground_truth", body)
        if response.status_code == 403:
            raise PlatformError("this user may not record ground truth: sign in as an operator")
        if response.status_code == 404:
            raise PlatformError(f"no bay {slot_code}: has prepare_stack.py been run?")
        self._check(response, 201)

    def _renew(self) -> None:
        response = self._post("/api/v1/auth/refresh", {"refresh_token": self._refresh})
        if response.status_code == 200:
            self._take_tokens(response)
        else:
            self.sign_in()

    def _take_tokens(self, response: httpx.Response) -> None:
        self._check(response, 200)
        try:
            tokens = response.json()
            self._access, self._refresh = tokens["access_token"], tokens["refresh_token"]
        except (ValueError, KeyError, TypeError):
            raise PlatformError("this is not the platform's API") from None

    def _post(self, path: str, body: dict) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._access}"} if self._access else {}
        try:
            return self._client.post(path, json=body, headers=headers)
        except httpx.HTTPError as error:
            raise PlatformError(f"no answer ({type(error).__name__})") from None

    @staticmethod
    def _check(response: httpx.Response, status: int) -> None:
        """Without the answer's text: a validation error repeats what was sent."""
        if response.status_code != status:
            raise PlatformError(f"it answered {response.status_code}")


# --- run --------------------------------------------------------------------------


def _persist(
    action: Callable[[], None], what: str, ask: Callable[[str], str], out: Callable[[str], None]
) -> bool:
    """Do it, asking after each failure whether to try again. False when skipped."""
    while True:
        try:
            action()
            return True
        except (PlatformError, OSError) as error:
            out(f"{what}: {error}")
        if ask("Enter = try again, s = skip: ").strip().lower() == "s":
            return False


def _ask_truth(ask: Callable[[str], str]) -> SlotState | None:
    while True:
        key = ask("v = car in, r = car out, x = pressed by mistake: ").strip().lower()
        if key == "x":
            return None
        if key in KEYS:
            return KEYS[key]


def _warn_of_silence(
    data_dir: Path, start: datetime, end: datetime, when: str, out: Callable[[str], None]
) -> None:
    """events.csv holds changes only, so a source that has stopped judging looks just like
    one that has nothing new to say. Every report has a distance or says that there was
    no echo."""
    try:
        reasons = _camera_reasons(data_dir, start, end)
    except (OSError, ValueError) as error:
        out(f"Whether the sources still judge is not known: {error}")
        return
    if not reasons:
        out(
            f"WARNING: no report from the box {when}: is it on, and is the bridge running? "
            "The score takes the last state of each source, however old."
        )
    elif not any(reasons):
        out(
            f"WARNING: the camera judged no photo {when}: the bridge's window says why. "
            "The score takes the camera's last state, however old."
        )


def _now_shows(trial: Trial, data_dir: Path) -> str:
    events = load_events(data_dir / "events.csv")
    shown = []
    for source in SOURCES:
        (verdict,) = judge_all([trial], events, source)
        text = f"{source.value} {verdict.state.value if verdict.state else 'nothing yet'}"
        if source is Source.CAMERA and verdict.state is SlotState.UNKNOWN:
            reasons = _camera_reasons(data_dir, trial.at, trial.at + SETTLE)
            refused = [reason for reason in reasons if reason not in ("", "ok", "dead_zone")]
            text += f" ({refused[0]})" if refused else ""
        if verdict.latency_s is not None:
            text += f" after {verdict.latency_s:.1f} s"
        shown.append(text)
    return ", ".join(shown)


def run(
    config: BoxConfig,
    platform: Platform,
    ask: Callable[[str], str] = input,
    out: Callable[[str], None] = print,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Record trials until q or the end of the input."""
    path = config.data_dir / "trials.csv"
    out(f"Trials go to {path} ({len(load_trials(path))} so far), and to the platform.")
    if config.mode != "demo":
        out(
            "WARNING: the config says saver. There a photo is taken because the sonar changed, "
            "so these trials cannot compare the two sources. Use mode: demo."
        )
    try:
        signed_in = _persist(platform.sign_in, "Signing in failed", ask, out)
        if not signed_in:
            out("Going on without the platform: trials.csv alone is enough for the report.")
        _warn_of_silence(config.data_dir, now() - RECENT, now(), "in the last minute", out)
        while True:
            start = "\nEnter when the car has stopped, or its tail has left the line (q = end): "
            if ask(start).strip().lower() == "q":
                return
            at = now()
            truth = _ask_truth(ask)
            if truth is None:
                out("Dropped.")
                continue
            trial = Trial(at, truth, ask("Note, such as the kind of car: ").strip())
            if not _persist(lambda t=trial: save(path, t), "NOT SAVED (open in Excel?)", ask, out):
                out("Dropped: it is not in the file.")
                continue
            out(f"Saved: {truth.value}. Leave the car as it is until 10 s after the Enter ...")
            sleep(max(0.0, (at + SETTLE - now()).total_seconds()))
            try:
                out(_now_shows(trial, config.data_dir))
            except (OSError, ValueError) as error:
                out(f"What the sources show is not known: {error}")
            _warn_of_silence(config.data_dir, at, at + SETTLE, "in the 10 s after the Enter", out)
            if signed_in:
                _persist(
                    lambda t=trial: platform.ground_truth(config.slot_code, t),
                    "Saved here, but the platform did not take it",
                    ask,
                    out,
                )
    except EOFError:
        return


# --- report -----------------------------------------------------------------------

ABOUT = """\
Goal: each source right at least 38 times in 40; p95 under 5 s and no latency over 10 s.
Right: the source's state 10 s after the Enter was the truth; unknown is wrong. This is
the valid accuracy, and not the accuracy on the platform's Comparison page: that page
leaves unknown out, and it keeps practice trials and a truth that was posted twice.
Latency: from the Enter to the bridge's confirmed state, over the trials in "timed" only.
"before" is a source that was right at the Enter and stayed so; "never" one that showed
no right state before the next trial. Neither is in p95.
This is the valid latency, and not the latency on the platform's Comparison page: the
truth is posted there 10 s late on purpose, so that page misses the change itself and
finds a later message with the same state, often a minute later."""


def report(trials: list[Trial], events: list[Event]) -> str:
    trials = sorted(trials, key=attrgetter("at"))
    verdicts = {source: judge_all(trials, events, source) for source in SOURCES}

    def cell(verdict: Verdict, truth: SlotState) -> str:
        if verdict.latency_s is not None:
            latency = f"{verdict.latency_s:.1f} s"
        else:
            latency = "before" if verdict.state is truth else "never"
        mark = " " if verdict.state is truth else "!"
        return f"{mark}{verdict.state.value if verdict.state else 'nothing':<9}{latency:>7}"

    lines = [f"  #  {'date and time':<19}  {'truth':<8}"
             + "".join(f"  {source.value + ' at +10 s':<21}"[:21] for source in SOURCES) + "  note"]
    for number, trial in enumerate(trials, 1):
        cells = "    ".join(cell(verdicts[source][number - 1], trial.truth) for source in SOURCES)
        local = f"{trial.at.astimezone():%Y-%m-%d %H:%M:%S}"
        lines.append(f"{number:>3}  {local}  {trial.truth.value:<8}  {cells}  {trial.note}")
    lines += ["", f"{'source':<12}{'right':<9}{'p95 s':>7}{'max s':>7}{'timed':>7}"]
    for source, s in score(trials, events).items():
        p95, longest = ("-" if x is None else f"{x:.2f}" for x in (s.p95_s, s.max_s))
        right = f"{s.right}/{s.total}"
        lines.append(
            f"{source.value:<12}{right:<9}{p95:>7}{longest:>7}{len(s.latencies_s):>7}"
        )
    return "\n".join([*lines, "", ABOUT])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.trial",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    tasks = parser.add_subparsers(dest="task", required=True)
    run_task = tasks.add_parser("run", help="record trials")
    run_task.add_argument("--api", default="http://localhost:8100", help="the platform's backend")
    report_task = tasks.add_parser("report", help="the score of the trials so far")
    for task in (run_task, report_task):
        task.add_argument("--config", type=Path, default=Path("config.yaml"))
        task.add_argument("--box", metavar="ID", help="which one, if there are more than one")
    args = parser.parse_args(argv)
    # Output sent to a file may have a code page without a note's letters.
    sys.stdout.reconfigure(errors="replace")
    try:
        config = load_config(args.config).box(args.box)
        # So that the paths are shown in full.
        config = config.model_copy(update={"data_dir": config.data_dir.resolve()})
        if args.task == "run":
            # trust_env off: a proxy set for the internet must not take LAN requests.
            with httpx.Client(base_url=args.api, timeout=5.0, trust_env=False) as client:
                run(config, Platform(client, input, getpass.getpass), input)
            return 0
        trials = load_trials(config.data_dir / "trials.csv")
        if not trials:
            raise ValueError(f"no trials in {config.data_dir / 'trials.csv'} yet")
        print(report(trials, load_events(config.data_dir / "events.csv")))
    except KeyboardInterrupt:
        print("\nstopped; what was saved is kept, but the last one may be missing on the platform")
    except (OSError, ValueError, httpx.InvalidURL, yaml.YAMLError) as error:
        print(f"trial: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
