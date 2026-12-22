"""Majority voting over a branch's last few votes. Each branch has its own voter."""

from collections import deque

from sp_schemas.enums import SlotState

#: How many votes are looked at, and how many of them confirm FREE or OCCUPIED.
WINDOW = 3
NEEDED = 2


class MajorityVoter:
    """A state is confirmed once enough of the last WINDOW votes agree on it."""

    def __init__(self, unknown_needs: int) -> None:
        #: UNKNOWN can ask for more agreement than the other two states.
        self._unknown_needs = unknown_needs
        self._votes: deque[SlotState] = deque(maxlen=WINDOW)
        #: The confirmed state, or None before the first confirmation.
        self.state: SlotState | None = None

    def vote(self, state: SlotState | None) -> bool:
        """Record a vote; None abstains and records nothing. True when the
        confirmed state has just changed."""
        if state is None:
            return False
        self._votes.append(state)
        needed = self._unknown_needs if state is SlotState.UNKNOWN else NEEDED
        if state is self.state or self._votes.count(state) < needed:
            return False
        self.state = state
        return True

    def clear_votes(self) -> None:
        """Forget the votes and keep the confirmed state."""
        self._votes.clear()

    def expire(self) -> None:
        """The evidence is too old: UNKNOWN at once, and the votes go."""
        self.clear_votes()
        self.state = SlotState.UNKNOWN

    def reset(self) -> None:
        self.clear_votes()
        self.state = None
