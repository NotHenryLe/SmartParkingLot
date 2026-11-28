"""Every requirement ID the other docs cite is one doc 02 defines - plan 4e, Review Focus 1.

Docs 03 and 06 and platform/README.md cite FR, NFR and CON IDs; a renumbered or never-written
requirement would leave them pointing at nothing. Without docs/ every test skips, as in
test_doc_facts.py.
"""

import re

from .test_doc_facts import DOCS, pytestmark  # noqa: F401  (pytestmark skips without docs/)

#: An ID in the first cell of one of doc 02's requirement tables.
DEFINED = re.compile(r"^\| (FR-\d+\.\d+|NFR-\d+|CON-\d+) \|", re.M)
#: An ID anywhere in prose.
CITED = re.compile(r"\b(FR-\d+\.\d+|NFR-\d+|CON-\d+)\b")


def test_every_requirement_id_the_docs_cite_is_defined_in_doc_02():
    defined = set(DEFINED.findall((DOCS / "02-requirements.md").read_text(encoding="utf-8")))
    citing = (
        DOCS / "03-vehicle-recognition.md",
        DOCS / "06-iot-platform-claude-code-guide.md",
        DOCS.parent / "platform" / "README.md",
    )
    for path in citing:
        cited = set(CITED.findall(path.read_text(encoding="utf-8")))
        missing = sorted(cited - defined)
        assert not missing, f"{path.name} cites {missing}, which doc 02 does not define"
