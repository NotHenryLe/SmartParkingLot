#!/usr/bin/env bash
# Build the report in the spk-tex:local image and check the log.
# Usage: bash Report/build.sh        (STRICT=1 also fails on undefined refs)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"

# Before the old PDF is deleted: without Docker or the image there would be no new one.
docker image inspect spk-tex:local >/dev/null 2>&1 || { echo "Docker or the image spk-tex:local is missing; build/ is left as it was"; exit 1; }
rm -rf build && mkdir build
cp main.tex numbers.tex references.bib build/
cp -r chapters figures build/

MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W 2>/dev/null || pwd)/build:/work" -w /work spk-tex:local \
  sh -c 'pdflatex -interaction=nonstopmode main.tex >/dev/null;
         bibtex main >/dev/null;
         pdflatex -interaction=nonstopmode main.tex >/dev/null;
         pdflatex -interaction=nonstopmode main.tex >/dev/null;
         pdflatex -interaction=nonstopmode main.tex >/dev/null'
LOG=build/main.log
[ -f "$LOG" ] || { echo "no log: the build did not run"; exit 1; }

fail=0
echo "== pages"
grep -a 'Output written on main.pdf' "$LOG" || { echo "no PDF produced"; fail=1; }

echo "== undefined references and citations"
undef=$(grep -a -E "(Reference|Citation) .* undefined" "$LOG" | sort -u)
echo "${undef:-none}"
[ -n "$undef" ] && [ "${STRICT:-0}" = 1 ] && fail=1

echo "== overfull boxes"
grep -a 'Overfull' "$LOG" || echo none
big=$(grep -a -E 'Overfull \\[hv]box \(([0-9]+\.[0-9]+)pt' "$LOG" | sed -E 's/.*\(([0-9.]+)pt.*/\1/' | awk '$1>5')
[ -n "$big" ] && { echo "overfull over 5 pt: $big"; fail=1; }

echo "== todo uses"
grep -n '\\todo{' main.tex chapters/*.tex | grep -v 'newcommand' || echo none

grep -a -E '^!' "$LOG" && fail=1
grep -a -q 'multiply defined' "$LOG" && { echo "multiply defined labels"; fail=1; }
grep -a -q 'Missing character' "$LOG" && { echo "Missing character"; fail=1; }
grep -a 'Font shape' "$LOG" | grep -a 'T5' | grep -a -q 'undefined' && { echo "undefined T5 font shape"; fail=1; }

[ $fail = 0 ] && echo "BUILD OK" || echo "BUILD FAILED"
exit $fail
