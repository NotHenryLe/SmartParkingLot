# Phase 1 report (LaTeX)

The merged Phase 1 thesis report: the gate subsystem (SmartParking repository) and the
lot-and-platform subsystem (SmartParkingLot repository). English, pdfLaTeX, one chapter per file
under `chapters/`.

## Build

```sh
docker build -t spk-tex:local Report/tex   # once
bash Report/build.sh                       # from the repository root
```

`build.sh` copies the sources to `Report/build/` (git-ignored), runs `pdflatex`, `bibtex` and
`pdflatex` twice in the image, and prints the page count, undefined references and citations,
overfull boxes and every `\todo{` use. It exits 1 on a LaTeX error, a multiply defined label, a
missing character, an undefined T5 font shape or an overfull box over 5 pt. `STRICT=1 bash
Report/build.sh` also fails on any undefined reference or citation.

## Simulation video

`\SimVideoURL`, the link to the Unity simulation video, is defined in `main.tex` right after the
`\todo` macro.

## Sources

`SOURCES.md` lists the source (file, section or line, commit) of every number brought from the
SmartParkingLot repository.
