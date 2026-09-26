"""Settings that must hold together - spec 2026-09-26 sections 4.4 and 6.2."""

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_the_defaults_hold_together():
    settings = Settings()
    assert (
        settings.sim_open_session_max_h,
        settings.card_not_returned_after_h,
        settings.db_lock_timeout_ms,
    ) == (2, 24, 5000)


@pytest.mark.parametrize(
    ("sim_hours", "card_hours"), [(0, 24), (-1, 24), (24, 24), (25, 24), (2, 2)]
)
def test_a_sim_session_must_close_before_its_card_could_be_blocked(sim_hours, card_hours):
    """The hourly sim sweep closes a simulated session after
    sim_open_session_max_h; sweep_cards_not_returned blocks a card after
    card_not_returned_after_h. The first must be a real time, and come first."""
    with pytest.raises(ValidationError, match="SIM_OPEN_SESSION_MAX_H"):
        Settings(sim_open_session_max_h=sim_hours, card_not_returned_after_h=card_hours)


def test_a_negative_lock_timeout_is_refused():
    with pytest.raises(ValidationError, match="db_lock_timeout_ms"):
        Settings(db_lock_timeout_ms=-1)


def test_a_lock_timeout_of_zero_means_no_limit():
    assert Settings(db_lock_timeout_ms=0).db_lock_timeout_ms == 0
