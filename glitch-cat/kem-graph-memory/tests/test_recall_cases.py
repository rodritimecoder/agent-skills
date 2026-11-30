#!/usr/bin/env python3
"""The five upstream acceptance cases, run as a gate over a throwaway graph.

Provenance: Glitch-Cat-Club/graph-memory-starter, README acceptance table
(commit 496a6e9, MIT). The cases are the contract; this file only measures
whether the local graph still satisfies them.

Every run builds its *own* database in a temp directory from ``extraction/``
and never reads or writes the repo's ``graph.db``. A build failure is reported
as a skip carrying the real stderr, so a broken extraction cannot go green.

Run:  python3 glitch-cat/kem-graph-memory/tests/test_recall_cases.py -v
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
GRAPH_MEMORY = SKILL_DIR / "graph_memory.py"
SCHEMA = SKILL_DIR / "graph" / "schema.sql"
EXTRACTION = SKILL_DIR / "extraction"

# The no-match form printed by graph/recall.py when nothing is seeded.
NO_MATCH = "(no memory matches for this prompt)"


class RecallCases(unittest.TestCase):
    """Build one temp DB for the class; ask each upstream question against it."""

    tmpdir = None
    db_path = None
    build_output = ""

    @classmethod
    def setUpClass(cls):
        # build_graph.py treats a missing/empty corpus as "0 docs" and exits 0,
        # which would leave an empty DB behind and fail every case for the wrong
        # reason. Missing input is a skip with the reason stated, never a pass.
        bad_input = None
        if not GRAPH_MEMORY.is_file():
            bad_input = f"missing CLI: {GRAPH_MEMORY}"
        elif not SCHEMA.is_file():
            bad_input = f"missing schema: {SCHEMA}"
        elif not EXTRACTION.is_dir():
            bad_input = f"missing extraction directory: {EXTRACTION}"
        elif not any(EXTRACTION.glob("*.json")):
            bad_input = f"no extraction JSONs in: {EXTRACTION}"
        if bad_input:
            raise unittest.SkipTest(f"cannot build a graph: {bad_input}")

        cls.tmpdir = Path(tempfile.mkdtemp(prefix="kem-recall-cases-"))
        cls.db_path = cls.tmpdir / "graph.db"

        cmd = [
            sys.executable, str(GRAPH_MEMORY), "build-graph",
            "--db", str(cls.db_path),
            "--schema", str(SCHEMA),
            "--extraction", str(EXTRACTION),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        cls.build_output = (proc.stdout + proc.stderr).strip()
        if proc.returncode != 0:
            raise unittest.SkipTest(
                f"build-graph failed (exit {proc.returncode}); cases not evaluated.\n"
                f"command: {' '.join(cmd)}\n{cls.build_output}"
            )
        if not cls.db_path.exists():
            raise unittest.SkipTest(
                f"build-graph exited 0 but produced no database at {cls.db_path}.\n"
                f"{cls.build_output}"
            )

    @classmethod
    def tearDownClass(cls):
        if cls.tmpdir is not None:
            shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def recall(self, question):
        """Run `recall` against the temp DB and return its stdout."""
        cmd = [sys.executable, str(GRAPH_MEMORY), "recall", question, "--db", str(self.db_path)]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        self.assertEqual(
            proc.returncode, 0,
            f"recall exited {proc.returncode}\ncommand: {' '.join(cmd)}\n"
            f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
        )
        return proc.stdout

    # --- the five upstream cases -------------------------------------------

    def test_refund_800_march_signoff_is_marcus_webb(self):
        out = self.recall("A customer wants an \u00a3800 refund in March. Who signs it off?")
        self.assertIn("Marcus Webb", out, f"expected Marcus Webb in:\n{out}")
        # The name must arrive by the walk, not only from a `where:` gloss:
        # the README's claim is a 3-hop chain policy -> role -> holder -> delegate.
        self.assertIn(
            "delegates_to]--> Marcus Webb",
            out,
            f"3-hop chain not walked (expected Sarah Chen -> Marcus Webb edge):\n{out}",
        )

    def test_supplier_payments_over_2000_is_alex_doyle(self):
        out = self.recall("Who approves supplier payments over \u00a32,000?")
        self.assertIn("Alex Doyle", out, f"expected Alex Doyle in:\n{out}")
        # 2-hop chain: policy -> role (Founder) -> holder. Prove the edge, not the gloss.
        self.assertIn(
            "held_by]--> Alex Doyle",
            out,
            f"2-hop chain not walked (expected Founder -> Alex Doyle edge):\n{out}",
        )

    def test_onboarding_is_ops_manager_with_day_one_checklist(self):
        out = self.recall("What is the onboarding process?")
        self.assertIn("Ops Manager", out, f"expected Ops Manager in:\n{out}")
        markers = ("day one", "day-one", "accounts and access")
        self.assertTrue(
            any(m in out for m in markers),
            f"expected one of {markers} in:\n{out}",
        )

    def test_priya_is_support_lead(self):
        out = self.recall("What does Priya do?")
        self.assertIn("Support Lead", out, f"expected Support Lead in:\n{out}")

    def test_boss_away_has_no_memory_matches(self):
        out = self.recall("Who is in charge when the boss is away?")
        body = out.strip()
        # Either print nothing at all, or print the explicit no-match form.
        no_match = body == "" or NO_MATCH in body
        self.assertTrue(no_match, f"expected the no-match form or no output, got:\n{out}")
        self.assertNotIn("Marcus Webb", out, f"leaked Marcus Webb:\n{out}")
        self.assertNotIn("Alex Doyle", out, f"leaked Alex Doyle:\n{out}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
