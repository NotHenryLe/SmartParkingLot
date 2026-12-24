"""The gate cameras' tokens and the settings behind them - plan 5b. No database."""

import pytest
from pydantic import ValidationError

from app.config import Settings, settings
from app.services.gate_capture import gate_token

SECRET = "test-only-gate-capture-secret-0123456789"


def test_a_gates_token_is_made_from_the_secret_and_its_id(monkeypatch):
    monkeypatch.setattr(settings, "gate_capture_secret", SECRET)
    token = gate_token("gate-car-in")
    assert token == "bee9e4ad741d68ed3e3e6d730d50f7c8a2fef084dea6e16810a90dc28734b969"
    assert gate_token("gate-car-out") != token


def test_without_a_secret_there_is_no_token(monkeypatch):
    monkeypatch.setattr(settings, "gate_capture_secret", None)
    assert gate_token("gate-car-in") is None


@pytest.mark.parametrize("value", [None, "", "   "])
def test_a_blank_secret_is_no_secret(value):
    assert Settings(gate_capture_secret=value).gate_capture_secret is None


def test_a_secret_of_32_characters_is_accepted():
    assert Settings(gate_capture_secret="s" * 32).gate_capture_secret == "s" * 32


@pytest.mark.parametrize("name", ["gate_capture_secret", "sim_control_token", "jwt_secret"])
def test_a_short_secret_is_refused_by_name_and_never_shown(name):
    """The backend's log shows this error when it does not start."""
    short = SECRET[:31]
    with pytest.raises(ValidationError, match=name.upper()) as caught:
        Settings(**{name: short})
    assert short not in str(caught.value)
    assert short[:12] not in repr(caught.value)


def test_another_settings_error_shows_no_secret(monkeypatch):
    """A rule about two settings is told with every setting as its input."""
    monkeypatch.setenv("GATE_CAPTURE_SECRET", SECRET)
    with pytest.raises(ValidationError) as caught:
        Settings(sim_open_session_max_h=0)
    assert SECRET[:12] not in str(caught.value)


def test_the_gate_waits_are_five_seconds():
    defaults = Settings()
    assert (defaults.gate_analysis_timeout_s, defaults.gate_capture_grace_s) == (5.0, 5.0)
