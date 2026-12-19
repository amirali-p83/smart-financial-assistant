"""Every test id promised by docs/04-financial-rules.md must exist in the test-suite.

The rules document is the source of truth (R-xx → TC-xx / INV-xx). This meta-test fails when
someone adds a rule/test id to the document without writing the test (or renames a test so
that the id disappears).

Scope: TC-01 … TC-29 and every INV-xx. TC-28/TC-29 (assistant) were added in phase 5.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "04-financial-rules.md"
TESTS = Path(__file__).resolve().parent
LAST_TC_OF_THIS_PHASE = 29


def documented_ids() -> list[str]:
    text = DOC.read_text(encoding="utf-8")
    ids = set(re.findall(r"\b(?:TC|INV)-\d{2}\b", text))
    return sorted(i for i in ids if i.startswith("INV") or int(i[3:]) <= LAST_TC_OF_THIS_PHASE)


def test_documented_ids_are_found() -> None:
    ids = documented_ids()
    assert "TC-12" in ids and "INV-02" in ids and len(ids) >= 25


@pytest.mark.parametrize("test_id", documented_ids())
def test_every_documented_id_has_a_test(test_id: str) -> None:
    prefix, number = test_id.split("-")
    pattern = re.compile(rf"(?<![a-z0-9]){prefix}[-_]?{number}(?![0-9])", re.IGNORECASE)
    haystack = [
        p for p in TESTS.rglob("*.py") if p.name != Path(__file__).name and p.suffix == ".py"
    ]
    assert any(pattern.search(p.read_text(encoding="utf-8")) for p in haystack), (
        f"{test_id} is in docs/04-financial-rules.md but no test mentions it"
    )
