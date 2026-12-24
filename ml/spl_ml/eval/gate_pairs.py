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
import csv
import hashlib
import json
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
from spl_ml.datasets.body_type import VTID2
from spl_ml.datasets.gate_pairs import COLUMNS, SAME_CAR
from spl_ml.eval.report import write_report
from spl_ml.metrics import wilson_interval
from spl_ml.paths import BACKEND, DATA, MODELS_OUT
from spl_recognizer.pipeline import ImageError, Models, ModelsError, analyze

# The rules the platform ships, from this same checkout: a copy here would drift.
sys.path.append(str(BACKEND))

from app.services.gate_subject import all_plates, gate_subject
from app.services.recognition_rules import check_plate, compare_vehicles, plate_readable
from app.services.session_rules import EntryFacts, ExitFacts, exit_decision

#: A check may hold when this many cases give an interval that ends at or below LIMIT (spec 7.4).
ENOUGH, LIMIT = 130, 0.03
_LIMIT = f"{100 * LIMIT:.0f} %"
#: The values of `appearance_low` that are tried.
LOWS = (0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85)
#: Any valid plate: read on both sides, so that only the look of the vehicles decides.
_PLATE = "51K12345"
#: What the list's .json must say.
_ABOUT = ("source", "licence", "gate_set", "same_by")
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
    plate_read: bool  # a readable plate was chosen
    plate_off_vehicle: bool  # and no vehicle of the class is around it


@dataclass(frozen=True)
class Pair:
    vehicle_class: VehicleClass
    entry: str  # both photos relative to the data folder
    exit: str
    vehicle_a: str
    vehicle_b: str
    same_model: bool  # two vehicles that are known to be of one model

    @property
    def same(self) -> bool:
        return self.vehicle_a == self.vehicle_b


#: The Look of each photo that could be opened.
Looks = dict[tuple[VehicleClass, str], Look]


# --- the platform's rules --------------------------------------------------------------------


def look(models: Models, photo: bytes, vehicle_class: VehicleClass, s: RecognitionSettings) -> Look:
    """The vehicle and the plate that a gate of this class would choose in the photo."""
    analysis = analyze(models, photo)
    subject = gate_subject(analysis, vehicle_class, None)
    vehicle = None if subject.vehicle is None else analysis.vehicles[subject.vehicle]
    vector = None
    if vehicle is not None and vehicle.embedding_b64:
        vector = np.frombuffer(base64.b64decode(vehicle.embedding_b64), "<f4").tolist()
    plate = None if subject.plate is None else all_plates(analysis)[subject.plate]
    read = plate is not None and plate_readable(plate, check_plate(plate, s), s)
    return Look(vehicle, vector, read, read and PlateIssue.PLATE_NOT_ON_VEHICLE in subject.issues)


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

    halves = [
        [p for p in pairs if half(p.vehicle_a) == half(p.vehicle_b) == side] for side in (0, 1)
    ]
    rows = [_at(low, halves[0], looks, as_held) for low in LOWS]
    chosen = choose(rows) if gate_set else None
    checked = None if chosen is None else _at(chosen, halves[1], looks, as_held)
    result["appearance_low"] = {"rows": rows, "chosen": chosen, "checked": checked}

    false_holds = _held(judged["same"])
    lines = {
        "look": may_hold(
            false_holds["k"], false_holds["n"], gate_set, "compared pairs of the same vehicle"
        ),
        "plate": may_hold(off, len(read), gate_set, "photos with a readable plate"),
    }
    result["may_hold"] = {check: {"may": may, "why": why} for check, (may, why) in lines.items()}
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
    lines = [
        "Each pair is an entry photo and an exit photo. It is judged as if the plate had been read"
        " on both and matched, so only the look of the vehicles decides. **Held**: the barrier"
        " stays closed until a guard answers. **Warned**: it opens and the guard is told."
        " **Passed**: it opens. **Not compared**: no vehicle was chosen in one of the photos."
        " This check then lets the vehicle out, but the plate check usually holds it: a gate does"
        " not accept a plate that is on no vehicle.",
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
    lines = [
        "A gate does not accept a readable plate when no vehicle of its class is found around it."
        " When the vehicle is there and the detector missed it, an honest driver is held.",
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


def _chosen(low: dict) -> str:
    if low["chosen"] is None:
        if not low["rows"][0]["false_holds"]["n"]:
            return f"Nothing is chosen: {_FEW} of the same vehicle."
        return f"Nothing is chosen: every value holds more than {_LIMIT} of them wrongly."
    held, caught = low["checked"]["false_holds"], low["checked"]["catches"]
    return (
        f"Chosen: {low['chosen']:.2f}, the highest value that wrongly holds at most {_LIMIT} in"
        " this half. On the other half of the vehicles it gives:"
        f"\n\n- false holds, of {held['n']} pairs: {_cell(held, held['n'])}"
        f"\n- catches, of {caught['n']} pairs: {_cell(caught, caught['n'])}"
    )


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
            lines += ["", _chosen(low)]
    lines.append("")
    if about["gate_set"]:
        lines.append("This tool changes nothing: an admin sets the value in Settings.")
    else:
        lines.append(
            "The false holds are of the same pairs as in the tables above, so the warning there"
            " holds here too: do not read them as a rate of false holds."
        )
    return "\n".join(lines)


def _may_hold(classes: dict[VehicleClass, dict], about: dict) -> str:
    if not about["gate_set"]:
        [why] = {line["why"] for result in classes.values() for line in result["may_hold"].values()}
        return f"{why} The settings stay as they are."
    lines = [
        f"The design's line: at least {ENOUGH} cases, and a 95 % interval of false holds that ends"
        f" at or below {_LIMIT}. Until motorbikes reach it, the check only warns about them; an"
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


def _limits(about: dict, not_opened: int, pairs_left_out: int) -> str:
    limits = [
        "Pairs of different vehicles share their photos, so they are not independent, and their"
        " intervals are narrower than they should be.",
    ]
    if not_opened:
        photos = "1 photo" if not_opened == 1 else f"{not_opened} photos"
        limits.append(f"{photos} could not be opened; {pairs_left_out} pairs are left out.")
    else:
        limits.append("Every photo could be opened.")
    if VTID2.title in about["source"]:
        limits += [
            "The body-type model was trained on part of these photos, so its body types are better"
            " here than at a gate.",
            f"{len(SAME_CAR) // 2} cars were left out because the list already had them. They were"
            " found by eye, among the pairs that the check's own image comparison ranked as most"
            " alike. So a few different cars that look alike may have gone with them, which makes"
            " the check look better, and a few cars may still be in the list twice, which makes it"
            " look worse.",
            "The plates are blurred, so these photos say nothing about reading plates.",
        ]
    return "\n".join(f"- {limit}" for limit in limits)


# --- the command -----------------------------------------------------------------------------


def read_list(path: Path) -> tuple[list[Pair], dict]:
    """The pairs of <path>.csv, and what the .json beside it says the list is."""
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not set(COLUMNS) <= set(reader.fieldnames or ()):
            raise ValueError(f"{path}: the first line must be {','.join(COLUMNS)} (with commas)")
        pairs = [
            Pair(
                VehicleClass(row["vehicle_class"]),
                row["photo_a"],
                row["photo_b"],
                row["vehicle_a"],
                row["vehicle_b"],
                row["same_model"] == "1",
            )
            for row in reader
        ]
    if not pairs:
        raise ValueError(f"{path}: no pairs in it")
    beside = path.with_suffix(".json")
    try:
        about = json.loads(beside.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{beside}: {error}") from error
    if missing := [key for key in _ABOUT if key not in about]:
        raise ValueError(f"{beside}: does not say {', '.join(missing)}")
    # Only a plain true makes the figures count for a gate.
    return pairs, {key: about[key] for key in _ABOUT} | {"gate_set": about["gate_set"] is True}


def _look_at_all(
    photos: Sequence[tuple[VehicleClass, str]], data: Path, models: Models, s: RecognitionSettings
) -> Looks:
    looks: Looks = {}
    for i, (vehicle_class, photo) in enumerate(photos, start=1):
        try:
            looks[vehicle_class, photo] = look(
                models, (data / photo).read_bytes(), vehicle_class, s
            )
        except ImageError as error:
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
        "photos_not_opened": not_opened,
        "pairs_left_out": left_out,
        "classes": {c.value: result for c, result in classes.items()},
    }
    sections = [
        ("Read this first", _read_first(classes, about)),
        ("What the barrier would do", _barrier(classes, about, s)),
        ("A plate without a vehicle", _plates(classes, s)),
        ("Other values of `appearance_low`", _other_values(classes, about, s)),
        ("May the check hold?", _may_hold(classes, about)),
        ("Limits", _limits(about, not_opened, left_out)),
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
