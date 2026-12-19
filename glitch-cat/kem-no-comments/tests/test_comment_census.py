"""Tests for comment_census.py (counts, baseline ratchet, negative control).

Run: python3 -m unittest discover -s glitch-cat/kem-no-comments/tests -v
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "comment_census.py"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


class CommentCensusTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "a.py").write_text(
            "# full line comment\nx = 1  # trailing does not count as full-line\n# another\n",
            encoding="utf-8",
        )
        (self.root / "b.ts").write_text(
            "// one\nconst x = 1;\n/* block\ncontinues */\n// two\n",
            encoding="utf-8",
        )
        (self.root / "c.md").write_text("# markdown heading\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def census(self) -> dict:
        proc = run("census", str(self.root), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_counts_hash_and_slash_comments(self) -> None:
        data = self.census()
        self.assertEqual(data["total"], 6)
        counts = {Path(k).name: v for k, v in data["counts"].items()}
        self.assertEqual(counts, {"a.py": 2, "b.ts": 4})

    def test_baseline_round_trip_and_ratchet(self) -> None:
        baseline = self.root / "baseline.json"
        proc = run("gate", str(self.root), "--baseline", str(baseline), "--write-baseline")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = run("gate", str(self.root), "--baseline", str(baseline))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with (self.root / "a.py").open("a", encoding="utf-8") as fh:
            fh.write("# new comment\n")
        proc = run("gate", str(self.root), "--baseline", str(baseline), "--json")
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["total"], report["baseline_total"] + 1)

    def test_gate_without_baseline_fails(self) -> None:
        proc = run("gate", str(self.root), "--baseline", str(self.root / "missing.json"))
        self.assertEqual(proc.returncode, 1)

    def test_skips_archived_and_bench_dirs(self) -> None:
        for skipped in ("archived", "bench"):
            d = self.root / skipped
            d.mkdir()
            (d / "noise.py").write_text("# skipped\n# also skipped\n", encoding="utf-8")
        data = self.census()
        self.assertEqual(data["total"], 6)
        self.assertTrue(all("archived" not in k and "bench" not in k for k in data["counts"]))


if __name__ == "__main__":
    unittest.main()
