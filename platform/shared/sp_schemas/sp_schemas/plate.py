"""Vietnamese plate normalisation and the positional confusion corrector.

This lives in the shared contract rather than in the gate node because
plate_norm must be computed *identically* by the edge node that reads a plate
and by the backend that later compares entry against exit. Two implementations
would drift, and the drift would show up as a false mismatch at the barrier
with a driver waiting.

Reference: doc 03 sections 2 and 2.1; CON-1 (TT 24/2023/TT-BCA).
"""

import re

__all__ = [
    "CHAR_CLASSES",
    "normalise_plate",
    "format_plate",
    "correct_positional",
    "is_valid_plate",
    "plates_match",
    "VALID_PROVINCE_CODES",
]

#: The OCR classes; a class id is the index into this string. The recognizer, the
#: training scripts and the recognition export all read it from here.
CHAR_CLASSES = "0123456789ABCDEFGHKLMNPSTUVXYZ"

#: Province codes in current use. A code outside this set is strong evidence of
#: an OCR error - doc 03 says use it to trigger a re-read, never to reject a car.
VALID_PROVINCE_CODES: frozenset[str] = frozenset(
    {
        "11", "12", "14", "15", "16", "17", "18", "19", "20", "21", "22", "23",
        "24", "25", "26", "27", "28", "29", "30", "31", "32", "33", "34", "35",
        "36", "37", "38", "39", "40", "41", "43", "47", "48", "49", "50", "51",
        "52", "53", "54", "55", "56", "57", "58", "59", "60", "61", "62", "63",
        "64", "65", "66", "67", "68", "69", "70", "71", "72", "73", "74", "75",
        "76", "77", "78", "79", "81", "82", "83", "84", "85", "86", "88", "89",
        "90", "92", "93", "94", "95", "97", "98", "99",
    }
)

#: At a position that must be a digit, these letters are the observed confusions.
_TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2",
             "S": "5", "G": "6", "T": "7", "B": "8"}

#: At a position that must be a letter, the reverse.
_TO_LETTER = {"0": "D", "1": "L", "8": "B", "5": "S", "2": "Z", "6": "G", "7": "T"}

#: NN + series + digits. The series is one letter, optionally followed by a
#: second letter OR a digit: 51K, 51AB and 59F1 are all legal. Doc 03 section 2.
#:
#: The second series character is matched lazily (`??`, not `?`): for an
#: 8-char string, "one letter + 5 digits" and "two chars + 4 digits" are both
#: grammatically legal, and a greedy `?` always prefers the second reading -
#: which silently misparses every ordinary 5-digit plate (e.g. "51K12345"
#: -> series "K1", digits "2345") without changing is_valid_plate's answer,
#: only format_plate's digit grouping. Lazy matching tries the shorter series
#: first and only expands to two characters when the remaining tail cannot
#: be read as 4-5 digits on its own - e.g. "59F123456", where 6 leftover
#: characters cannot satisfy \d{4,5} unless the series absorbs one of them.
_PLATE_RE = re.compile(r"^(\d{2})([A-Z][A-Z0-9]??)(\d{4,5})$")


def normalise_plate(raw: str | None) -> str | None:
    """Strip separators and upper-case. '51K-123.45' -> '51K12345'.

    Returns None for None or for a string with no alphanumerics, so that an
    empty OCR result stays distinguishable from a plate that reads as ''.
    """
    if raw is None:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    return cleaned or None


#: Where the run of trailing digits starts, per total length:
#:
#:     7 = NN A NNNN                       -> digits from index 3
#:     8 = NN A NNNNN  or  NN AA NNNN      -> index 3 is a digit in one reading,
#:                                            a letter in the other
#:     9 = NN AA NNNNN                     -> index 3 is the 2nd series char,
#:                                            which may be a letter or a digit
#:
#: So index 3 is the one position whose character class is not determined, and it
#: is left untouched. Knowing the vehicle class does NOT resolve it: 51K12345 and
#: 51AB1234 are both cars; 59F123456 and 59AB23456 are both motorbikes.
_FIRST_DIGIT_INDEX = {7: 3, 8: 4, 9: 4}


def correct_positional(plate_norm: str) -> str:
    """Stage 1 of doc 03 section 2.1 - directional confusion mapping.

    Applies the confusion map only at positions whose character class is the same
    in every legal reading of a string this long. A silent wrong correction is
    worse than no correction: it produces a plate that still validates, and the
    error surfaces later as a false mismatch at a barrier with a driver waiting.
    """
    if not plate_norm:
        return plate_norm

    chars = list(plate_norm.upper())
    first_digit = _FIRST_DIGIT_INDEX.get(len(chars))
    if first_digit is None:
        return "".join(chars)

    chars[0] = _TO_DIGIT.get(chars[0], chars[0])
    chars[1] = _TO_DIGIT.get(chars[1], chars[1])
    chars[2] = _TO_LETTER.get(chars[2], chars[2])
    for i in range(first_digit, len(chars)):
        chars[i] = _TO_DIGIT.get(chars[i], chars[i])
    return "".join(chars)


def is_valid_plate(plate_norm: str | None) -> bool:
    """Stage 2 - format plus province whitelist."""
    if not plate_norm:
        return False
    m = _PLATE_RE.match(plate_norm)
    if m is None:
        return False
    return m.group(1) in VALID_PROVINCE_CODES


def format_plate(plate_norm: str | None) -> str | None:
    """Rebuild the display form: '51K12345' -> '51K-123.45'.

    Separators are printed inconsistently on real plates, so the display form is
    reconstructed from the known format rather than preserved from the OCR.
    """
    if not plate_norm:
        return None
    m = _PLATE_RE.match(plate_norm)
    if m is None:
        return plate_norm
    province, series, digits = m.groups()
    if len(digits) == 5:
        tail = f"{digits[:3]}.{digits[3:]}"
    else:
        tail = digits
    return f"{province}{series}-{tail}"


def plates_match(a: str | None, b: str | None) -> bool:
    """Exit-time comparison (FR-4.5).

    Compares normalised forms, and also accepts a match after positional
    correction: an entry read of '51K12345' and an exit read of '51KI2345'
    are the same car, and holding the barrier over a single confusable
    character would be a false alarm at the driver's expense.

    Beyond that, a pair whose corrected forms differ ONLY at index 3 - where
    the two characters are a known OCR confusion pair - is also accepted.

    This tolerance intentionally does NOT live in correct_positional, and
    must not be moved there. At length 8 or 9, index 3 is a digit in one
    legal reading and a letter in the other (see _FIRST_DIGIT_INDEX), so a
    function that sees only one string cannot resolve it without guessing -
    and guessing there is exactly the bug this task exists to remove
    (correct_positional used to force '51AB1234' to '51A81234', a corrupted
    plate that still validated). plates_match sees TWO reads of the same
    car, which is strictly more information: if they agree everywhere
    except that one structurally-ambiguous position, and the two characters
    are a documented confusion (e.g. 'B'/'8', '1'/'I', '1'/'L'), that is one
    car with one misread character, not two different cars - and holding
    the barrier over it would be the same false alarm FR-4.5 exists to
    prevent. Do not "simplify" this back into correct_positional.
    """
    na, nb = normalise_plate(a), normalise_plate(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    ca, cb = correct_positional(na), correct_positional(nb)
    if ca == cb:
        return True
    # Index 3 only, lengths 8/9 only - length 7's index 3 is a determined
    # digit and correct_positional already resolved it in the comparison
    # above. Every other position must match exactly; only the one
    # structurally-ambiguous character may differ, and only as a genuine
    # confusion (checked via _TO_DIGIT/_TO_LETTER in both directions, since
    # several letters map to the same digit - e.g. O, Q and D all -> '0' -
    # without being confusable with each other).
    if (
        len(ca) == len(cb)
        and len(ca) in (8, 9)
        and ca[:3] == cb[:3]
        and ca[4:] == cb[4:]
    ):
        x, y = ca[3], cb[3]
        if (
            _TO_DIGIT.get(x) == y
            or _TO_DIGIT.get(y) == x
            or _TO_LETTER.get(x) == y
            or _TO_LETTER.get(y) == x
        ):
            return True
    return False
