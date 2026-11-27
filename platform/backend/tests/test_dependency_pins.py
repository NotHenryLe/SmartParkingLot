"""The backend's dependency pins are written twice: in pyproject.toml, which CI and
the host venv install, and in the Dockerfile's pip line, which the image installs
before copying the code so that a code change does not reinstall them. A pin changed
in one place only lets CI and the image run different versions, the drift that hung
CI on 2026-11-26 (Starlette 1.10 there, 1.6 on the host).

Both files are in the backend image too (COPY backend/ /app/), so this runs there.
"""

import re
import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BACKEND = Path(__file__).resolve().parents[1]
#: Installed from shared/sp_schemas by path, so it carries no version.
LOCAL = {"sp-schemas"}
#: The dev extra's packages the image installs: it runs the tests, not the linter.
DEV_IN_IMAGE = {"pytest", "pytest-asyncio"}


def keyed(specs: list[str]) -> dict[str, Requirement]:
    requirements = [Requirement(spec) for spec in specs]
    return {canonicalize_name(req.name): req for req in requirements}


def pyproject() -> tuple[dict[str, Requirement], dict[str, Requirement]]:
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return keyed(project["dependencies"]), keyed(project["optional-dependencies"]["dev"])


def dockerfile_pins() -> dict[str, Requirement]:
    """The quoted specs of the pip install that lists the dependencies."""
    text = (BACKEND / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
    lines = [line for line in text.splitlines() if line.startswith("RUN pip install")]
    listing = [line for line in lines if '"fastapi' in line]
    assert len(listing) == 1, f"expected one pip line listing fastapi, found {lines}"
    return keyed(re.findall(r'"([^"]+)"', listing[0]))


def same(left: Requirement, right: Requirement) -> bool:
    return left.extras == right.extras and left.specifier == right.specifier


def test_dockerfile_installs_the_pyproject_pins():
    runtime, dev = pyproject()
    expected = {name: req for name, req in runtime.items() if name not in LOCAL}
    expected |= {name: req for name, req in dev.items() if name in DEV_IN_IMAGE}
    image = dockerfile_pins()

    assert sorted(image) == sorted(expected)
    differing = [f"{image[name]} vs {expected[name]}" for name in image
                 if not same(image[name], expected[name])]
    assert differing == [], "Dockerfile vs pyproject.toml"


def test_every_pin_stops_below_a_next_release():
    """Each pin has an upper bound, so no environment can float past what the gates ran."""
    runtime, dev = pyproject()
    unbounded = [
        str(req)
        for name, req in (runtime | dev).items()
        if name not in LOCAL and not any(spec.operator in ("<", "==") for spec in req.specifier)
    ]
    assert unbounded == []


def test_starlette_has_its_own_pin():
    """FastAPI asks only starlette>=1.6, so without its own pin Starlette floats."""
    runtime, _ = pyproject()
    assert "starlette" in runtime
