"""The exit decision, the outcome sentence and the unreadable streak - plan 4d, spec 6.6."""

import pytest
from sp_schemas import (
    AlertKind,
    AlertSeverity,
    AppearanceVerdict,
    CardKind,
    DuplicateOutcome,
    ExitHoldReason,
    PlateSource,
)

from app.services.session_rules import (
    EntryFacts,
    ExitDecision,
    ExitFacts,
    case_blocks,
    exit_decision,
    expected_exit_plate,
    outcome_sentence,
    unreadable_streak,
)

A = AppearanceVerdict
H = ExitHoldReason
K, SEV = AlertKind, AlertSeverity
PLATE, OTHER = "51K12345", "30A99999"


def entry(plate=PLATE, readable=True, source=PlateSource.OCR, kind=CardKind.GUEST, tag=None):
    return EntryFacts(plate, readable, source, kind, tag)


def out(captured=True, plate=PLATE, readable=True):
    return ExitFacts(captured, plate, readable)


MISMATCH = (K.PLATE_MISMATCH, SEV.CRITICAL)
UNREADABLE = (K.PLATE_UNREADABLE, SEV.CRITICAL)
OUTAGE = (K.EXIT_CAMERA_OUTAGE, SEV.CRITICAL)
LOOKS = (K.APPEARANCE_MISMATCH, SEV.WARNING)
LOOKS_HOLD = (K.APPEARANCE_MISMATCH, SEV.CRITICAL)
INSIDE = (K.DUPLICATE_PLATE, SEV.CRITICAL)
TAG_ENTRY = entry(None, False, None, CardKind.REGISTERED, PLATE)
MANUAL_ENTRY = entry(PLATE, False, PlateSource.MANUAL)
NO_CAPTURE = out(captured=False, plate=None, readable=False)
UNREAD_EXIT = out(plate=None, readable=False)

HOLD_MISMATCH = (False, H.PLATE_MISMATCH, False, False, PLATE, MISMATCH)
HOLD_UNREAD = (False, H.PLATE_UNREADABLE, False, False, PLATE, UNREADABLE)
HOLD_UNREAD_BLIND = (False, H.PLATE_UNREADABLE, False, False, None, UNREADABLE)
HOLD_LOOKS = (False, H.APPEARANCE_MISMATCH, False, False, PLATE, LOOKS_HOLD)
HOLD_DUPLICATE = (False, H.DUPLICATE_PLATE, False, False, PLATE, INSIDE)
HOLD_DUPLICATE_OUTAGE = (False, H.DUPLICATE_PLATE, False, True, PLATE, INSIDE)
HOLD_DUPLICATE_BLIND = (False, H.DUPLICATE_PLATE, False, False, None, INSIDE)
OPEN_CLEAN = (True, None, False, False, PLATE, None)
OPEN_LOOKS = (True, None, True, False, PLATE, LOOKS)
OPEN_OUTAGE = (True, None, True, True, PLATE, OUTAGE)
OPEN_OUTAGE_BLIND = (True, None, True, True, None, OUTAGE)

# id, entry, exit, appearance, then (open, hold, needs_review, capture_missing, expected, alert)
ROWS = [
    ("mismatch", entry(), out(plate=OTHER), A.MATCH, HOLD_MISMATCH),
    ("mismatch-any-appearance", entry(), out(plate=OTHER), A.UNKNOWN, HOLD_MISMATCH),
    ("no-capture", entry(), NO_CAPTURE, A.UNKNOWN, OPEN_OUTAGE),
    ("no-capture-blind-entry", entry(None, False), NO_CAPTURE, A.UNKNOWN, OPEN_OUTAGE_BLIND),
    ("guest-blind-entry-readable-exit", entry(None, False), out(), A.UNKNOWN, HOLD_UNREAD_BLIND),
    ("unreadable-exit", entry(), UNREAD_EXIT, A.MATCH, HOLD_UNREAD),
    ("both-unreadable", entry(None, False), UNREAD_EXIT, A.UNKNOWN, HOLD_UNREAD_BLIND),
    ("appearance-mismatch", entry(), out(), A.MISMATCH, HOLD_LOOKS),
    ("appearance-uncertain", entry(), out(), A.UNCERTAIN, OPEN_LOOKS),
    ("appearance-match", entry(), out(), A.MATCH, OPEN_CLEAN),
    ("appearance-unknown", entry(), out(), A.UNKNOWN, OPEN_CLEAN),
    ("typed-entry-matches", MANUAL_ENTRY, out(), A.UNKNOWN, OPEN_CLEAN),
    ("typed-entry-differs", MANUAL_ENTRY, out(plate=OTHER), A.UNKNOWN, HOLD_MISMATCH),
    ("tag-unreadable-entry-matching-exit", TAG_ENTRY, out(), A.MISMATCH, HOLD_LOOKS),
    ("tag-unreadable-entry-matching-exit-match", TAG_ENTRY, out(), A.MATCH, OPEN_CLEAN),
    ("typed-entry-appearance-mismatch", MANUAL_ENTRY, out(), A.MISMATCH, HOLD_LOOKS),
    ("tag-unreadable-entry-other-exit", TAG_ENTRY, out(plate=OTHER), A.UNKNOWN, HOLD_MISMATCH),
]

# The same columns, for a session whose plate is already inside (spec 2026-12-23 section 5.4).
DUPLICATE_ROWS = [
    ("duplicate", entry(), out(), A.MATCH, HOLD_DUPLICATE),
    ("duplicate-no-capture", entry(), NO_CAPTURE, A.UNKNOWN, HOLD_DUPLICATE_OUTAGE),
    ("duplicate-plates-differ", entry(), out(plate=OTHER), A.MATCH, HOLD_MISMATCH),
    ("duplicate-unreadable-exit", entry(), UNREAD_EXIT, A.MATCH, HOLD_DUPLICATE),
    ("duplicate-blind-entry", entry(None, False), out(), A.UNKNOWN, HOLD_DUPLICATE_BLIND),
    ("duplicate-appearance-mismatch", entry(), out(), A.MISMATCH, HOLD_DUPLICATE),
]


@pytest.mark.parametrize(
    ("ent", "ext", "appearance", "duplicate", "result"),
    [(*r[1:4], False, r[4]) for r in ROWS] + [(*r[1:4], True, r[4]) for r in DUPLICATE_ROWS],
    ids=[r[0] for r in ROWS + DUPLICATE_ROWS],
)
def test_exit_decision_rows(ent, ext, appearance, duplicate, result):
    assert exit_decision(ent, ext, appearance, duplicate) == ExitDecision(*result)


@pytest.mark.parametrize(
    ("checked", "closed", "outcome", "blocks"),
    [
        (False, False, None, True),
        (True, False, None, False),
        (False, True, DuplicateOutcome.COPIED_PLATE, True),
        (False, True, DuplicateOutcome.STALE_SESSION, False),
        (False, True, DuplicateOutcome.MISREAD, False),
        (False, True, DuplicateOutcome.BOTH_RIGHT, False),
        (False, True, None, False),
        (True, True, DuplicateOutcome.COPIED_PLATE, False),
    ],
)
def test_case_blocks(checked, closed, outcome, blocks):
    assert case_blocks(checked, closed, outcome) is blocks


@pytest.mark.parametrize(
    ("ent", "expected"),
    [
        (entry(), PLATE),
        (entry(None, False), None),
        (entry(PLATE, False), None),
        (MANUAL_ENTRY, PLATE),
        (entry(PLATE, False, PlateSource.OCR, CardKind.REGISTERED, OTHER), OTHER),
        (entry(None, False, None, CardKind.REGISTERED, None), None),
        (entry(None, False, None, CardKind.GUEST, OTHER), None),
    ],
)
def test_expected_exit_plate(ent, expected):
    assert expected_exit_plate(ent) == expected


def _decision(**kw) -> ExitDecision:
    base = dict(
        open=True,
        hold_reason=None,
        needs_review=False,
        capture_missing=False,
        expected=PLATE,
        alert=None,
    )
    base.update(kw)
    return ExitDecision(**base)


def test_outcome_sentences():
    assert outcome_sentence(_decision()) == "Barrier would open."
    assert (
        outcome_sentence(_decision(open=False, hold_reason=H.PLATE_UNREADABLE, expected=None))
        == "Barrier would hold: entry plate unreadable."
    )
    assert (
        outcome_sentence(_decision(open=False, hold_reason=H.PLATE_UNREADABLE))
        == "Barrier would hold: exit plate unreadable."
    )
    assert (
        outcome_sentence(_decision(open=False, hold_reason=H.PLATE_MISMATCH))
        == "Barrier would hold: plates differ."
    )
    assert (
        outcome_sentence(_decision(open=False, hold_reason=H.APPEARANCE_MISMATCH))
        == "Barrier would hold: the vehicles look different."
    )
    assert (
        outcome_sentence(_decision(open=False, hold_reason=H.DUPLICATE_PLATE))
        == "Barrier would hold: another vehicle is inside on this plate."
    )
    assert (
        outcome_sentence(_decision(needs_review=True, alert=LOOKS))
        == "Barrier would open; flagged for review: the vehicles may be different."
    )
    # A flag for another reason is not the appearance sentence.
    assert outcome_sentence(_decision(needs_review=True)) == "Barrier would open."


def test_outcome_sentence_refuses_a_missing_capture():
    with pytest.raises(ValueError, match="missing capture"):
        outcome_sentence(_decision(needs_review=True, capture_missing=True, alert=OUTAGE))


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        ([True, True, True], True),
        ([True, True, False], False),
        ([False, True, True, True], False),
        ([True, False] * 5, True),
        ([True, False] * 4 + [True], False),
        ([False] * 5 + [True] * 5, True),
        ([False] * 6 + [True] * 4, False),
        ([False] * 10 + [True] * 5, False),
        ([], False),
    ],
)
def test_unreadable_streak_rows(items, expected):
    assert unreadable_streak(items, 3, 10, 0.5) is expected
