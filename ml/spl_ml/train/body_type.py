"""Train the car body-type head on frozen SigLIP 2 image features; score it and the zero-shot
baseline on the test split, each once.

    python -m spl_ml.train.body_type [--device cuda:0] [--batch 64]

Every image of ml/data/body_type (built by spl_ml.datasets.body_type) is embedded with SigLIP 2
(`get_image_features`, then L2 normalisation). The embeddings are cached in
`features/<encoder>@<revision>-pil.npz` by the SHA-256 of each image file, so an image that changed
is embedded again and an unchanged one is not.

Every choice is made on the validation split: C from C_GRID by macro-F1 (the first best on a tie),
and `other_threshold`, the 5th percentile of the top probability over the correctly classified
validation images. Then each model reads the test split once: the trained head as saved (the
float32 npz plan 4c ships, `softmax(coef @ embed + intercept)`), and the zero-shot baseline, the
argmax of SigLIP's image-text logits over BODY_PROMPTS. The negatives (VTID2's Other folder) are
read by the head to measure how many the threshold rejects.

Writes `ml/runs/body_type/body_type_head.npz`, `zero_shot_text.npz` and `selection.json`, and the
report `ml/reports/<date>-body-type.{md,json}`. Acceptance (spec section 10.2): the five-class
top-1 on the test split is at least 85 %.
"""

import argparse
import csv
import json
import time
import warnings
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score

from spl_ml.datasets.body_type import CLASSES, NEGATIVE, OUT, STANFORD, VTID2
from spl_ml.datasets.body_type import SOURCES as DATA_SOURCES
from spl_ml.eval.report import write_report
from spl_ml.metrics import wilson_interval
from spl_ml.paths import REPO, RUNS, use_d_drive_caches
from spl_recognizer.manifest import sha256_file

ENCODER = "google/siglip2-base-patch16-224"
ENCODER_REVISION = "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2"
ENCODER_URL = f"https://huggingface.co/{ENCODER}"
ENCODER_LICENCE = "Apache-2.0"
#: The image processor's backend: PIL, the recipe plan 4c can repeat outside transformers.
PROCESSOR_BACKEND = "pil"
#: SigLIP's text tower was trained on text padded to 64 tokens.
TEXT_LENGTH = 64
C_GRID = (0.1, 0.3, 1, 3, 10)
OTHER_PERCENTILE = 5
ACCEPTANCE = 0.85
BODY_PROMPTS = {
    "sedan": "a photo of a sedan car",
    "suv_crossover": "a photo of an SUV",
    "hatchback": "a photo of a hatchback car",
    "pickup": "a photo of a pickup truck",
    "van_minibus": "a photo of a van",
}
VIEW_PROMPTS = {
    "front": "a photo of the front of a vehicle",
    "rear": "a photo of the rear of a vehicle",
    "side": "a photo of the side of a vehicle",
}
#: What VTID2's Other folder holds, from contact sheets of it (the dataset says only "other
#: vehicle images").
NEGATIVES_NOTE = (
    "looked at one by one (2026-11-24): motorcycles with their riders, nearly all seen from"
    " behind by VTID2's roadside cameras, and 18 frames of a few vans and minivans (Toyota Hiace"
    " and Alphard, Hyundai H-1, a small canopied delivery truck), listed in NEGATIVE_VANS. A van"
    " read as van_minibus is right, not a failed rejection; and a motorbike never reaches the"
    " body-type head in the service. So the motorcycles' rejection share shows only how the"
    " threshold treats a picture that is not a car, not how it treats an unusual car."
)
#: The negatives (dataset file stems) that are vans or minivans, found by eye.
NEGATIVE_VANS = frozenset(
    f"vtid2_Other_PHOTO_{n}"
    for n in (
        146, 149, 157, 174, 202, 213, 259, 291, 319,
        366, 382, 431, 443, 449, 538, 549, 550, 574,
    )
)  # fmt: skip
RUN = RUNS / "body_type"
FEATURES = OUT / "features"
SPLITS = ("train", "val", "test", "negatives")


# --- the head --------------------------------------------------------------------------------


def fit_head(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_val: np.ndarray,
    y_val: np.ndarray,
    grid: Sequence[float] = C_GRID,
) -> tuple[LogisticRegression, float, list[tuple[float, float]]]:
    """A balanced logistic regression per C of the grid, fitted on train; the one with the best
    validation macro-F1 (the first on a tie), its C, and every (C, macro-F1)."""
    labels = list(range(len(CLASSES)))
    fitted: list[tuple[float, float, LogisticRegression]] = []
    for c in grid:
        clf = LogisticRegression(C=c, class_weight="balanced", max_iter=2000)
        clf.fit(x_train, y_train)
        score = f1_score(y_val, clf.predict(x_val), labels=labels, average="macro")
        fitted.append((c, float(score), clf))
    best = max(score for _, score, _ in fitted)
    chosen, _, clf = next(entry for entry in fitted if entry[1] == best)
    return clf, chosen, [(c, score) for c, score, _ in fitted]


def other_threshold(probs: np.ndarray, truth: np.ndarray, percentile: float = OTHER_PERCENTILE):
    """The `percentile`-th percentile (NumPy's linear interpolation) of the top probability over
    the rows the argmax classifies correctly."""
    correct = probs.argmax(axis=1) == truth
    if not correct.any():
        raise ValueError("no correctly classified image to calibrate the threshold on")
    return float(np.percentile(probs.max(axis=1)[correct], percentile))


def save_head(
    path: Path, clf: LogisticRegression, threshold: float, encoder: str, revision: str
) -> None:
    """The head as plan 4c reads it: `coef` [5, D] and `intercept` [5] (float32), `classes`,
    `other_threshold`, `encoder` and `encoder_revision`."""
    if list(clf.classes_) != list(range(len(CLASSES))) or clf.coef_.shape[0] != len(CLASSES):
        raise ValueError(f"the classifier's classes are {clf.classes_}, not the five body types")
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(
        path,
        coef=clf.coef_.astype(np.float32),
        intercept=clf.intercept_.astype(np.float32),
        classes=np.array(CLASSES),
        other_threshold=np.float32(threshold),
        encoder=np.array(encoder),
        encoder_revision=np.array(revision),
    )


def head_probabilities(head: dict, x: np.ndarray) -> np.ndarray:
    """softmax(coef @ x + intercept) for each row of x (L2-normalised embeddings)."""
    z = x @ head["coef"].T + head["intercept"]
    z = np.exp(z - z.max(axis=1, keepdims=True))
    return z / z.sum(axis=1, keepdims=True)


def zero_shot_logits(text: dict, x: np.ndarray) -> np.ndarray:
    """SigLIP's image-text logits for each row of x against the body-type prompts."""
    return np.exp(text["logit_scale"]) * x @ text["body_embeds"].T + text["logit_bias"]


# --- embeddings ------------------------------------------------------------------------------


def load_encoder(device: str):
    import torch
    from transformers import AutoImageProcessor, AutoModel, AutoTokenizer

    model = AutoModel.from_pretrained(
        ENCODER, revision=ENCODER_REVISION, dtype=torch.float32, use_safetensors=True
    )
    image_processor = AutoImageProcessor.from_pretrained(
        ENCODER, revision=ENCODER_REVISION, backend=PROCESSOR_BACKEND
    )
    tokenizer = AutoTokenizer.from_pretrained(ENCODER, revision=ENCODER_REVISION)
    return model.to(device).eval(), image_processor, tokenizer


def load_rgb(path: Path) -> Image.Image:
    """The image upright (EXIF orientation applied) in RGB."""
    with Image.open(path) as image:
        return ImageOps.exif_transpose(image).convert("RGB")


def _pooled(output):
    return getattr(output, "pooler_output", output)


def embed_images(paths: Sequence[Path], model, image_processor, device: str, batch: int):
    """L2-normalised `get_image_features` of each image, [N, D] float32, in batches; threads
    decode and preprocess the next batch while the GPU works on this one."""
    import torch

    def prepare(path: Path) -> np.ndarray:
        return image_processor(images=load_rgb(path), return_tensors="np")["pixel_values"][0]

    chunks = [paths[i : i + batch] for i in range(0, len(paths), batch)]
    out = []
    clock = time.perf_counter()
    with ThreadPoolExecutor(8) as pool, torch.inference_mode():
        pending = [pool.submit(prepare, p) for p in chunks[0]] if chunks else []
        for i in range(len(chunks)):
            arrays = [future.result() for future in pending]
            if i + 1 < len(chunks):
                pending = [pool.submit(prepare, p) for p in chunks[i + 1]]
            pixels = torch.from_numpy(np.stack(arrays)).to(device)
            features = _pooled(model.get_image_features(pixel_values=pixels)).float()
            out.append(torch.nn.functional.normalize(features, dim=-1).cpu().numpy())
            if (i + 1) % 20 == 0 or i + 1 == len(chunks):
                done = min((i + 1) * batch, len(paths))
                rate = done / (time.perf_counter() - clock)
                print(f"embedded {done}/{len(paths)} ({rate:.0f} images/s)", flush=True)
    return np.concatenate(out) if out else np.zeros((0, 0), np.float32)


def cached_features(
    paths: Sequence[Path], encode: Callable[[list[Path]], np.ndarray], cache: Path
) -> np.ndarray:
    """Each image's embedding, from `cache` (an npz of `sha256` and `embeds`) when the file's
    SHA-256 is in it, else from `encode`, whose results are added to the cache."""
    digests = [sha256_file(p) for p in paths]
    known: dict[str, np.ndarray] = {}
    if cache.is_file():
        with np.load(cache, allow_pickle=False) as z:
            known = dict(zip(z["sha256"].tolist(), z["embeds"], strict=True))
    todo: dict[str, Path] = {}
    for path, digest in zip(paths, digests, strict=True):
        if digest not in known:
            todo.setdefault(digest, path)
    cached = sum(1 for digest in digests if digest in known)
    print(
        f"features: {cached} of {len(paths)} images cached, {len(todo)} distinct files to embed",
        flush=True,
    )
    if todo:
        known.update(zip(todo, encode(list(todo.values())), strict=True))
        cache.parent.mkdir(parents=True, exist_ok=True)
        partial = cache.with_name(cache.stem + ".partial.npz")
        np.savez(partial, sha256=np.array(list(known)), embeds=np.stack(list(known.values())))
        partial.replace(cache)
    return np.stack([known[d] for d in digests]).astype(np.float32)


def text_embeddings(prompts: Sequence[str], model, tokenizer, device: str) -> np.ndarray:
    """L2-normalised `get_text_features` of each prompt, padded to TEXT_LENGTH as SigLIP was."""
    import torch

    tokens = tokenizer(
        list(prompts), padding="max_length", max_length=TEXT_LENGTH, return_tensors="pt"
    ).to(device)
    with torch.inference_mode():
        features = _pooled(model.get_text_features(**tokens)).float()
    return torch.nn.functional.normalize(features, dim=-1).cpu().numpy()


def save_text(path: Path, model, tokenizer, device: str) -> dict:
    """zero_shot_text.npz: the body-type and view prompts, their labels and their L2-normalised
    embeddings, with SigLIP's logit scale and bias, so that
    `logits = exp(logit_scale) * image_embed @ embeds.T + logit_bias` is the model's own."""
    text = {
        "body_labels": np.array(list(BODY_PROMPTS)),
        "body_prompts": np.array(list(BODY_PROMPTS.values())),
        "body_embeds": text_embeddings(list(BODY_PROMPTS.values()), model, tokenizer, device),
        "view_labels": np.array(list(VIEW_PROMPTS)),
        "view_prompts": np.array(list(VIEW_PROMPTS.values())),
        "view_embeds": text_embeddings(list(VIEW_PROMPTS.values()), model, tokenizer, device),
        "logit_scale": np.float32(model.logit_scale.item()),
        "logit_bias": np.float32(model.logit_bias.item()),
        "logits": np.array("exp(logit_scale) * image_embed @ embeds.T + logit_bias"),
        "encoder": np.array(ENCODER),
        "encoder_revision": np.array(ENCODER_REVISION),
        "text_padding": np.array(f"max_length {TEXT_LENGTH}"),
    }
    if list(text["body_labels"]) != list(CLASSES):
        raise ValueError("the body-type prompts are not in the head's class order")
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, **text)
    return text


def check_logits(paths, text: dict, model, image_processor, tokenizer, device: str) -> float:
    """The largest difference between SigLIP's own logits_per_image and zero_shot_logits from
    the stored embeddings, scale and bias, on a few validation images; raises above 1e-3."""
    import torch

    images = [load_rgb(p) for p in paths]
    pixels = image_processor(images=images, return_tensors="pt")["pixel_values"].to(device)
    prompts = list(text["body_prompts"])
    tokens = tokenizer(prompts, padding="max_length", max_length=TEXT_LENGTH, return_tensors="pt")
    tokens = tokens.to(device)
    with torch.inference_mode():
        theirs = model(pixel_values=pixels, **tokens).logits_per_image.float().cpu().numpy()
    ours = zero_shot_logits(text, embed_images(paths, model, image_processor, device, len(paths)))
    diff = float(np.abs(theirs - ours).max())
    if diff > 1e-3:
        raise ValueError(f"the stored zero-shot recipe is off SigLIP's own logits by {diff}")
    return diff


# --- scoring ---------------------------------------------------------------------------------


def score(truth: np.ndarray, pred: np.ndarray) -> dict:
    """Top-1 with its Wilson interval, macro-F1, per-class F1 and the confusion matrix (rows:
    truth, columns: prediction, both in CLASSES order)."""
    labels = list(range(len(CLASSES)))
    n, k = len(truth), int((truth == pred).sum())
    per_class = f1_score(truth, pred, labels=labels, average=None, zero_division=0)
    return {
        "n": n,
        "correct": k,
        "top1": k / n if n else None,
        "top1_ci": list(wilson_interval(k, n)),
        "macro_f1": float(f1_score(truth, pred, labels=labels, average="macro", zero_division=0)),
        "per_class_f1": dict(zip(CLASSES, per_class.tolist(), strict=True)),
        "confusion": confusion_matrix(truth, pred, labels=labels).tolist(),
    }


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f} %"


def _ci(ci: Sequence[float]) -> str:
    return f"{100 * ci[0]:.1f}-{100 * ci[1]:.1f} %"


def _relative(path: Path) -> str:
    return path.resolve().relative_to(REPO).as_posix()


def confusion_table(confusion: list[list[int]]) -> str:
    lines = [
        "| Truth \\ predicted | " + " | ".join(CLASSES) + " | n | Recall |",
        "|---|" + "---:|" * (len(CLASSES) + 2),
    ]
    for label, row in zip(CLASSES, confusion, strict=True):
        n = sum(row)
        recall = row[CLASSES.index(label)] / n if n else None
        cells = " | ".join(str(v) for v in row)
        lines.append(f"| **{label}** | {cells} | {n} | {_pct(recall)} |")
    return "\n".join(lines)


# --- the report ------------------------------------------------------------------------------


def build_report(ctx: dict) -> tuple[list[tuple[str, str]], dict]:
    build, trained, zero, rejection = ctx["build"], ctx["trained"], ctx["zero_shot"], ctx["other"]
    test_by_source = build["by_source"]["test"]
    test_n = trained["n"]
    met = trained["top1"] >= ACCEPTANCE
    licences = {source.name: source.licence for source, _, _ in DATA_SOURCES}
    titles = {source.name: source.title for source, _, _ in DATA_SOURCES}
    urls = {source.name: source.url for source, _, _ in DATA_SOURCES}
    used = [s["source"] for s in build["sources"] if s["used"]]

    source_parts = "; ".join(
        f"{name} {sum(test_by_source[name].values())} ({urls[name]}; licence: {licences[name]})"
        for name in used
    )
    test_sets = [
        f"Body-type test split, public data, 15 % of each (label, source) stratum (seed 0):"
        f" {test_n} real images - {source_parts}",
        f"Negatives: VTID2's `Other` folder, {ctx['negatives_n']} real images ({VTID2.url};"
        f" licence: {VTID2.licence}), used for no training or choice",
    ]

    verdict = (
        f"**Acceptance (spec section 10.2): {'met' if met else 'NOT met'}.** The trained head's"
        f" five-class top-1 on the public test split is {_pct(trained['top1'])}"
        f" ({trained['correct']}/{test_n}; 95 % Wilson CI {_ci(trained['top1_ci'])}), against the"
        f" 85 % required; the zero-shot baseline's is {_pct(zero['top1'])}"
        f" ({zero['correct']}/{test_n}; {_ci(zero['top1_ci'])})."
    )
    headline = "\n".join(
        [
            "| Model | Test n | Top-1 | 95 % Wilson CI | Macro-F1 |",
            "|---|---:|---:|---|---:|",
            *(
                f"| {name} | {s['n']} | {s['correct']} ({_pct(s['top1'])}) | {_ci(s['top1_ci'])}"
                f" | {s['macro_f1']:.3f} |"
                for name, s in (("trained head (SigLIP 2 + LR)", trained), ("zero-shot", zero))
            ),
        ]
    )
    per_class_n = {label: build["splits"]["test"][label] for label in CLASSES}
    per_class = "\n".join(
        [
            "| Class | Test n | Trained F1 | Zero-shot F1 |",
            "|---|---:|---:|---:|",
            *(
                f"| {label} | {per_class_n[label]} | {trained['per_class_f1'][label]:.3f} |"
                f" {zero['per_class_f1'][label]:.3f} |"
                for label in CLASSES
            ),
        ]
    )
    summary_body = "\n".join(
        [
            verdict,
            "",
            "Figures on a public test split (Stanford Cars and VTID2 photos), not on gate images.",
            "Each model read the test split once, after every choice was made on validation.",
            "",
            headline,
            "",
            per_class,
        ]
    )

    sources_rows = []
    for s in build["sources"]:
        if not s["used"]:
            sources_rows.append(
                f"| {s['source']} | skipped (no ~/.kaggle/kaggle.json) | - | - | - | - |"
            )
            continue
        mapped = ", ".join(f"{label} {n}" for label, n in s["mapped"].items())
        removed = build["dedupe"]["removed_by_source"].get(s["source"], 0)
        sources_rows.append(
            f"| {s['source']} | {s['images']} in {s['classes']} classes | {mapped} |"
            f" {s['unmapped_images']} ({s['unmapped_classes']} classes) | {removed} |"
            f" {s['licence']} |"
        )
    split_rows = []
    for split in ("train", "val", "test"):
        for source in used:
            per_label = build["by_source"][split][source]
            split_rows.append(
                f"| {split} | {source} | "
                + " | ".join(str(per_label[c]) for c in CLASSES)
                + f" | {sum(per_label.values())} |"
            )
        per_label = build["splits"][split]
        split_rows.append(
            f"| **{split}** | all | "
            + " | ".join(str(per_label[c]) for c in CLASSES)
            + f" | {sum(per_label.values())} |"
        )
    dedupe = build["dedupe"]
    pairs = ", ".join(f"{pair}: {n}" for pair, n in dedupe["removed_by_pair"].items()) or "none"
    disagreements = (
        ", ".join(f"{k}: {n}" for k, n in dedupe["label_disagreements"].items()) or "none"
    )
    data_body = "\n".join(
        [
            "Each source's class names are mapped to the five body types by keyword"
            " (`spl_ml.datasets.body_type.map_label`: SUV/crossover -> suv_crossover; van/minivan"
            " -> van_minibus; cab/pickup -> pickup; coupe/convertible -> sedan; wagon ->"
            " hatchback; anything else dropped). VTID2's `Other` folder is kept apart as the"
            " negatives.",
            "",
            "| Source | Images | Kept, by body type | Dropped (unmapped) | Near-duplicates"
            " removed | Licence |",
            "|---|---|---|---|---:|---|",
            *sources_rows,
            "",
            f"Near-duplicates: {dedupe['method']}. Removed {dedupe['removed']}, of which"
            f" {dedupe['cross_source']} across sources (dropped -> kept: {pairs}); kept image"
            f" with another label: {disagreements}. Unreadable images:"
            f" {dedupe['unreadable'] or 'none'}.",
            "",
            "VTID2 is cut from roadside video, so most of its near-duplicates are consecutive"
            " frames of one vehicle: of 16 removed pairs at the 4-bit limit looked at by eye"
            " (2026-11-24), 15 were one vehicle and one was two different cars. Frames of one"
            " vehicle more than 4 bits apart stay and can land in different splits, so VTID2's"
            " own test figures (below, by source) may be optimistic.",
            "",
            f"Split after deduplication: {build['splits_rule']}.",
            "",
            "| Split | Source | " + " | ".join(CLASSES) + " | All |",
            "|---|---|" + "---:|" * (len(CLASSES) + 1),
            *split_rows,
            "",
            f"Negatives (VTID2 `Other`, after deduplication): {ctx['negatives_n']}.",
        ]
    )

    grid = "\n".join(
        [
            "| C | Validation macro-F1 |",
            "|---:|---:|",
            *(
                f"| {c} | {f1:.4f}{' (chosen)' if c == ctx['C'] else ''} |"
                for c, f1 in ctx["grid"]
            ),
        ]
    )
    method_body = "\n".join(
        [
            f"- Encoder: SigLIP 2 `{ENCODER}` at revision `{ENCODER_REVISION}` ({ENCODER_LICENCE}),"
            " frozen, fp32 on"
            f" `{ctx['device']}`. Each image is decoded upright (EXIF orientation) in RGB, through"
            f" `{ctx['processor_class']}` ({ctx['processor_summary']}), `get_image_features`"
            " (the pooled output), then L2-normalised.",
            f"- Head: `LogisticRegression(class_weight=\"balanced\", max_iter=2000)` (lbfgs,"
            f" multinomial), fitted on the {ctx['train_n']} training images; C chosen from"
            f" {list(C_GRID)} by macro-F1 on the {ctx['val_n']} validation images:",
            "",
            grid,
            "",
            f"- `other_threshold` = {ctx['threshold']:.4f}: the {OTHER_PERCENTILE}th percentile of"
            f" the top probability over the {ctx['val_correct']} correctly classified validation"
            " images (NumPy's linear interpolation). Below it the service answers `other`.",
            f"- Zero-shot baseline: argmax over the five prompts of SigLIP's image-text logits,"
            f" `exp(logit_scale) * image_embed @ text_embeds.T + logit_bias` (logit_scale"
            f" {ctx['logit_scale']:.4f}, logit_bias {ctx['logit_bias']:.4f}), text padded to"
            f" {TEXT_LENGTH} tokens. Prompts: "
            + "; ".join(f"{label}: \"{p}\"" for label, p in BODY_PROMPTS.items())
            + f". Checked against SigLIP's own `logits_per_image` on {ctx['check_n']} validation"
            f" images (largest difference {ctx['check_diff']:.2e}).",
            f"- The head is scored as saved (`{ctx['head_path']}`, float32,"
            " `softmax(coef @ embed + intercept)`); the classifier's own predict_proba agrees"
            f" with it to {ctx['head_diff']:.1e} on validation.",
        ]
    )

    k_in, n_in = rejection["in_class_rejected"], test_n
    k_neg, n_neg = rejection["negatives_rejected"], ctx["negatives_n"]
    k_moto, n_moto = rejection["motorcycles_rejected"], rejection["motorcycles"]
    van_reads = ", ".join(f"{label} {n}" for label, n in rejection["vans_read_as"].items())
    accepted_as = (
        ", ".join(f"{label} {n}" for label, n in rejection["negatives_accepted_as"].items())
        or "none"
    )
    other_body = "\n".join(
        [
            f"With `other_threshold` = {ctx['threshold']:.4f} (the trained head only; the zero-shot"
            " baseline has no calibrated threshold):",
            "",
            "| Images | n | Rejected as `other` | 95 % Wilson CI |",
            "|---|---:|---:|---|",
            f"| In-class test images | {n_in} | {k_in} ({_pct(k_in / n_in)}) |"
            f" {_ci(wilson_interval(k_in, n_in))} |",
            f"| Negatives (VTID2 `Other`), all | {n_neg} | {k_neg} ({_pct(k_neg / n_neg)}) |"
            f" {_ci(wilson_interval(k_neg, n_neg))} |",
            f"| Negatives, the motorcycles | {n_moto} | {k_moto} ({_pct(k_moto / n_moto)}) |"
            f" {_ci(wilson_interval(k_moto, n_moto))} |",
            "",
            f"- The {rejection['vans']} negatives that are vans or minivans (found by eye,"
            f" `NEGATIVE_VANS`) were read as: {van_reads} (van_minibus is right for them).",
            f"- The in-class test images the head accepts are read right"
            f" {rejection['accepted_correct']}/{rejection['accepted']}"
            f" ({_pct(rejection['accepted_correct'] / rejection['accepted'])}); of the"
            f" {k_in} rejected, {rejection['rejected_would_be_right']} would have been right.",
            f"- Accepted negatives were read as: {accepted_as}.",
            f"- What VTID2 files as `Other`: {ctx['negatives_note']}",
        ]
    )

    sources_body = "\n".join(
        [
            "| Source | Test n | Trained top-1 | 95 % CI | Zero-shot top-1 | 95 % CI |",
            "|---|---:|---:|---|---:|---|",
            *(
                f"| {name} | {s['trained']['n']} | {_pct(s['trained']['top1'])} |"
                f" {_ci(s['trained']['top1_ci'])} | {_pct(s['zero_shot']['top1'])} |"
                f" {_ci(s['zero_shot']['top1_ci'])} |"
                for name, s in ctx["by_source"].items()
            ),
        ]
    )

    truck_body = (
        "`truck` is not one of the five trained types: in the service it comes from the vehicle"
        " detector (COCO `truck`), kept unless the head says `pickup` or `van_minibus` with high"
        " confidence (spec section 4.3). No source here has a truck class, so that rule is tuned"
        " and measured in plan 4c (spec section 16); every figure above is over the five"
        " trained types only."
    )

    licence_lines = [
        f"- {titles[s['source']]}: {s['url']}; licence: {s['licence']}"
        + ("" if s["used"] else " - **skipped** (no ~/.kaggle/kaggle.json in this environment)")
        for s in build["sources"]
    ]
    licence_body = "\n".join(
        [
            *licence_lines,
            f"- Encoder: SigLIP 2, {ENCODER_URL} (revision {ENCODER_REVISION});"
            f" {ENCODER_LICENCE}.",
            f"- The head (`{ctx['head_path']}`) is trained on the sources above, so it carries"
            f" their terms: VTID2's {VTID2.licence.split(' (')[0]} asks for attribution; Stanford"
            " Cars states none. It stays in ml/runs/ (not committed).",
        ]
    )

    sections = [
        ("Summary", summary_body),
        ("Data", data_body),
        ("Method", method_body),
        ("Trained head: confusion matrix (test)", confusion_table(trained["confusion"])),
        ("Zero-shot baseline: confusion matrix (test)", confusion_table(zero["confusion"])),
        ("The `other` rejection", other_body),
        ("By source (test)", sources_body),
        ("Truck", truck_body),
        ("Sources and licences", licence_body),
    ]
    data = {
        "test_sets": test_sets,
        "acceptance": {
            "rule": "five-class top-1 on the test split >= 85 % (spec 10.2)",
            "trained_top1": trained["top1"],
            "met": met,
        },
        "dataset": {
            "manifest": _relative(OUT / "manifest.csv"),
            "build": build,
        },
        "encoder": {
            "id": ENCODER,
            "revision": ENCODER_REVISION,
            "licence": ENCODER_LICENCE,
            "processor": ctx["processor_config"],
            "device": ctx["device"],
        },
        "selection": ctx["selection"],
        "trained": trained,
        "zero_shot": {**zero, "prompts": BODY_PROMPTS},
        "other": {**rejection, "threshold": ctx["threshold"]},
        "by_source": ctx["by_source"],
        "outputs": ctx["outputs"],
        "truck": "measured in plan 4c (spec section 16): no truck set exists here",
        "stanford_source": STANFORD.url,
        "predictions": ctx["predictions"],
    }
    return sections, data


# --- the run ---------------------------------------------------------------------------------


def load_manifest() -> list[dict]:
    with (OUT / "manifest.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> None:
    use_d_drive_caches()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--batch", type=int, default=64)
    args = parser.parse_args()

    import torch

    if args.device.startswith("cuda") and not torch.cuda.is_available():
        raise SystemExit(f"{args.device} requested but CUDA is not available")
    build = json.loads((OUT / "build.json").read_text(encoding="utf-8"))
    rows = load_manifest()
    by_split = {split: [r for r in rows if r["split"] == split] for split in SPLITS}
    model, image_processor, tokenizer = load_encoder(args.device)

    def encode(paths: list[Path]) -> np.ndarray:
        return embed_images(paths, model, image_processor, args.device, args.batch)

    cache = FEATURES / f"{ENCODER.split('/')[-1]}@{ENCODER_REVISION[:12]}-{PROCESSOR_BACKEND}.npz"
    features = cached_features([OUT / r["path"] for r in rows], encode, cache)
    index = {id(r): i for i, r in enumerate(rows)}
    x = {split: features[[index[id(r)] for r in by_split[split]]] for split in SPLITS}
    y = {
        split: np.array([CLASSES.index(r["label"]) for r in by_split[split]], dtype=np.int64)
        for split in ("train", "val", "test")
    }

    # --- choices, on validation only ---
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        clf, chosen_c, grid = fit_head(x["train"], y["train"], x["val"], y["val"])
    convergence = [str(w.message) for w in caught if issubclass(w.category, ConvergenceWarning)]
    val_probs = clf.predict_proba(x["val"])
    threshold = other_threshold(val_probs, y["val"])
    head_path = RUN / "body_type_head.npz"
    save_head(head_path, clf, threshold, ENCODER, ENCODER_REVISION)
    with np.load(head_path, allow_pickle=False) as z:
        head = dict(z)
    head_diff = float(np.abs(head_probabilities(head, x["val"]) - val_probs).max())
    if head_diff > 1e-4:
        raise ValueError(f"the saved head is off the classifier by {head_diff}")
    text_path = RUN / "zero_shot_text.npz"
    text = save_text(text_path, model, tokenizer, args.device)
    check_paths = [OUT / r["path"] for r in by_split["val"][:8]]
    check_diff = check_logits(check_paths, text, model, image_processor, tokenizer, args.device)
    val_correct = int((val_probs.argmax(axis=1) == y["val"]).sum())
    selection = {
        "C_grid": [{"C": c, "val_macro_f1": f1} for c, f1 in grid],
        "C": chosen_c,
        "val_top1": val_correct / len(y["val"]),
        "other_threshold": threshold,
        "other_rule": f"{OTHER_PERCENTILE}th percentile of the top probability over the"
        f" {val_correct} correctly classified validation images",
        "n_iter": int(clf.n_iter_.max()),
        "convergence_warnings": convergence,
    }
    RUN.mkdir(parents=True, exist_ok=True)
    (RUN / "selection.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    print(f"chosen C {chosen_c}, other_threshold {threshold:.4f} (validation only)", flush=True)

    # --- the test split, each model once ---
    test_probs = head_probabilities(head, x["test"])
    trained_pred = test_probs.argmax(axis=1)
    zero_pred = zero_shot_logits(text, x["test"]).argmax(axis=1)
    neg_probs = head_probabilities(head, x["negatives"])

    trained = score(y["test"], trained_pred)
    zero = score(y["test"], zero_pred)
    top = test_probs.max(axis=1)
    rejected = top < threshold
    right = trained_pred == y["test"]
    neg_rejected = neg_probs.max(axis=1) < threshold
    neg_accepted_as = Counter(CLASSES[i] for i in neg_probs.argmax(axis=1)[~neg_rejected])
    vans = np.array([Path(r["path"]).stem in NEGATIVE_VANS for r in by_split["negatives"]])
    if vans.sum() != len(NEGATIVE_VANS):
        raise ValueError(f"{vans.sum()} of the {len(NEGATIVE_VANS)} NEGATIVE_VANS are negatives")
    van_reads = Counter(
        NEGATIVE if rejected else CLASSES[int(probs.argmax())]
        for probs, rejected in zip(neg_probs[vans], neg_rejected[vans], strict=True)
    )
    rejection = {
        "in_class_rejected": int(rejected.sum()),
        "in_class_share": float(rejected.mean()),
        "accepted": int((~rejected).sum()),
        "accepted_correct": int((right & ~rejected).sum()),
        "rejected_would_be_right": int((right & rejected).sum()),
        "negatives_rejected": int(neg_rejected.sum()),
        "negatives_share": float(neg_rejected.mean()) if len(neg_rejected) else None,
        "negatives_accepted_as": {c: neg_accepted_as[c] for c in CLASSES if neg_accepted_as[c]},
        "motorcycles": int((~vans).sum()),
        "motorcycles_rejected": int((neg_rejected & ~vans).sum()),
        "vans": int(vans.sum()),
        "vans_read_as": dict(van_reads.most_common()),
    }
    sources = np.array([r["source"] for r in by_split["test"]])
    by_source = {
        name: {
            "trained": score(y["test"][sources == name], trained_pred[sources == name]),
            "zero_shot": score(y["test"][sources == name], zero_pred[sources == name]),
        }
        for name in sorted(set(sources.tolist()))
    }

    def rel(r: dict) -> str:
        return _relative(OUT / r["path"])

    predictions = {
        "test": [
            {
                "path": rel(r),
                "source": r["source"],
                "label": r["label"],
                "trained": CLASSES[int(p)],
                "trained_top_probability": round(float(t), 4),
                "zero_shot": CLASSES[int(z)],
            }
            for r, p, t, z in zip(by_split["test"], trained_pred, top, zero_pred, strict=True)
        ],
        "negatives": [
            {
                "path": rel(r),
                "trained": CLASSES[int(probs.argmax())],
                "trained_top_probability": round(float(probs.max()), 4),
            }
            for r, probs in zip(by_split["negatives"], neg_probs, strict=True)
        ],
    }
    processor_config = json.loads(json.dumps(image_processor.to_dict(), default=str))
    processor_summary = (
        f"resize to {processor_config.get('size')}, resample {processor_config.get('resample')},"
        f" rescale {processor_config.get('rescale_factor')}, normalise mean"
        f" {processor_config.get('image_mean')} std {processor_config.get('image_std')}"
    )
    outputs = {
        _relative(p): {"sha256": sha256_file(p)}
        for p in (head_path, text_path, RUN / "selection.json")
    }
    ctx = {
        "build": build,
        "trained": trained,
        "zero_shot": zero,
        "other": rejection,
        "negatives_n": len(by_split["negatives"]),
        "negatives_note": NEGATIVES_NOTE,
        "C": chosen_c,
        "grid": grid,
        "threshold": threshold,
        "train_n": len(y["train"]),
        "val_n": len(y["val"]),
        "val_correct": val_correct,
        "device": args.device,
        "processor_class": type(image_processor).__name__,
        "processor_summary": processor_summary,
        "processor_config": processor_config,
        "logit_scale": float(text["logit_scale"]),
        "logit_bias": float(text["logit_bias"]),
        "check_n": len(check_paths),
        "check_diff": check_diff,
        "head_path": _relative(head_path),
        "head_diff": head_diff,
        "selection": selection,
        "by_source": by_source,
        "outputs": outputs,
        "predictions": predictions,
    }
    sections, data = build_report(ctx)
    path = write_report("body-type", "Car body type: SigLIP 2 head vs zero-shot", sections, data)
    print(sections[0][1])
    print(f"report: {_relative(path)}")


if __name__ == "__main__":
    main()
