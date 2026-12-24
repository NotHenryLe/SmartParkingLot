"""Printing from a command-line tool."""

import sys


def utf8_output() -> None:
    """Let print() take any name. A redirected or piped output on Windows is cp1252, where a
    Vietnamese folder name raises UnicodeEncodeError (and `-I` ignores PYTHONUTF8)."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
