"""Tests for scripts/brief.py CLI."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "brief.py"
H2 = "#" * 2

SAMPLE_PLAN = f"""# demo

{H2} Goal
Ship fast and safe.

{H2} Slices
- [ ] 1. src/auth.py — auth handler (parallel: yes)
- [ ] 2. src/db.py — db store | `python3 -m unittest tests/test_db.py` (parallel: yes)
"""


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class BriefCliTests(unittest.TestCase):
    def test_generates_brief_and_gates_missing_bar_or_slice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "demo.md"
            plan.write_text(SAMPLE_PLAN, encoding="utf-8")

            missing_plan = run_cli(str(Path(tmp) / "nope.md"), "--slice", "1")
            self.assertEqual(missing_plan.returncode, 2)

            missing_slice = run_cli(str(plan), "--slice", "9", "--json")
            self.assertEqual(missing_slice.returncode, 1)
            self.assertEqual(json.loads(missing_slice.stdout)["error"], "slice_not_found")

            missing_bar = run_cli(str(plan), "--slice", "1", "--json")
            self.assertEqual(missing_bar.returncode, 1)
            self.assertEqual(json.loads(missing_bar.stdout)["missing"], ["bar"])

            ok = run_cli(
                str(plan),
                "--slice",
                "2",
                "--owner",
                "@S2-Db",
                "--worktree",
                "/tmp/wt-db",
                "--branch",
                "slice-2-db",
            )
            self.assertEqual(ok.returncode, 0, ok.stderr)
            for token in (
                "@s2-db — Slice #2",
                "FILES: src/db.py, tests/test_db.py",
                "BAR: python3 -m unittest tests/test_db.py",
                "worktree=/tmp/wt-db branch=slice-2-db",
                "no git",
                "@reviewer [done] [S2] green",
            ):
                self.assertIn(token, ok.stdout)

            capped = run_cli(str(plan), "--slice", "2", "--max-chars", "120")
            self.assertEqual(capped.returncode, 0, capped.stderr)
            self.assertLessEqual(len(capped.stdout), 121)
            self.assertIn("truncated", capped.stdout)


if __name__ == "__main__":
    unittest.main()
