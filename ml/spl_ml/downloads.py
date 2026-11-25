"""Downloads pinned by SHA-256. A source that changes under its URL would change the models without
anyone noticing, so a file that is not the pinned one is refused, never used.

The files are data: they are hashed and read, nothing in them is run.
"""

import shutil
import urllib.request
from collections.abc import Callable
from pathlib import Path

from spl_recognizer.manifest import sha256_file

#: Writes a download into the path it is given.
Fetch = Callable[[Path], None]


class PinMismatch(ValueError):
    """A file whose SHA-256 is not the pinned one."""


def check_pinned(path: Path, sha256: str, shown: str | None = None) -> None:
    """Refuse `path` unless its SHA-256 is `sha256`; the message calls it `shown` (its name)."""
    found = sha256_file(path)
    if found != sha256:
        raise PinMismatch(
            f"{shown or path.name} has SHA-256 {found}, not the pinned {sha256}. It is not the"
            " file the models were built from, so it was not used. If the source changed on"
            " purpose, check the new file and update the pin."
        )


def url_fetcher(url: str) -> Fetch:
    """A Fetch that copies `url` (http, https or file) to the path."""

    def fetch(part: Path) -> None:
        with urllib.request.urlopen(url, timeout=60) as response, part.open("wb") as out:
            shutil.copyfileobj(response, out)

    return fetch


def download_pinned(dest: Path, sha256: str, fetch: Fetch) -> Path:
    """`dest`, downloaded by `fetch` unless it is already there, refused unless its SHA-256 is
    `sha256`. A download lands in `<dest>.part` and takes the name only once it checks out; one
    that does not is removed. A file already at `dest` that does not check out is left alone."""
    if dest.is_file():
        check_pinned(dest, sha256)
        return dest
    part = dest.with_name(dest.name + ".part")
    part.unlink(missing_ok=True)
    try:
        fetch(part)
        check_pinned(part, sha256, f"the download of {dest.name}")
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    part.replace(dest)
    return dest
