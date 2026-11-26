"""ml/requirements.lock: the environment the models were built with, which ml/README.md's Setup
installs from. It is written by `uv pip freeze`; these catch a lock written carelessly."""

import re

from spl_ml.paths import ML

LOCK = ML / "requirements.lock"
PINNED = re.compile(r"^[a-z0-9][a-z0-9._-]*==[0-9][^\s;]*$")


def lines() -> list[str]:
    text = LOCK.read_text(encoding="utf-8").splitlines()
    return [line for line in text if line.strip() and not line.startswith("#")]


def test_every_line_is_one_package_at_one_exact_version():
    assert [line for line in lines() if not PINNED.match(line)] == []


def test_the_lock_names_no_local_path():
    # The editable installs' lines hold the checkout's absolute path; the README installs them.
    text = LOCK.read_text(encoding="utf-8")
    assert "file:" not in text and not re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]", text)
    names = {line.split("==")[0] for line in lines()}
    assert not names & {"spl-ml", "spl-recognizer", "sp-schemas"}


def test_torch_is_the_cuda_build_and_transformers_is_5():
    versions = dict(line.split("==") for line in lines())
    assert versions["torch"].endswith("+cu128") and versions["torchvision"].endswith("+cu128")
    assert versions["transformers"].startswith("5.")
    assert "https://download.pytorch.org/whl/cu128" in LOCK.read_text(encoding="utf-8")
