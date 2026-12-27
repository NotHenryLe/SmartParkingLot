"""The trials with a real car: how they are recorded, and how the two sources are scored."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fakes import config_text
from sp_schemas.enums import SlotState, Source

from box_bridge.config import BoxConfig
from box_bridge.store import Store
from tools import trial
from tools.trial import Event, Platform, Trial, load_events, load_trials, score

FREE, OCCUPIED, UNKNOWN = SlotState.FREE, SlotState.OCCUPIED, SlotState.UNKNOWN
SONAR, CAMERA = Source.ULTRASONIC, Source.CAMERA
T0 = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)
PASSWORD = "the-operators-password"


def at(seconds):
    return T0 + timedelta(seconds=seconds)


def sonar(*events):
    """Events of the sonar, given as (seconds, state)."""
    return [Event(at(seconds), SONAR, state) for seconds, state in events]


def one(events, truth=OCCUPIED):
    """The sonar's score over a single trial at T0."""
    return score([Trial(T0, truth, "")], events)[SONAR]


# --- the score --------------------------------------------------------------------


@pytest.mark.parametrize("seconds, right", [(9.9, 1), (10, 1), (10.1, 0)])
def test_the_state_is_taken_ten_seconds_after_the_enter(seconds, right):
    s = one(sonar((-60, FREE), (seconds, OCCUPIED)))
    assert (s.right, s.total) == (right, 1)


def test_the_latency_is_to_the_first_right_event_after_the_enter():
    s = one(sonar((-300, OCCUPIED), (-60, FREE), (4, OCCUPIED), (8, UNKNOWN), (9, OCCUPIED)))
    assert s.latencies_s == [4]


def test_a_state_corrected_after_twelve_seconds_is_wrong_and_took_twelve_seconds():
    s = one(sonar((-60, FREE), (3, UNKNOWN), (12, OCCUPIED)))
    assert s == (0, 1, [12], 12, 12)


def test_unknown_is_wrong():
    s = one(sonar((-60, FREE), (2, OCCUPIED), (5, UNKNOWN)))
    assert (s.right, s.total) == (0, 1)


def test_a_source_that_never_spoke_is_wrong_and_has_no_latency():
    assert one([]) == (0, 1, [], None, None)


def test_p95_is_the_nearest_rank():
    # A car in and out, 60 s apart; the n-th time the sonar needs n seconds.
    states = [OCCUPIED, FREE] * 10
    trials = [Trial(at(60 * n), state, "") for n, state in enumerate(states)]
    events = sonar(*((60 * n + n + 1, state) for n, state in enumerate(states)))
    s = score(trials, events)[SONAR]
    assert s.latencies_s == list(range(1, 21))
    assert (s.p95_s, s.max_s) == (19, 20)


def test_no_trials_have_no_figures():
    assert score([], sonar((0, FREE))) == {SONAR: (0, 0, [], None, None),
                                           CAMERA: (0, 0, [], None, None)}


def test_a_change_before_the_enter_is_right_and_has_no_latency():
    # The box saw the car roll in. The state sent again much later is no latency either.
    s = one(sonar((-60, FREE), (-1, OCCUPIED), (300, UNKNOWN), (330, OCCUPIED)))
    assert s == (1, 1, [], None, None)


def test_a_source_that_lost_the_car_again_took_until_it_was_back():
    s = one(sonar((-60, FREE), (-1, OCCUPIED), (3, UNKNOWN), (9, OCCUPIED)))
    assert s == (1, 1, [9], 9, 9)


def test_a_state_said_again_after_the_bridge_restarted_is_no_latency():
    s = one(sonar((-60, FREE), (-1, OCCUPIED), (5, OCCUPIED)))
    assert s == (1, 1, [], None, None)


def test_a_missed_change_does_not_take_its_latency_from_the_next_car():
    trials = [Trial(at(0), OCCUPIED, ""), Trial(at(60), FREE, ""), Trial(at(120), OCCUPIED, "")]
    s = score(trials, sonar((-60, FREE), (123, OCCUPIED)))[SONAR]
    # The bay never read occupied for the first car, so it is right about the second trial.
    assert (s.right, s.total, s.latencies_s) == (2, 3, [3])


def test_the_sources_are_scored_apart_whatever_the_order():
    events = [Event(at(7), CAMERA, OCCUPIED), Event(at(-60), CAMERA, FREE),
              Event(at(3), SONAR, OCCUPIED)]
    trials = [Trial(at(60), FREE, ""), Trial(at(0), OCCUPIED, "")]
    scores = score(trials, events)
    assert scores[SONAR] == (1, 2, [3], 3, 3)
    assert scores[CAMERA] == (1, 2, [7], 7, 7)


# --- the files --------------------------------------------------------------------


def test_the_events_are_read_as_the_bridge_writes_them(tmp_path):
    store = Store(tmp_path)
    store.event(at(0.5), SONAR, OCCUPIED, 1150)
    store.event(at(1), CAMERA, UNKNOWN, None)
    assert load_events(tmp_path / "events.csv") == [
        Event(at(0.5), SONAR, OCCUPIED),
        Event(at(1), CAMERA, UNKNOWN),
    ]


def test_trials_come_back_as_they_were_written(tmp_path):
    path = tmp_path / "trials.csv"
    trials = [Trial(at(0.25), OCCUPIED, 'xe tải, "lớn"'), Trial(at(60), FREE, "")]
    for one_trial in trials:
        trial.save(path, one_trial)
    assert load_trials(path) == trials
    assert path.read_text(encoding="utf-8").startswith("at,truth,note\n")


def test_no_file_yet_means_nothing_yet(tmp_path):
    assert load_trials(tmp_path / "trials.csv") == [] and load_events(tmp_path / "events.csv") == []


@pytest.mark.parametrize("row", ["yesterday,occupied,", "2026-12-28T01:00:00+00:00,full,", "x"])
def test_a_row_that_was_spoilt_by_hand_is_named(tmp_path, row):
    path = tmp_path / "trials.csv"
    trial.save(path, Trial(T0, FREE, ""))
    with path.open("a", encoding="utf-8") as file:
        file.write(row + "\n")
    with pytest.raises(ValueError, match=r"trials.csv, line 3"):
        load_trials(path)


# --- trial run --------------------------------------------------------------------


class Api:
    """The platform's three endpoints, with the state of the world in attributes."""

    def __init__(self):
        self.truths = []
        self.before_reply = lambda: None
        self.token = "access-1"
        self.failures = []  # status codes or exceptions for the next ground truths
        self.refresh_works = True
        self.logins = 0

    def __call__(self, request):
        body = json.loads(request.content)
        if request.url.path == "/api/v1/auth/login":
            self.logins += 1
            if body != {"username": "an", "password": PASSWORD}:
                return httpx.Response(401, json={"detail": "Invalid username or password"})
            return self._tokens()
        if request.url.path == "/api/v1/auth/refresh":
            assert body == {"refresh_token": "refresh-token"}
            return self._tokens() if self.refresh_works else httpx.Response(401)
        assert request.url.path == "/api/v1/evaluation/ground_truth"
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return httpx.Response(failure, json={"detail": "no"})
        if request.headers["authorization"] != f"Bearer {self.token}":
            return httpx.Response(401)
        self.before_reply()
        self.truths.append(body)
        return httpx.Response(201, json={"detail": "recorded"})

    def _tokens(self):
        return httpx.Response(
            200, json={"access_token": self.token, "refresh_token": "refresh-token"}
        )


class Person:
    """Types the given lines; the clock moves only while the tool sleeps, or as told."""

    def __init__(self, *lines):
        self.lines = list(lines)
        self.seconds = 0.0
        self.printed = []

    def ask(self, prompt=""):
        self.printed.append(prompt)
        if not self.lines:
            raise EOFError
        line = self.lines.pop(0)
        if callable(line):
            return line()
        return line

    def now(self):
        return at(self.seconds)

    def sleep(self, seconds):
        self.seconds += seconds

    def after(self, seconds, line):
        """A line that takes this long to type."""

        def typed():
            self.seconds += seconds
            return line

        return typed

    @property
    def screen(self):
        return "\n".join(self.printed)


@pytest.fixture
def config(tmp_path):
    polygon = [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9)]
    return BoxConfig(height_mm=2600, polygon=polygon, data_dir=tmp_path)


@pytest.fixture
def api():
    return Api()


def play(config, api, person, secrets=(PASSWORD,)):
    """`trial run`, with the password typed where getpass would ask for it."""
    typed = iter(secrets)
    client = httpx.Client(transport=httpx.MockTransport(api), base_url="http://platform")
    platform = Platform(client, person.ask, lambda prompt: next(typed))
    trial.run(config, platform, person.ask, person.printed.append, person.now, person.sleep)


def test_a_trial_is_on_disk_before_it_is_posted_ten_seconds_after_the_enter(config, api):
    person = Person("an", "", "v", "Vios bạc", "q")
    seen = []
    api.before_reply = lambda: seen.append(
        (person.seconds, load_trials(config.data_dir / "trials.csv"))
    )
    play(config, api, person)
    assert seen == [(10, [Trial(T0, OCCUPIED, "Vios bạc")])]
    (truth,) = api.truths
    assert datetime.fromisoformat(truth.pop("ts")) == at(10)
    assert truth == {"slot_code": "C1-1", "state": "occupied", "note": "Vios bạc"}


def test_the_time_is_that_of_the_enter_not_of_the_typing_after_it(config, api):
    person = Person("an")
    person.lines += [person.after(5, ""), person.after(4, "r"), person.after(3, "Vios"), "q"]
    play(config, api, person)
    assert load_trials(config.data_dir / "trials.csv") == [Trial(at(5), FREE, "Vios")]
    assert datetime.fromisoformat(api.truths[0]["ts"]) == at(15) and person.seconds == 15


def test_a_wrong_key_is_asked_again_and_x_drops_the_trial(config, api):
    person = Person("an", "", "c", "x", "", "V", "", "q")
    play(config, api, person)
    assert [t.truth for t in load_trials(config.data_dir / "trials.csv")] == [OCCUPIED]
    assert len(api.truths) == 1


def test_a_post_that_fails_is_reported_and_tried_again(config, api):
    api.failures = [httpx.ConnectError("refused"), 500]
    person = Person("an", "", "v", "", "", "", "q")
    play(config, api, person)
    assert len(api.truths) == 1
    # Tried late, it still says when it was true.
    assert datetime.fromisoformat(api.truths[0]["ts"]) == at(10)
    assert "ConnectError" in person.screen and "500" in person.screen


def test_a_post_that_fails_can_be_skipped_and_the_trial_stays(config, api):
    api.failures = [httpx.ConnectError("refused")]
    person = Person("an", "", "v", "", "s", "", "r", "", "q")
    play(config, api, person)
    assert [t.truth for t in load_trials(config.data_dir / "trials.csv")] == [OCCUPIED, FREE]
    assert [truth["state"] for truth in api.truths] == ["free"]


def test_without_the_platform_the_trials_are_still_recorded(config, api):
    def down(request):
        raise httpx.ConnectError("refused")

    person = Person("an", "s", "", "v", "", "q")
    play(config, down, person)
    assert len(load_trials(config.data_dir / "trials.csv")) == 1
    assert person.lines == []


def test_a_wrong_password_is_said_and_asked_again(config, api):
    person = Person("an", "", "an", "", "v", "", "q")
    play(config, api, person, secrets=("wrong-password", PASSWORD))
    assert "wrong user name or password" in person.screen and len(api.truths) == 1


@pytest.mark.parametrize("refresh_works, logins", [(True, 1), (False, 2)])
def test_a_token_that_ran_out_is_renewed(config, api, refresh_works, logins):
    person = Person("an")

    def later():
        api.token, api.refresh_works = "access-2", refresh_works
        return ""

    person.lines += [later, "v", ""] + ([] if refresh_works else ["an"]) + ["q"]
    play(config, api, person, secrets=(PASSWORD, PASSWORD))
    assert len(api.truths) == 1 and api.logins == logins


def test_the_password_and_the_tokens_are_neither_shown_nor_kept(config, api):
    api.failures = [httpx.ConnectError("refused"), 422, 403]
    person = Person("an", "", "an", "", "v", "", "", "", "", "q")
    play(config, api, person, secrets=("wrong-password", PASSWORD))
    kept = "".join(p.read_text(encoding="utf-8") for p in config.data_dir.rglob("*.csv"))
    for secret in (PASSWORD, "wrong-password", "access-1", "refresh-token"):
        assert secret not in person.screen + kept


def test_a_file_that_is_open_in_excel_does_not_lose_the_trial(config, api, monkeypatch):
    save, blocked = trial.save, [PermissionError(13, "Permission denied")] * 2

    def busy(path, one_trial):
        if blocked:
            raise blocked.pop()
        save(path, one_trial)

    monkeypatch.setattr(trial, "save", busy)
    person = Person("an", "", "v", "", "", "", "q")
    play(config, api, person)
    assert len(load_trials(config.data_dir / "trials.csv")) == 1
    assert "Permission denied" in person.screen


def test_the_person_sees_what_each_source_showed(config, api):
    store = Store(config.data_dir)
    store.event(at(-60), SONAR, FREE, 2600)
    store.event(at(3), SONAR, OCCUPIED, 1150)
    person = Person("an", "", "v", "", "q")
    play(config, api, person)
    assert "ultrasonic occupied after 3.0 s" in person.screen
    assert "camera nothing yet" in person.screen


def test_events_that_cannot_be_read_do_not_end_the_run(config, api):
    (config.data_dir / "events.csv").write_text("ts,source,state,value\nhalf", encoding="utf-8")
    person = Person("an", "", "v", "", "", "r", "", "q")
    play(config, api, person)
    assert len(api.truths) == 2 and "events.csv, line 2" in person.screen


def test_the_saver_mode_is_warned_about(config, api):
    person = Person("an", "q")
    play(config.model_copy(update={"mode": "saver"}), api, person)
    assert "saver" in person.screen


# --- sources that judge nothing ---------------------------------------------------

NO_REPORT, NO_CAMERA = "WARNING: no report from the box", "WARNING: the camera judged no photo"


def heard(config, *seconds, camera="ok"):
    """Reports as the bridge keeps them; the camera's reason is None without a judgement."""
    store = Store(config.data_dir)
    for n, second in enumerate(seconds):
        store.report(
            at(second), seq=n, mode="demo", median_mm=2600, valid_samples=5, battery_mv=None,
            rssi=-50, uptime_s=n, fill_ratio=None, camera_reason=camera,
        )


def test_two_sources_that_judge_are_not_warned_about(config, api):
    heard(config, *range(-10, 11, 2))
    person = Person("an", "", "v", "", "q")
    play(config, api, person)
    assert "WARNING" not in person.screen


@pytest.mark.parametrize("seconds", [(), (-61, -300)], ids=["never", "old"])
def test_a_box_that_is_not_heard_is_warned_about_before_and_after_a_trial(config, api, seconds):
    heard(config, *sorted(seconds))
    person = Person("an", "", "v", "", "q")
    play(config, api, person)
    first, second = (n for n, line in enumerate(person.printed) if line.startswith(NO_REPORT))
    enter = next(n for n, line in enumerate(person.printed) if "Enter when the car" in line)
    assert first < enter < second
    assert len(api.truths) == 1  # a warning, not a refusal


def test_a_camera_that_judges_nothing_is_warned_about_by_itself(config, api):
    heard(config, *range(-10, 11, 2), camera=None)
    person = Person("an", "", "v", "", "q")
    play(config, api, person)
    assert person.screen.count(NO_CAMERA) == 2 and NO_REPORT not in person.screen


def test_a_bridge_that_stopped_just_before_the_enter_is_noticed(config, api):
    heard(config, -9, -7, -5)
    person = Person("an", "", "v", "", "q")
    play(config, api, person)
    assert person.screen.count(NO_REPORT) == 1


def test_a_report_after_the_ten_seconds_does_not_vouch_for_the_trial(config, api):
    heard(config, -5, 11, 13)
    person = Person("an", "", "v")
    person.lines += [person.after(20, "Vios"), "q"]
    play(config, api, person)
    assert person.screen.count(NO_REPORT) == 1


def test_reports_that_cannot_be_read_do_not_end_the_run(config, api):
    (config.data_dir / "reports-2026-12-28.csv").write_text("ts,seq\nhalf", encoding="utf-8")
    person = Person("an", "", "v", "", "q")
    play(config, api, person)
    assert len(api.truths) == 1 and "a line in the reports" in person.screen


def camera_says(config, *reasons):
    """The camera at a trial at T0: unknown from second 4 on, and why, photo by photo."""
    store = Store(config.data_dir)
    store.event(at(-60), CAMERA, FREE, 0.0)
    store.event(at(4), CAMERA, UNKNOWN, None)
    for n, reason in enumerate(reasons, 1):
        store.report(
            at(2 * n), seq=n, mode="demo", median_mm=1150, valid_samples=5, battery_mv=None,
            rssi=-50, uptime_s=n, fill_ratio=None, camera_reason=reason,
        )


@pytest.mark.parametrize(
    "reasons, shown",
    [
        (["blurred"] * 4, "camera unknown (blurred)"),
        (["blurred", "blurred", "too_dark"], "camera unknown (too_dark)"),
        # One photo it could judge does not end the unknown, and is not why.
        (["blurred", "blurred", "blurred", "ok"], "camera unknown (blurred)"),
        (["blurred", "blurred", "blurred", "dead_zone"], "camera unknown (blurred)"),
        # Unknown because no photo came: there is no reason to show.
        ([None, None, None], "camera unknown"),
    ],
)
def test_an_unknown_camera_is_shown_with_its_reason(config, api, reasons, shown):
    camera_says(config, *reasons)
    person = Person("an", "", "v", "", "q")
    play(config, api, person)
    assert f"ultrasonic nothing yet, {shown}" in person.printed


def test_a_camera_with_an_answer_is_shown_without_a_reason(config, api):
    Store(config.data_dir).event(at(4), CAMERA, OCCUPIED, 0.7)
    heard(config, 2, camera="blurred")
    person = Person("an", "", "v", "", "q")
    play(config, api, person)
    assert "ultrasonic nothing yet, camera occupied after 4.0 s" in person.printed


# --- the command line -------------------------------------------------------------


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(config_text(), encoding="utf-8")
    return path


def test_the_report_needs_no_sign_in_and_says_which_latency_is_valid(
    config_file, capsys, monkeypatch
):
    monkeypatch.setattr("getpass.getpass", lambda *args: pytest.fail("asked for a password"))
    data = config_file.parent / "data" / "box-1"
    store = Store(data)
    for seconds, state in ((0, OCCUPIED), (60, FREE)):
        trial.save(data / "trials.csv", Trial(at(seconds), state, "Vios"))
        store.event(at(seconds + 4), SONAR, state, None)
        store.event(at(seconds + 12), CAMERA, state, None)
    assert trial.main(["report", "--config", str(config_file)]) == 0
    out = capsys.readouterr().out
    assert "ultrasonic  2/2" in out and "camera      0/2" in out
    assert "4.0" in out and "12.0" in out and "Vios" in out
    said = " ".join(out.split())
    assert "not the latency on the platform's Comparison page" in said
    assert "not the accuracy" in said


def test_a_report_without_trials_says_so(config_file, capsys):
    assert trial.main(["report", "--config", str(config_file)]) == 2
    assert "no trials" in capsys.readouterr().err


def test_with_many_boxes_one_must_be_named(config_file, capsys):
    """A trial counts for one bay."""
    config_file.write_text(config_text(boxes=("a", "b")), encoding="utf-8")
    trial.save(config_file.parent / "data" / "b" / "trials.csv", Trial(at(0), FREE, "Vios"))
    assert trial.main(["report", "--config", str(config_file)]) == 2
    assert "--box" in capsys.readouterr().err
    assert trial.main(["report", "--config", str(config_file), "--box", "b"]) == 0
    assert "Vios" in capsys.readouterr().out


def test_a_wrong_config_is_named(tmp_path, capsys):
    assert trial.main(["report", "--config", str(tmp_path / "none.yaml")]) == 2
    assert "none.yaml" in capsys.readouterr().err


def test_run_asks_for_the_password_without_showing_it(config_file, capsys, monkeypatch):
    """Through main(): input() for the name and the keys, getpass for the password."""
    api, typed = Api(), iter(["an", "q"])
    prompts = []
    client = httpx.Client
    monkeypatch.setattr("builtins.input", lambda prompt="": next(typed))
    monkeypatch.setattr("getpass.getpass", lambda prompt="": prompts.append(prompt) or PASSWORD)
    monkeypatch.setattr(
        trial.httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(api), **kwargs)
    )
    assert trial.main(["run", "--config", str(config_file), "--api", "http://platform"]) == 0
    assert api.logins == 1 and len(prompts) == 1
    assert PASSWORD not in capsys.readouterr().out


def test_a_report_into_a_file_survives_a_vietnamese_note(config_file):
    """Redirected on Windows, the output has a code page without these letters."""
    path = config_file.parent / "data" / "box-1" / "trials.csv"
    trial.save(path, Trial(T0, FREE, "Vios b\u1ea1c"))
    bridge = Path(trial.__file__).parents[1]
    done = subprocess.run(
        [sys.executable, "-m", "tools.trial", "report", "--config", str(config_file)],
        cwd=bridge, stdin=subprocess.DEVNULL, capture_output=True,
        env={**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"},
    )
    assert done.returncode == 0 and b"Vios b" in done.stdout


@pytest.mark.parametrize("address", ["localhost:8100", "http://a b"])
def test_a_wrong_api_address_is_no_traceback(config_file, capsys, monkeypatch, address):
    typed = iter(["an", "s", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(typed))
    monkeypatch.setattr("getpass.getpass", lambda prompt="": PASSWORD)
    trial.main(["run", "--config", str(config_file), "--api", address])
    said = capsys.readouterr()
    assert "no answer" in said.out or "trial:" in said.err
