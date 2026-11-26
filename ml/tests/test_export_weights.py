"""Which character-detector weights the export takes, and which the parity test reads: the ones the
newest plate-ocr report evaluated, by SHA-256, inside the repository. A run folder named in code
would export old weights after a retrain while the manifest named the new report."""

import hashlib
import json
from pathlib import Path

import pytest

from spl_ml.export import export_all, parity


@pytest.fixture
def repo(tmp_path, monkeypatch) -> Path:
    """A repository root of its own, with ml/reports/ in it."""
    root = (tmp_path / "repo").resolve()
    (root / "ml" / "reports").mkdir(parents=True)
    monkeypatch.setattr(export_all, "REPO", root)
    monkeypatch.setattr(export_all, "REPORTS", root / "ml" / "reports")
    return root


def weights(root: Path, run: str, content: bytes) -> Path:
    path = root / "ml" / "runs" / run / "weights" / "best.pt"
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    return path


def plate_report(root: Path, date: str, run: str, content: bytes) -> Path:
    """A plate-ocr report's JSON as spl_ml.eval.plate writes it, the parts the export reads."""
    trained = {
        "weights": f"ml/runs/{run}/weights/best.pt",
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    path = root / "ml" / "reports" / f"{date}-plate-ocr.json"
    path.write_text(json.dumps({"trained": trained}), encoding="utf-8")
    return path


def test_the_export_takes_the_weights_the_newest_plate_report_evaluated(repo):
    weights(repo, "ocr-chars-20261124", b"old")
    new = weights(repo, "ocr-chars-20261201", b"new")
    plate_report(repo, "2026-11-24", "ocr-chars-20261124", b"old")
    plate_report(repo, "2026-12-01", "ocr-chars-20261201", b"new")
    found, report = export_all.evaluated_char_weights()
    assert found == new
    assert report == repo / "ml" / "reports" / "2026-12-01-plate-ocr.md"
    assert export_all.evaluated_char_weights(Path("ml/runs/ocr-chars-20261201/weights/best.pt"))[
        0
    ] == new  # a path given relative to the repository root


def test_weights_the_newest_report_did_not_evaluate_are_refused(repo):
    old = weights(repo, "ocr-chars-20261124", b"old")
    weights(repo, "ocr-chars-20261201", b"new")
    plate_report(repo, "2026-12-01", "ocr-chars-20261201", b"new")
    with pytest.raises(ValueError, match="not the model ml/reports/2026-12-01-plate-ocr.json"):
        export_all.evaluated_char_weights(old)


def test_retrained_weights_without_their_report_are_refused(repo):
    # Task 7 re-run, its best.pt overwritten, but the evaluation (README step 4) not run again.
    weights(repo, "ocr-chars-20261201", b"retrained")
    plate_report(repo, "2026-12-01", "ocr-chars-20261201", b"new")
    with pytest.raises(ValueError, match="evaluate it first"):
        export_all.evaluated_char_weights()


def test_weights_outside_the_repository_are_refused(repo, tmp_path):
    outside = tmp_path / "elsewhere" / "best.pt"
    outside.parent.mkdir()
    outside.write_bytes(b"new")
    plate_report(repo, "2026-12-01", "ocr-chars-20261201", b"new")
    with pytest.raises(ValueError, match="outside the repository"):
        export_all.evaluated_char_weights(outside)


def test_missing_weights_or_a_missing_report_are_refused(repo):
    with pytest.raises(ValueError, match="no ml/reports/\\*-plate-ocr.json"):
        export_all.evaluated_char_weights()
    plate_report(repo, "2026-12-01", "ocr-chars-20261201", b"new")
    with pytest.raises(ValueError, match="does not exist"):
        export_all.evaluated_char_weights()


def test_a_path_outside_the_repository_is_never_written_as_it_is(repo, tmp_path):
    assert export_all._relative(repo / "ml" / "runs" / "x.pt") == "ml/runs/x.pt"
    with pytest.raises(ValueError, match="outside the repository"):
        export_all._relative(tmp_path / "elsewhere" / "x.pt")


@pytest.fixture
def facts(tmp_path, monkeypatch) -> Path:
    """export.json, in a repository root of its own."""
    root = (tmp_path / "repo").resolve()
    path = root / "ml" / "runs" / "export" / "export.json"
    path.parent.mkdir(parents=True)
    monkeypatch.setattr(parity, "REPO", root)
    monkeypatch.setattr(parity, "FACTS", path)
    return path


def record(path: Path, char_detector: dict) -> None:
    path.write_text(json.dumps({"sources": {"char_detector": char_detector}}), encoding="utf-8")


def test_parity_reads_the_weights_export_json_names(facts):
    assert parity.exported_char_weights() is None  # no export yet
    assert parity.char_samples_missing()[0] == "ml/runs/export/export.json"
    record(facts, {"weights": "ml/runs/ocr-chars-20261201/weights/best.pt"})
    expected = facts.parents[3] / "ml/runs/ocr-chars-20261201/weights/best.pt"
    assert parity.exported_char_weights() == expected


@pytest.mark.parametrize("recorded", ["../outside/best.pt", "C:/elsewhere/best.pt"])
def test_parity_refuses_weights_outside_the_repository(facts, recorded):
    record(facts, {"weights": recorded})
    with pytest.raises(ValueError, match="outside the repository"):
        parity.exported_char_weights()


def test_parity_refuses_weights_that_are_not_the_exported_ones(facts):
    path = facts.parents[3] / "ml" / "runs" / "r" / "best.pt"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"retrained since")
    record(facts, {"weights": "ml/runs/r/best.pt", "sha256": hashlib.sha256(b"new").hexdigest()})
    with pytest.raises(ValueError, match="not the weights"):
        parity.exported_char_weights()
