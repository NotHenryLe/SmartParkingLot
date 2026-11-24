"""Dated evaluation reports: ml/reports/<YYYY-MM-DD>-<name>.md and .json.

A figure that cannot be traced to its labelled images is worth nothing (spec section 2), so every
report opens with the date, the git commit it was measured at and the test sets it used.
"""

import datetime
import json
import subprocess
from pathlib import Path

from spl_ml.paths import REPO, REPORTS


def _today() -> datetime.date:
    return datetime.date.today()


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def _commit() -> str:
    """The short HEAD commit, marked when the working tree has changes the commit lacks."""
    try:
        commit = _git("rev-parse", "--short", "HEAD")
        dirty = _git("status", "--porcelain")
    except (OSError, subprocess.CalledProcessError):
        return "unknown (git unavailable)"
    return f"{commit} (with uncommitted changes)" if dirty else commit


def write_report(name: str, title: str, sections: list[tuple[str, str]], data: dict) -> Path:
    """Write the report's markdown and its data, and return the markdown's path.

    `data["test_sets"]` (one line per test set: source, split, size, licence) is required and
    heads the markdown with the date and the commit; each section is a heading and its body.
    The JSON holds `data` with the title, date and commit added.
    """
    test_sets = data.get("test_sets")
    if not test_sets:
        raise ValueError("a report needs data['test_sets'], the test sets it was measured on")
    date = _today().isoformat()
    commit = _commit()

    lines = [f"# {title}", "", f"- Date: {date}", f"- Commit: {commit}", "- Test sets:"]
    lines += [f"  - {test_set}" for test_set in test_sets]
    for heading, body in sections:
        lines += ["", f"## {heading}", "", body.strip("\n")]

    REPORTS.mkdir(parents=True, exist_ok=True)
    markdown = REPORTS / f"{date}-{name}.md"
    markdown.write_text("\n".join(lines) + "\n", encoding="utf-8")
    payload = {"title": title, "date": date, "commit": commit, **data}
    (REPORTS / f"{date}-{name}.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return markdown
