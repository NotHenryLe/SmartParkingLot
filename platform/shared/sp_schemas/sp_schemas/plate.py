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
    "normalise_plate",
    "format_plate",
    "correct_positional",
    "is_valid_plate",
    "plates_match",
    "VALID_PROVINCE_CODES",
]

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

#: NNL-NNNNN (5-digit, current) or NNL-NNNN (4-digit, still circulating),
#: with an optional second series letter.
_PLATE_RE = re.compile(r"^(\d{2})([A-Z]{1,2})(\d{4,5})$")


def normalise_plate(raw: str | None) -> str | None:
    """Strip separators and upper-case. '51K-123.45' -> '51K12345'.

    Returns None for None or for a string with no alphanumerics, so that an
    empty OCR result stays distinguishable from a plate that reads as ''.
    """
    if raw is None:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    return cleaned or None


def correct_positional(plate_norm: str) -> str:
    """Stage 1 of doc 03 section 2.1 - directional confusion mapping.

    Vietnamese plates have fixed character classes per position: two leading
    digits, one or two series letters, then four or five digits. Applying the
    confusion map *directionally* fixes most character-level OCR errors with no
    model retraining at all.

    The number of series letters is inferred from the total length, so a
    correction never changes how long the plate is.
    """
    if not plate_norm:
        return plate_norm

    chars = list(plate_norm.upper())
    n = len(chars)
    # 8 chars -> NN L NNNNN (1 series letter); 9 -> NN LL NNNNN; 7 -> NN L NNNN.
    letters = 2 if n == 9 else 1
    if n not in (7, 8, 9):
        return "".join(chars)

    for i in range(min(2, n)):
        chars[i] = _TO_DIGIT.get(chars[i], chars[i])
    for i in range(2, min(2 + letters, n)):
        chars[i] = _TO_LETTER.get(chars[i], chars[i])
    for i in range(2 + letters, n):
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
    """
    na, nb = normalise_plate(a), normalise_plate(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    return correct_positional(na) == correct_positional(nb)
