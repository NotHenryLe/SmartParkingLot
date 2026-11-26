import json
import random
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from spl_ml.datasets.body_type import (
    CLASSES,
    dedupe_near_duplicates,
    map_label,
    near_duplicate_of,
    split_stratified,
    vtid2_label,
)
from spl_ml.paths import DATA
from spl_ml.train.body_type import (
    BODY_PROMPTS,
    ENCODER,
    ENCODER_REVISION,
    TEXT_LENGTH,
    VIEW_PROMPTS,
    build_report,
    cached_features,
    fit_head,
    head_changes,
    notable_predictions,
    other_threshold,
    save_head,
    tokenize_prompts,
)
from spl_recognizer.heads import head_probabilities


def make_image(path: Path, seed: int, jpeg_quality: int = 95) -> None:
    """A 256x256 JPEG of random coloured blocks: a coarse pattern, so its perceptual hash
    survives recompression, and two seeds give two unrelated pictures."""
    rng = np.random.default_rng(seed)
    blocks = rng.integers(0, 256, size=(8, 8, 3), dtype=np.uint8)
    Image.fromarray(blocks).resize((256, 256), Image.NEAREST).save(path, quality=jpeg_quality)


@pytest.mark.parametrize(
    "src, label",
    [
        ("Chevrolet Tahoe Hybrid SUV 2012", "suv_crossover"),
        ("Ford E-Series Wagon Van 2012", "van_minibus"),
        ("Dodge Caravan Minivan 1997", "van_minibus"),
        ("Dodge Ram Pickup 3500 Crew Cab 2010", "pickup"),
        ("BMW M3 Coupe 2012", "sedan"),
        ("Audi RS 4 Convertible 2008", "sedan"),
        ("Audi S4 Sedan 2012", "sedan"),
        ("Dodge Magnum Wagon 2008", "hatchback"),
        ("hatchback", "hatchback"),
        ("pick-up", "pickup"),
        ("other", None),
        ("Bugatti Veyron 16.4", None),
    ],
)
def test_map_label(src, label):
    assert map_label(src) == label


@pytest.mark.parametrize(
    "src, label",
    [
        ("Ford Ranger SuperCab 2011", "pickup"),
        ("Honda Odyssey Minivan 2012", "van_minibus"),
        ("Nissan Juke Hatchback 2012", "hatchback"),
        ("SUV", "suv_crossover"),
        ("crossover", "suv_crossover"),
        ("Pick Up", "pickup"),
        ("VAN", "van_minibus"),
        # a keyword inside a longer word is not the keyword
        ("Dodge Caravan 1997", None),
        ("Vanden Plas 1990", None),
        ("Cabrio Sport", None),
    ],
)
def test_map_label_matches_whole_words_only(src, label):
    assert map_label(src) == label


def test_classes_are_the_five_trained_body_types():
    assert CLASSES == ("sedan", "suv_crossover", "hatchback", "pickup", "van_minibus")


def test_vtid2_folders_map_to_classes_and_negatives():
    # VTID2 spells its sedan folder "Seden"; "Other" holds the negatives.
    assert [vtid2_label(f) for f in ("Hatchback", "Pickup", "Seden", "SUV")] == [
        "hatchback",
        "pickup",
        "sedan",
        "suv_crossover",
    ]
    assert vtid2_label("Other") == "other"


def test_near_duplicates_across_sources_are_removed(tmp_path):
    a = tmp_path / "kaggle.jpg"
    b = tmp_path / "stanford.jpg"
    c = tmp_path / "other.jpg"
    make_image(a, seed=0)
    make_image(b, seed=0, jpeg_quality=70)
    make_image(c, seed=5)
    kept = dedupe_near_duplicates([(a, "sedan"), (b, "sedan"), (c, "pickup")])
    assert [p.name for p, _ in kept] == ["kaggle.jpg", "other.jpg"]


def test_near_duplicate_of_agrees_with_brute_force():
    rng = random.Random(0)
    hashes = [rng.getrandbits(64) for _ in range(300)]
    # plant near-duplicates: flip up to 6 bits of earlier hashes
    for _ in range(300):
        flips = rng.sample(range(64), rng.randint(0, 6))
        hashes.append(hashes[rng.randrange(len(hashes))] ^ sum(1 << f for f in flips))
    rng.shuffle(hashes)

    def brute(max_distance: int) -> list[int | None]:
        kept: list[int] = []
        out: list[int | None] = []
        for i, h in enumerate(hashes):
            match = next((j for j in kept if (h ^ hashes[j]).bit_count() <= max_distance), None)
            out.append(match)
            if match is None:
                kept.append(i)
        return out

    for max_distance in (0, 2, 4, 7):
        assert near_duplicate_of(hashes, max_distance) == brute(max_distance)


def test_split_is_stratified_disjoint_and_order_free():
    rows = [
        {"name": f"{label}_{source}_{i}", "label": label, "source": source}
        for label, n in (("sedan", 200), ("pickup", 40), ("van_minibus", 20))
        for source in ("a", "b")
        for i in range(n)
    ]
    splits = split_stratified(rows, seed=0)
    shuffled = rows[:]
    random.Random(1).shuffle(shuffled)
    again = split_stratified(shuffled, seed=0)
    assert {s: sorted(r["name"] for r in rs) for s, rs in splits.items()} == {
        s: sorted(r["name"] for r in rs) for s, rs in again.items()
    }
    names = [r["name"] for rs in splits.values() for r in rs]
    assert len(names) == len(set(names)) == len(rows)
    for label, n in (("sedan", 200), ("pickup", 40), ("van_minibus", 20)):
        for source in ("a", "b"):
            counts = [
                sum(1 for r in splits[s] if (r["label"], r["source"]) == (label, source))
                for s in ("train", "val", "test")
            ]
            assert counts == [round(0.7 * n), round(0.15 * n), n - round(0.7 * n) - round(0.15 * n)]
    other_seed = split_stratified(rows, seed=1)
    assert {r["name"] for r in other_seed["test"]} != {r["name"] for r in splits["test"]}


def test_other_threshold_is_the_5th_percentile_over_correct_validation_images():
    probs = np.array([[0.9, 0.1], [0.6, 0.4], [0.3, 0.7], [0.45, 0.55], [0.8, 0.2]])
    truth = np.array([0, 0, 1, 0, 1])  # rows 3 and 4 are wrong
    top_correct = np.array([0.9, 0.6, 0.7])
    assert other_threshold(probs, truth) == pytest.approx(np.percentile(top_correct, 5))


def _blobs(n: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    centres = rng.normal(size=(5, 16))
    y = rng.integers(0, 5, size=n)
    x = centres[y] + 0.8 * rng.normal(size=(n, 16))
    return x / np.linalg.norm(x, axis=1, keepdims=True), y


def test_fit_head_picks_c_by_validation_macro_f1():
    x_train, y_train = _blobs(400, 0)
    x_val, y_val = _blobs(150, 1)
    clf, chosen, grid = fit_head(x_train, y_train, x_val, y_val)
    assert [c for c, _ in grid] == [0.1, 0.3, 1, 3, 10]
    best = max(score for _, score in grid)
    assert chosen == next(c for c, score in grid if score == best)
    assert clf.C == chosen
    assert list(clf.classes_) == [0, 1, 2, 3, 4]


def test_saved_head_reproduces_the_classifier(tmp_path):
    x_train, y_train = _blobs(400, 0)
    x_test, _ = _blobs(100, 2)
    clf, _, _ = fit_head(x_train, y_train, x_train, y_train)
    path = tmp_path / "body_type_head.npz"
    save_head(path, clf, threshold=0.42, encoder="google/siglip2-base-patch16-224", revision="r")
    head = dict(np.load(path, allow_pickle=False))
    assert head["coef"].shape == (5, 16) and head["intercept"].shape == (5,)
    assert list(head["classes"]) == list(CLASSES)
    assert float(head["other_threshold"]) == pytest.approx(0.42)
    assert str(head["encoder"]) == "google/siglip2-base-patch16-224"
    np.testing.assert_allclose(
        head_probabilities(head, x_test), clf.predict_proba(x_test), atol=1e-5
    )


def test_prompts_are_lowercased_and_padded_before_tokenising():
    # SigLIP 2 reads lowercased text padded to 64 tokens; "SUV" as written is another token.
    calls = []

    def tokenizer(text, **options):
        calls.append((text, options))
        return "tokens"

    assert tokenize_prompts(tokenizer, ["a photo of an SUV", "a photo of a van"]) == "tokens"
    assert calls == [
        (
            ["a photo of an suv", "a photo of a van"],
            {"padding": "max_length", "max_length": TEXT_LENGTH, "return_tensors": "pt"},
        )
    ]
    assert TEXT_LENGTH == 64


@pytest.mark.models
def test_prompt_tokens_match_transformers_siglip2_tokenizer():
    """Our tokens (the checkpoint's GemmaTokenizer after tokenize_prompts) are the ones
    transformers' own Siglip2Tokenizer, Gemma plus a Lowercase normaliser, gives."""
    from transformers import AutoTokenizer
    from transformers.models.siglip2.tokenization_siglip2 import Siglip2Tokenizer

    options = {
        "revision": ENCODER_REVISION,
        "cache_dir": DATA / "cache" / "hf" / "hub",
        "local_files_only": True,
    }
    try:
        ours = AutoTokenizer.from_pretrained(ENCODER, **options)
        reference = Siglip2Tokenizer.from_pretrained(ENCODER, **options)
    except OSError:
        pytest.skip(f"{ENCODER} is not in the local cache")
    prompts = [*BODY_PROMPTS.values(), *VIEW_PROMPTS.values()]
    padded = tokenize_prompts(ours, prompts)["input_ids"].tolist()
    assert all(len(ids) == TEXT_LENGTH for ids in padded)
    for prompt, ids in zip(prompts, padded, strict=True):
        expected = reference(prompt)["input_ids"]
        assert ids[: len(expected)] == expected, prompt
        assert set(ids[len(expected) :]) <= {ours.pad_token_id}, prompt  # padded on the right


def test_feature_cache_is_keyed_by_file_content(tmp_path):
    images = [tmp_path / f"{i}.jpg" for i in range(3)]
    for i, path in enumerate(images):
        make_image(path, seed=i)
    calls: list[list[str]] = []

    def encode(paths: list[Path]) -> np.ndarray:
        calls.append([p.name for p in paths])
        return np.array([[float(p.read_bytes()[-3]), 1.0] for p in paths], dtype=np.float32)

    cache = tmp_path / "features.npz"
    first = cached_features(images, encode, cache)
    assert calls == [["0.jpg", "1.jpg", "2.jpg"]]
    assert np.array_equal(cached_features(images, encode, cache), first)
    assert len(calls) == 1  # nothing re-embedded
    make_image(images[1], seed=9)  # same name, new picture
    again = cached_features(images, encode, cache)
    assert calls[1] == ["1.jpg"]
    assert np.array_equal(again[[0, 2]], first[[0, 2]])
    assert np.array_equal(again[1], encode([images[1]])[0])


def _fake_score(n: int, correct: int) -> dict:
    confusion = [[0] * 5 for _ in range(5)]
    for i in range(5):
        confusion[i][i] = correct // 5
    confusion[0][1] += n - 5 * (correct // 5)
    return {
        "n": n,
        "correct": correct,
        "top1": correct / n,
        "top1_ci": [0.8, 0.9],
        "macro_f1": 0.85,
        "per_class_f1": dict.fromkeys(CLASSES, 0.85),
        "confusion": confusion,
    }


def test_report_renders_every_section_with_repo_relative_paths():
    per_label = dict.fromkeys(CLASSES, 20)
    build = {
        "splits_rule": "70/15/15",
        "sources": [
            {"source": "kaggle", "used": False, "url": "k", "licence": "CC0"},
            {
                "source": "vtid2",
                "used": True,
                "images": 10,
                "classes": 5,
                "mapped": {"sedan": 5, "other": 5},
                "unmapped_images": 0,
                "unmapped_classes": 0,
                "url": "u",
                "licence": "CC BY 4.0",
            },
        ],
        "dedupe": {
            "method": "pHash",
            "removed": 1,
            "cross_source": 0,
            "removed_by_source": {"vtid2": 1},
            "removed_by_pair": {"vtid2 -> vtid2": 1},
            "label_disagreements": {},
            "unreadable": {},
        },
        "splits": {s: per_label for s in ("train", "val", "test")},
        "by_source": {s: {"vtid2": per_label} for s in ("train", "val", "test")},
    }
    trained, zero = _fake_score(100, 90), _fake_score(100, 70)
    ctx = {
        "build": build,
        "trained": trained,
        "zero_shot": zero,
        "other": {
            "in_class_rejected": 5,
            "in_class_share": 0.05,
            "accepted": 95,
            "accepted_correct": 88,
            "rejected_would_be_right": 2,
            "negatives_rejected": 30,
            "negatives_share": 0.6,
            "negatives_accepted_as": {"pickup": 20},
            "motorcycles": 45,
            "motorcycles_rejected": 29,
            "vans": 5,
            "vans_read_as": {"van_minibus": 4, "other": 1},
        },
        "negatives_n": 50,
        "negatives_note": "trucks",
        "C": 1,
        "grid": [(0.1, 0.8), (1, 0.9)],
        "threshold": 0.5,
        "train_n": 700,
        "val_n": 150,
        "val_correct": 130,
        "device": "cuda:0",
        "processor_class": "SiglipImageProcessorPil",
        "processor_summary": "resize",
        "processor_config": {},
        "logit_scale": 4.7,
        "logit_bias": -16.0,
        "check_n": 8,
        "check_diff": 1e-5,
        "head_path": "ml/runs/body_type/body_type_head.npz",
        "head_diff": 1e-7,
        "selection": {},
        "zero_shot_val": _fake_score(150, 130),
        "head_check": {"report_commit": "abc1234", "differs": []},
        "by_source": {"vtid2": {"trained": trained, "zero_shot": zero}},
        "outputs": {},
        "predictions": {"test": [], "negatives": []},
    }
    sections, data = build_report(ctx)
    text = "\n".join(body for _, body in sections)
    assert "Acceptance (spec section 10.2): met" in text
    assert "plan 4c" in text and "truck" in text
    assert "kaggle" in text and "skipped" in text
    assert "lowercased" in text and "74.7 %" in text  # the fix and the first run's figure
    assert "identical to the earlier report's (commit abc1234)" in text
    ctx["head_check"] = {"report_commit": "abc1234", "differs": ["trained"]}
    differs = "\n".join(body for _, body in build_report(ctx)[0])
    assert "determinism problem" in differs and "in: trained" in differs
    assert data["test_sets"] and data["acceptance"]["met"] is True
    dumped = json.dumps(data)
    absolute = re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]", dumped)
    assert not absolute, "an absolute path leaked into the report"


def test_notable_predictions_keep_errors_and_rejections_only():
    def row(path, label, trained, top, zero=""):
        return {
            "path": path,
            "label": label,
            "source": "vtid2",
            "trained": trained,
            "trained_top_probability": top,
            "zero_shot": zero,
        }

    test = [
        row("test/sedan/a.jpg", "sedan", "sedan", 0.99, "sedan"),  # right, accepted: left out
        row("test/sedan/b.jpg", "sedan", "hatchback", 0.95, "sedan"),  # head wrong
        row("test/sedan/c.jpg", "sedan", "sedan", 0.97, "pickup"),  # zero-shot wrong
        row("test/sedan/d.jpg", "sedan", "sedan", 0.50, "sedan"),  # rejected
    ]
    negatives = [
        row("negatives/vtid2_Other_PHOTO_1.jpg", "other", "pickup", 0.30),  # rejected: left out
        row("negatives/vtid2_Other_PHOTO_2.jpg", "other", "hatchback", 0.91234567),  # accepted
        row("negatives/vtid2_Other_PHOTO_146.jpg", "other", "pickup", 0.20),  # a van
    ]
    kept = notable_predictions(test, negatives, threshold=0.85)
    columns = ["path", "label", "trained", "trained_top_probability", "zero_shot"]
    assert kept["test_columns"] == columns
    assert [r[0] for r in kept["test"]] == [f"test/sedan/{n}.jpg" for n in "bcd"]
    assert kept["test_left_out"] == 1
    assert kept["negatives"] == [
        ["negatives/vtid2_Other_PHOTO_2.jpg", "hatchback", 0.9123],
        ["negatives/vtid2_Other_PHOTO_146.jpg", "pickup", 0.2],
    ]
    assert kept["negatives_left_out"] == 1
    assert kept["root"] == "ml/data/body_type"


def test_head_changes_names_every_figure_that_moved():
    trained = _fake_score(100, 90)
    previous = {
        "trained": trained,
        "other": {"in_class_rejected": 5, "threshold": 0.5},
        "selection": {"C": 10, "C_grid": [{"C": 10, "val_macro_f1": 0.9}], "other_threshold": 0.5},
        "by_source": {"vtid2": {"trained": trained, "zero_shot": _fake_score(100, 70)}},
    }
    current = json.loads(json.dumps(previous))  # a JSON round trip, as the report stores it
    current["by_source"]["vtid2"]["zero_shot"] = _fake_score(100, 80)  # not the head's
    current["selection"]["zero_shot_val_top1"] = 0.9  # a new key, not the head's
    assert head_changes(previous, current) == []
    current["trained"] = {**trained, "macro_f1": 0.851}
    current["selection"]["other_threshold"] = 0.51
    assert head_changes(previous, current) == ["trained", "selection.other_threshold"]
