"""How often the vehicle check at the exits is wrong, and what it catches, on pairs of photos.

    python -m spl_ml.eval.gate_pairs --pairs ml/data/gate_pairs/own.csv --name gate-pairs-own

At the exit the platform compares the vehicle with the photo of its entry, and may hold the
barrier. This tool runs the recognizer once on each photo of a list (spl_ml.datasets.gate_pairs)
and gives every pair to the rules the platform ships, under the settings it ships. It writes
ml/reports/<date>-<name>.md and .json (spec 2026-12-23 sections 7.3 and 7.4).

It changes no setting: an admin does, in Settings. The report names no photo, plate or vehicle.
"""

import argparse
import base64
import hashlib
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import numpy as np
from sp_schemas.enums import AppearanceVerdict, PlateIssue, VehicleClass
from sp_schemas.recognition import RecognitionSettings, VehicleAnalysis

from spl_ml.console import utf8_output
from spl_ml.datasets.gate_pairs import Pair, read_list
from spl_ml.eval.report import write_report
from spl_ml.metrics import wilson_interval
from spl_ml.paths import BACKEND, DATA, MODELS_OUT
from spl_recognizer.pipeline import ImageError, Models, ModelsError, analyze

# The rules the platform ships, from this same checkout: a copy here would drift.
sys.path.append(str(BACKEND))

from app.services.gate_subject import all_plates, gate_subject
from app.services.recognition_images import UploadRejected, prepare
from app.services.recognition_rules import check_plate, compare_vehicles, plate_readable
from app.services.session_rules import EntryFacts, ExitFacts, exit_decision

#: A check may hold when this many pairs of the same vehicle give an interval of false holds that
#: ends at or below LIMIT (spec 7.4).
ENOUGH, LIMIT = 130, 0.03
_LIMIT = f"{100 * LIMIT:.0f} %"
#: The values of `appearance_low` that are tried.
LOWS = (0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85)
#: Any valid plate: read on both sides, so that only the look of the vehicles decides.
_PLATE = "51K12345"
PROGRESS_EVERY = 20


class Outcome(StrEnum):
    """What the barrier does with a vehicle whose plate matches."""

    HELD = "held"
    WARNED = "warned"
    PASSED = "passed"
    NOT_COMPARED = "not_compared"


NOT_GATE_PHOTOS = (
    "These are not gate photos. The figures show that the tool works and roughly how the rules"
    " behave; they decide nothing at a gate."
)
_FEW = "not enough pairs"
_CLASSES = {VehicleClass.CAR: "Cars", VehicleClass.MOTORBIKE: "Motorbikes"}
_KINDS = {
    "same": "the same vehicle",
    "different": "different vehicles",
    "same_model": "different vehicles of the same model",
}
#: The settings that each part of the report depends on.
_LOOK_SETTINGS = (
    "appearance_low",
    "appearance_high",
    "color_read",
    "type_read",
    "motorbike_similarity_hold",
)
_PLATE_SETTINGS = (
    "require_plate_on_vehicle",
    "plate_read",
    "plate_width_fail_px",
    "sharpness_fail",
    "dark_fail",
    "overexposed_fail",
    "tilt_fail_deg",
    "tilt_fail_deg_double",
)


@dataclass(frozen=True)
class Look:
    """What the platform keeps of one gate photo."""

    vehicle: VehicleAnalysis | None
    vector: list[float] | None
    plate_read: bool  # a plate that the gate reads, or would if it were on a vehicle
    plate_off_vehicle: bool  # and no vehicle of the class is around it


#: The Look of each photo that could be opened.
Looks = dict[tuple[VehicleClass, str], Look]


# --- the platform's rules --------------------------------------------------------------------


def look(models: Models, photo: bytes, vehicle_class: VehicleClass, s: RecognitionSettings) -> Look:
    """The vehicle and the plate that a gate of this class would choose in the photo.

    The gate's route checks each photo and encodes it again before the recognizer sees it, so it
    is done here too: UploadRejected for a photo that the gate would refuse."""
    analysis = analyze(models, prepare(photo).jpeg)
    subject = gate_subject(analysis, vehicle_class, None)
    vehicle = None if subject.vehicle is None else analysis.vehicles[subject.vehicle]
    vector = None
    if vehicle is not None and vehicle.embedding_b64:
        vector = np.frombuffer(base64.b64decode(vehicle.embedding_b64), "<f4").tolist()
    plate = None if subject.plate is None else all_plates(analysis)[subject.plate]
    # A plate with any issue is unreadable to the gate. One of them is what the report measures.
    off = PlateIssue.PLATE_NOT_ON_VEHICLE in subject.issues
    others = set(subject.issues) - {PlateIssue.PLATE_NOT_ON_VEHICLE}
    read = plate is not None and not others and plate_readable(plate, check_plate(plate, s), s)
    return Look(vehicle, vector, read, read and off)


def outcome(entry: Look, exit: Look, s: RecognitionSettings) -> Outcome:
    verdict = compare_vehicles(entry.vehicle, entry.vector, exit.vehicle, exit.vector, s).verdict
    if verdict is AppearanceVerdict.UNKNOWN:
        return Outcome.NOT_COMPARED
    decision = exit_decision(
        EntryFacts(plate=_PLATE, readable=True, source=None, card_kind=None, tag_plate=None),
        ExitFacts(captured=True, plate=_PLATE, readable=True),
        verdict,
    )
    if not decision.open:
        return Outcome.HELD
    return Outcome.WARNED if decision.needs_review else Outcome.PASSED


# --- counting --------------------------------------------------------------------------------


def _part(k: int, n: int) -> dict:
    return {"k": k, "share": k / n if n else None, "ci": wilson_interval(k, n)}


def tally(outcomes: Iterable[Outcome]) -> dict:
    """How many there are, and each outcome's count, share and 95 % Wilson interval."""
    counts = Counter(outcomes)
    n = counts.total()
    return {"n": n, **{o.value: _part(counts[o], n) for o in Outcome}}


def _held(t: dict) -> dict:
    """The pairs held among those that were compared: the others say nothing about the look."""
    n = t["n"] - t["not_compared"]["k"]
    return {"n": n, **_part(t["held"]["k"], n)}


def _by_kind(pairs: Sequence[Pair], looks: Looks, s: RecognitionSettings) -> dict[str, dict]:
    kinds = {
        "same": [p for p in pairs if p.same],
        "different": [p for p in pairs if not p.same],
        "same_model": [p for p in pairs if not p.same and p.same_model],
    }
    return {
        kind: tally(
            outcome(looks[p.vehicle_class, p.entry], looks[p.vehicle_class, p.exit], s)
            for p in of_kind
        )
        for kind, of_kind in kinds.items()
        if of_kind or kind != "same_model"
    }


def half(vehicle: str) -> int:
    """The half of the vehicles this one is in, 0 or 1. It depends on the name alone."""
    return hashlib.sha256(vehicle.encode()).digest()[-1] % 2


def _at(low: float, pairs: Sequence[Pair], looks: Looks, s: RecognitionSettings) -> dict:
    """False holds and catches with another `appearance_low`."""
    t = _by_kind(pairs, looks, s.model_copy(update={"appearance_low": low}))
    return {"low": low, "false_holds": _held(t["same"]), "catches": _held(t["different"])}


def choose(rows: list[dict]) -> float | None:
    """The highest value whose share of false holds is at most LIMIT: it catches the most."""
    shares = [(row["low"], row["false_holds"]["share"]) for row in rows]
    return max((low for low, share in shares if share is not None and share <= LIMIT), default=None)


def may_hold(
    wrong: int, n: int, gate_set: bool, what: str = "pairs of the same vehicle"
) -> tuple[bool, str]:
    """Whether a check may hold vehicles, by the design's line (spec 7.4), and why."""
    if not gate_set:
        return False, "These are not gate photos, so they decide nothing."
    if n < ENOUGH:
        return False, f"{n} {what}; {ENOUGH} are needed."
    end = wilson_interval(wrong, n)[1]
    why = f"{wrong} of {n} held wrongly; the interval ends at {_pct(end)}"
    if end <= LIMIT:
        return True, f"{why}."
    return False, f"{why}, above {_LIMIT}."


def _answer(
    held: dict, gate_set: bool, what: str = "compared pairs of the same vehicle"
) -> dict:
    may, why = may_hold(held["k"], held["n"], gate_set, what)
    return {"may": may, "why": why}


def _plate_pairs(pairs: Sequence[Pair], looks: Looks) -> dict:
    """The same vehicles whose plate was readable in both photos, and how many of them a gate
    holds because one photo shows no vehicle around it. One miss is enough to hold the driver."""
    same = [
        (looks[p.vehicle_class, p.entry], looks[p.vehicle_class, p.exit]) for p in pairs if p.same
    ]
    read = [(entry, exit) for entry, exit in same if entry.plate_read and exit.plate_read]
    held = sum(entry.plate_off_vehicle or exit.plate_off_vehicle for entry, exit in read)
    return {"n": len(read), **_part(held, len(read))}


def _measure_class(
    vehicle_class: VehicleClass,
    pairs: Sequence[Pair],
    looks: Looks,
    gate_set: bool,
    s: RecognitionSettings,
) -> dict:
    """Everything the report says about one class."""
    result = {"outcomes": _by_kind(pairs, looks, s)}
    # Whether motorbikes may be held is judged as if they were.
    as_held, judged = s, result["outcomes"]
    if vehicle_class is VehicleClass.MOTORBIKE:
        as_held = s.model_copy(update={"motorbike_similarity_hold": True})
        judged = result["outcomes_if_motorbikes_may_be_held"] = _by_kind(pairs, looks, as_held)

    photos = [one for (of_class, _), one in looks.items() if of_class is vehicle_class]
    read = [one for one in photos if one.plate_read]
    off = sum(one.plate_off_vehicle for one in read)
    result["plate"] = {"photos": len(photos), "n": len(read), **_part(off, len(read))}
    result["plate_pairs"] = _plate_pairs(pairs, looks)

    halves = [
        [p for p in pairs if half(p.vehicle_a) == half(p.vehicle_b) == side] for side in (0, 1)
    ]
    rows = [_at(low, halves[0], looks, as_held) for low in LOWS]
    chosen = choose(rows) if gate_set else None
    checked = None
    if chosen is not None:
        checked = _at(chosen, halves[1], looks, as_held)
        checked["may_hold"] = _answer(checked["false_holds"], gate_set)
    result["appearance_low"] = {"rows": rows, "chosen": chosen, "checked": checked}

    result["may_hold"] = {
        "look": _answer(_held(judged["same"]), gate_set),
        "plate": _answer(
            result["plate_pairs"],
            gate_set,
            "pairs of the same vehicle with a readable plate in both photos",
        ),
    }
    return result


# --- the report ------------------------------------------------------------------------------


def _pct(x: float) -> str:
    return f"{100 * x:.1f} %"


def _cell(part: dict, n: int) -> str:
    """A count with its share and interval."""
    if not n:
        return _FEW
    low, high = part["ci"]
    return f"{part['k']} ({_pct(part['share'])}; {100 * low:.1f}-{_pct(high)})"


def _settings(s: RecognitionSettings, names: Sequence[str]) -> str:
    def text(value) -> str:
        return {True: "on", False: "off"}[value] if isinstance(value, bool) else f"{value:g}"

    listed = ", ".join(f"`{name}` {text(getattr(s, name))}" for name in names)
    return f"Settings, as the platform ships them: {listed}."


def _outcome_table(by_kind: dict[str, dict]) -> str:
    lines = [
        "| Pairs of | n | Held | Warned | Passed | Not compared |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for kind, t in by_kind.items():
        cells = [_cell(t[o.value], t["n"]) for o in Outcome]
        lines.append(f"| {_KINDS[kind]} | {t['n']} | {' | '.join(cells)} |")
    return "\n".join(lines)


def _same_note(about: dict) -> str:
    """Stands beside the figures on the same vehicle when the list is not from a gate."""
    return (
        "Do not read the figures for the same vehicle as a rate of false holds. They are only as"
        f" good as the way these pairs were found: {about['same_by']}."
    )


def _read_first(classes: dict[VehicleClass, dict], about: dict) -> str:
    lines = [f"The photos: {about['source']}.", ""]
    if about["gate_set"]:
        lines += [f"How the same vehicle is known: {about['same_by']}.", ""]
    else:
        lines += [f"**{NOT_GATE_PHOTOS}**", ""]
        lines += ["What they do show is how the check treats two different vehicles:", ""]
    for vehicle_class, result in classes.items():
        for kind in ("same", "different") if about["gate_set"] else ("different",):
            t = result["outcomes"][kind]
            shares = [
                f"{_pct(t[o.value]['share'])} {o.value.replace('_', ' ')}"
                for o in Outcome
                if t["n"]
            ]
            lines.append(
                f"- {_CLASSES[vehicle_class]}, {t['n']} pairs of {_KINDS[kind]}:"
                f" {', '.join(shares) or _FEW}."
            )
    if not about["gate_set"]:
        lines += ["", _same_note(about)]
    return "\n".join(lines)


def _barrier(classes: dict[VehicleClass, dict], about: dict, s: RecognitionSettings) -> str:
    not_compared = "This check then lets the vehicle out."
    if s.require_plate_on_vehicle:
        not_compared = (
            "This check then lets the vehicle out, but the plate check usually holds it: a gate"
            " does not accept a plate that is on no vehicle."
        )
    lines = [
        "Each pair is an entry photo and an exit photo. It is judged as if the plate had been read"
        " on both and matched, so only the look of the vehicles decides. **Held**: the barrier"
        " stays closed until a guard answers. **Warned**: it opens and the guard is told."
        " **Passed**: it opens. **Not compared**: no vehicle was chosen in one of the photos."
        f" {not_compared}",
        "",
        "Each cell is a count, its share and the 95 % Wilson interval.",
        "",
        _settings(s, _LOOK_SETTINGS),
    ]
    for vehicle_class, result in classes.items():
        lines += ["", f"### {_CLASSES[vehicle_class]}", "", _outcome_table(result["outcomes"])]
        if held := result.get("outcomes_if_motorbikes_may_be_held"):
            lines += ["", "With `motorbike_similarity_hold` on:", "", _outcome_table(held)]
        if not about["gate_set"]:
            lines += ["", _same_note(about)]
    return "\n".join(lines)


def _plates(classes: dict[VehicleClass, dict], s: RecognitionSettings) -> str:
    if s.require_plate_on_vehicle:
        what = (
            "A gate does not accept a readable plate when no vehicle of its class is found around"
            " it. When the vehicle is there and the detector missed it, an honest driver is held."
        )
    else:
        what = (
            "`require_plate_on_vehicle` is off, so a gate does not apply this check. The table"
            " shows how often it would find no vehicle around a readable plate."
        )
    lines = [
        what + " A photo with two different numbers is not counted: a gate reads neither.",
        "",
        _settings(s, _PLATE_SETTINGS),
        "",
        "| Class | Photos | With a readable plate | Of these, no vehicle around it |",
        "|---|---:|---:|---:|",
    ]
    for vehicle_class, result in classes.items():
        plate = result["plate"]
        cell = _cell(plate, plate["n"]) if plate["n"] else "not enough photos"
        lines.append(
            f"| {_CLASSES[vehicle_class]} | {plate['photos']} | {plate['n']} | {cell} |"
        )
    return "\n".join(lines)


def _chosen(low: dict, s: RecognitionSettings) -> str:
    if low["chosen"] is None:
        if not low["rows"][0]["false_holds"]["n"]:
            return f"Nothing is chosen: {_FEW} of the same vehicle."
        return f"Nothing is chosen: every value holds more than {_LIMIT} of them wrongly."
    held, caught = low["checked"]["false_holds"], low["checked"]["catches"]
    answer = low["checked"]["may_hold"]
    text = (
        f"Chosen: {low['chosen']:.2f}, the highest value that wrongly holds at most {_LIMIT} in"
        " this half. On the other half of the vehicles it gives:"
        f"\n\n- false holds, of {held['n']} pairs: {_cell(held, held['n'])}"
        f"\n- catches, of {caught['n']} pairs: {_cell(caught, caught['n'])}"
        f"\n\nMay it hold with this value? {'Yes' if answer['may'] else 'No'}: {answer['why']}"
    )
    if low["chosen"] == s.appearance_low:
        text += (
            " That is the shipped value, so there is nothing to change; the next section judges"
            " it on all the vehicles."
        )
    return text


def _other_values(classes: dict[VehicleClass, dict], about: dict, s: RecognitionSettings) -> str:
    lines = [
        "A higher value holds more vehicles, right and wrong ones. The table is from one half of"
        " the vehicles; pairs across the two halves are left out, and so are pairs that were not"
        " compared. **False holds** are of the same vehicle, **catches** of two different ones.",
    ]
    if VehicleClass.MOTORBIKE in classes:
        lines[0] += " Motorbikes are counted with `motorbike_similarity_hold` on."
    if about["gate_set"]:
        lines[0] += " A value is chosen on this half and checked on the other."
    else:
        lines += [
            "",
            "No value is chosen here: the best value for photos that are not from a gate need not"
            " be the best one at a gate.",
        ]
    for vehicle_class, result in classes.items():
        low = result["appearance_low"]
        lines += [
            "",
            f"### {_CLASSES[vehicle_class]}",
            "",
            "| `appearance_low` | Same vehicle | False holds | Different vehicles | Catches |",
            "|---|---:|---:|---:|---:|",
        ]
        for row in low["rows"]:
            held, caught = row["false_holds"], row["catches"]
            shipped = " (shipped)" if row["low"] == s.appearance_low else ""
            lines.append(
                f"| {row['low']:.2f}{shipped} | {held['n']} | {_cell(held, held['n'])} |"
                f" {caught['n']} | {_cell(caught, caught['n'])} |"
            )
        if about["gate_set"]:
            lines += ["", _chosen(low, s)]
    lines.append("")
    if about["gate_set"]:
        lines.append(
            "This tool changes nothing: an admin sets the value in Settings. One value serves cars"
            " and motorbikes."
        )
    else:
        lines.append(
            "The false holds are of the same pairs as in the tables above, so the warning there"
            " holds here too: do not read them as a rate of false holds."
        )
    return "\n".join(lines)


def _may_hold(classes: dict[VehicleClass, dict], about: dict, s: RecognitionSettings) -> str:
    if not about["gate_set"]:
        [why] = {line["why"] for result in classes.values() for line in result["may_hold"].values()}
        return f"{why} The settings stay as they are."
    lines = [
        f"The design's line: at least {ENOUGH} pairs of the same vehicle, and a 95 % interval of"
        f" false holds that ends at or below {_LIMIT}. The look is judged with `appearance_low`"
        f" {s.appearance_low:g}, the shipped value, and the answer holds for that value only.",
        "",
        "The plate is judged by vehicles, not by photos: when one of the two photos shows no"
        " vehicle around the plate, this check holds the driver.",
        "",
        "Until the look of motorbikes reaches the line, the check only warns about them; an"
        " admin then turns `motorbike_similarity_hold` on in Settings. Cars are held from the"
        " start, so a \"no\" for them means: not confirmed, look at this before a real gate"
        " depends on it.",
        "",
        "| Class | Check | May it hold? | Why |",
        "|---|---|---|---|",
    ]
    checks = {"look": "the look of the vehicle", "plate": "the plate is on a vehicle"}
    for vehicle_class, result in classes.items():
        for check, line in result["may_hold"].items():
            answer = "yes" if line["may"] else "no"
            lines.append(
                f"| {_CLASSES[vehicle_class]} | {checks[check]} | {answer} | {line['why']} |"
            )
    return "\n".join(lines)


def _limits(listed: list[str], not_opened: int, pairs_left_out: int) -> str:
    limits = [
        "Pairs of different vehicles share their photos, so they are not independent, and their"
        " intervals are narrower than they should be.",
    ]
    if not_opened:
        photos = "1 photo" if not_opened == 1 else f"{not_opened} photos"
        limits.append(f"{photos} could not be opened; {pairs_left_out} pairs are left out.")
    else:
        limits.append("Every photo could be opened.")
    return "\n".join(f"- {limit}" for limit in limits + listed)


# --- the command -----------------------------------------------------------------------------


def _look_at_all(
    photos: Sequence[tuple[VehicleClass, str]], data: Path, models: Models, s: RecognitionSettings
) -> Looks:
    looks: Looks = {}
    for i, (vehicle_class, photo) in enumerate(photos, start=1):
        try:
            looks[vehicle_class, photo] = look(
                models, (data / photo).read_bytes(), vehicle_class, s
            )
        except (ImageError, UploadRejected) as error:
            print(f"left out: {photo}: {error}")
        if i % PROGRESS_EVERY == 0 or i == len(photos):
            print(f"{i} of {len(photos)} photos", flush=True)
    return looks


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pairs", type=Path, required=True, help="the list, a .csv file")
    parser.add_argument("--name", required=True, help="the report's name, without the date")
    parser.add_argument("--data", type=Path, default=DATA, help="where the photos' paths start")
    parser.add_argument("--models", type=Path, default=MODELS_OUT)
    args = parser.parse_args(argv)
    utf8_output()

    try:
        pairs, about = read_list(args.pairs)
        photos = list(dict.fromkeys((p.vehicle_class, x) for p in pairs for x in (p.entry, p.exit)))
        missing = [photo for _, photo in photos if not (args.data / photo).is_file()]
        if missing:
            more = f" (and {len(missing) - 1} more)" if len(missing) > 1 else ""
            raise ValueError(f"no such photo: {args.data / missing[0]}{more}")
        models = Models.load(args.models)
    except (OSError, ValueError, ModelsError) as error:
        print(error, file=sys.stderr)
        return 2

    s = RecognitionSettings()
    looks = _look_at_all(photos, args.data, models, s)
    opened = [
        p
        for p in pairs
        if (p.vehicle_class, p.entry) in looks and (p.vehicle_class, p.exit) in looks
    ]
    not_opened, left_out = len(photos) - len(looks), len(pairs) - len(opened)
    classes = {
        c: _measure_class(
            c, [p for p in opened if p.vehicle_class is c], looks, about["gate_set"], s
        )
        for c in dict.fromkeys(p.vehicle_class for p in pairs)
    }

    vehicles = {
        c: len({v for p in pairs if p.vehicle_class is c for v in (p.vehicle_a, p.vehicle_b)})
        for c in classes
    }
    size = ", ".join(f"{n} {_CLASSES[c].lower()}" for c, n in vehicles.items())
    data = {
        "test_sets": [
            f"{about['source']}; licence: {about['licence']}; {size}, {len(photos)} photos,"
            f" {len(pairs)} pairs"
        ],
        "gate_set": about["gate_set"],
        "same_by": about["same_by"],
        "settings": s.model_dump(),
        "models": models.versions,
        "limits": about["limits"],
        "photos_not_opened": not_opened,
        "pairs_left_out": left_out,
        "classes": {c.value: result for c, result in classes.items()},
    }
    sections = [
        ("Read this first", _read_first(classes, about)),
        ("What the barrier would do", _barrier(classes, about, s)),
        ("A plate without a vehicle", _plates(classes, s)),
        ("Other values of `appearance_low`", _other_values(classes, about, s)),
        ("May the check hold?", _may_hold(classes, about, s)),
        ("Limits", _limits(about["limits"], not_opened, left_out)),
    ]
    title = "The vehicle check at the exits, on pairs of photos"
    if not about["gate_set"]:
        title += " that are not gate photos"
    path = write_report(args.name, title, sections, data)
    print(sections[0][1])
    print(f"written: {path.as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
