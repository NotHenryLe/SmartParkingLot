#!/usr/bin/env python3
"""Numbers typed by hand in the new report, and which of them the old 118-page report also contains.

    python Report/measurements/audit_numbers.py [--all]

The old report's figures were wrong and none may be reused. A number that stands in both is therefore looked at
by a person: it must come from the code (SOURCES.md), from a cited source, or from the lot's plan. Measured
numbers do not appear here at all, because they are macros. Prints file, line, number and context.
"""

import re
import sys

import common

OLD = common.REPO.parent / "phase1-report" / "Report" / "chapters"
NUMBER = re.compile(r"(?<![\w\\.{}-])\d+(?:(?:\{,\}|,)\d{3})*(?:\.\d+)?(?![\w}])")
SKIP = re.compile(r"\\(?:ref|cite|label|input|includegraphics|includesvg|url|href|texttt)(?:\[[^]]*\])?\{[^}]*\}|"
                  r"\\(?:begin|end)\{[^}]*\}(?:\[[^]]*\])?|L\{[^}]*\}|C\{[^}]*\}|\\addlinespace\[[^]]*\]|(?<!\\)%.*|"
                  r"\{@\{\}[^\n]*|leftmargin=[^,\]]*|topsep=\S+|width=[^,\]]*|(?:FR|NFR|CON)-[\d.]+")


def numbers(folder) -> dict[str, list[tuple[str, int, str]]]:
    found: dict[str, list[tuple[str, int, str]]] = {}
    for path in sorted(folder.glob("*.tex")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            bare = SKIP.sub(lambda m: " " * len(m[0]), line)
            for m in NUMBER.finditer(bare):
                value = m[0].replace("{,}", "").replace(",", "")
                found.setdefault(value, []).append((path.name, n, line[max(0, m.start() - 45):m.end() + 35].strip()))
    return found


def main() -> int:
    new, old = numbers(common.HERE.parent / "chapters"), numbers(OLD)
    shown = 0
    for value in sorted(new, key=float):
        both = value in old
        if not both and "--all" not in sys.argv:
            continue
        if float(value) <= 12 and value.isdigit():
            continue
        for name, line, text in new[value]:
            shown += 1
            print(f"{value:>9} {'BOTH' if both else '    '} {name}:{line}: {text}")
    print(f"{shown} places; {sum(v in old for v in new)} of {len(new)} distinct numbers also stand in the old report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
