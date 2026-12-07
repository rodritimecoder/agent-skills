#!/usr/bin/env python3
"""Check that every capability claim has a proof.

`references/coverage.md` is the claim map for this skill. A row is only
legitimate when its Proof is `test:<method in tests/test_*.py>` with
Status `pass`, or `untested:<reason>` with Status `untested`. This test runs
with or without a browser: it parses files, it does not drive CDP.

    python3 -m unittest tests/test_coverage_map.py
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
COVERAGE = HERE.parent / "references" / "coverage.md"

LAYERS = ("hands", "eyes", "pixels", "states", "errors", "cli", "http", "gate", "forge", "control", "stack")
PROOF_TEST = re.compile(r"^test:([A-Za-z_][A-Za-z0-9_]*)$")
PROOF_UNTESTED = re.compile(r"^untested:(\S.*)$")
DEFINED_TEST = re.compile(r"^[ \t]*def[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*\([ \t]*self", re.MULTILINE)


def parse_rows(text: str) -> list[dict[str, str]]:
    rows = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not cells or cells[0] == "Claim":
            continue
        if all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells if cell):
            continue
        row = {"claim": cells[0] if cells else ""}
        row["layer"] = cells[1] if len(cells) > 1 else ""
        row["proof"] = cells[2] if len(cells) > 2 else ""
        row["status"] = cells[3] if len(cells) > 3 else ""
        row["columns"] = str(len(cells))
        row["raw"] = stripped
        rows.append(row)
    return rows


def validate(rows: list[dict[str, str]], defined: set[str]) -> list[str]:
    problems = []
    for row in rows:
        label = f'row "{row["claim"]}" (proof: {row["proof"] or "(missing)"})'
        if row["columns"] != "4":
            problems.append(f"{label}: expected 4 columns (Claim, Layer, Proof, Status), got {row['columns']}")
        if not row["claim"]:
            problems.append(f"{label}: claim is empty")
        if not row["layer"]:
            problems.append(f"{label}: layer is empty")
        if not row["proof"]:
            problems.append(f"{label}: proof is missing")
            continue
        if not row["status"]:
            problems.append(f"{label}: status is missing")
        elif row["status"] not in ("pass", "untested"):
            problems.append(f"{label}: status {row['status']!r} is not pass or untested")

        test_match = PROOF_TEST.fullmatch(row["proof"])
        untested_match = PROOF_UNTESTED.fullmatch(row["proof"])
        if test_match:
            name = test_match.group(1)
            if name not in defined:
                problems.append(f"{label}: test {name} is not defined in tests/test_*.py")
            if row["status"] != "pass":
                problems.append(f"{label}: a test: proof must have status pass, not {row['status']!r}")
        elif untested_match:
            if row["status"] != "untested":
                problems.append(f"{label}: an untested: proof must have status untested, not {row['status']!r}")
        else:
            problems.append(f"{label}: proof is neither test:<method> nor untested:<reason>")

    seen = {row["layer"] for row in rows}
    for layer in LAYERS:
        if layer not in seen:
            problems.append(f"layer {layer!r} has no row in the claim map")
    return problems


class CoverageMapTest(unittest.TestCase):
    def test_coverage_map_is_complete_and_proven(self):
        self.assertTrue(COVERAGE.is_file(), f"claim map not found at {COVERAGE}")
        suites = sorted(p for p in HERE.glob("test_*.py") if p.name != Path(__file__).name)
        self.assertTrue(suites, f"no test_*.py suites found in {HERE}")
        defined: set[str] = set()
        for suite in suites:
            defined.update(DEFINED_TEST.findall(suite.read_text(encoding="utf-8")))
        rows = parse_rows(COVERAGE.read_text(encoding="utf-8"))
        self.assertTrue(rows, f"no table rows parsed from {COVERAGE}")
        problems = validate(rows, defined)
        self.assertFalse(problems, "\n".join(problems))


if __name__ == "__main__":
    unittest.main()
