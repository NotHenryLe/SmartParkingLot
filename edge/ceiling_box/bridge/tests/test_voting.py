"""Two of the last three votes confirm a state."""

from sp_schemas.enums import SlotState

from box_bridge.voting import MajorityVoter

F, OCC, U = SlotState.FREE, SlotState.OCCUPIED, SlotState.UNKNOWN


def test_two_of_three_confirms():
    v = MajorityVoter(unknown_needs=3)
    assert [v.vote(s) for s in (F, F, OCC, F, OCC, OCC)] == [False, True, False, False, True, False]
    assert v.state is OCC


def test_unknown_needs_three_for_sonar_and_two_for_camera():
    sonar, camera = MajorityVoter(3), MajorityVoter(2)
    for v in (sonar, camera):
        v.vote(F)
        v.vote(F)
        v.vote(U)
        v.vote(U)
    assert (sonar.state, camera.state) == (F, U)
    sonar.vote(U)
    assert sonar.state is U


def test_abstaining_keeps_the_state():
    v = MajorityVoter(2)
    v.vote(OCC)
    v.vote(OCC)
    assert [v.vote(None) for _ in range(5)] == [False] * 5 and v.state is OCC


def test_abstaining_does_not_push_votes_out_of_the_window():
    v = MajorityVoter(2)
    assert [v.vote(s) for s in (OCC, None, None, None, OCC)] == [False] * 4 + [True]


def test_reset_forgets_everything():
    v = MajorityVoter(2)
    v.vote(OCC)
    v.vote(OCC)
    v.reset()
    assert v.state is None and v.vote(OCC) is False


def test_clearing_the_votes_keeps_the_state():
    v = MajorityVoter(2)
    v.vote(OCC)
    v.vote(OCC)
    v.vote(F)
    v.clear_votes()
    assert v.state is OCC
    assert v.vote(F) is False  # the F from before no longer counts
    assert v.vote(F) is True


def test_expiring_makes_the_state_unknown_and_drops_the_votes():
    v = MajorityVoter(2)
    v.vote(OCC)
    v.vote(OCC)
    v.expire()
    assert v.state is U
    assert v.vote(OCC) is False  # the votes from before no longer count
    assert v.vote(OCC) is True
