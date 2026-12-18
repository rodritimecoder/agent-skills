#!/usr/bin/env python3
"""Mechanical gate for the output-meter slice.

Run: python3 glitch-cat/output-meter/tests/test_meter.py

The central control probe (Kem prime law 4: a gate that cannot fail is not a
gate): seeded slop must score > 0 and a clean reply must score exactly 0.
Everything else exercises the advisory loop - marker default-off, creative
exclusion, per-session score write and next-context injection.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(SKILL))

import output_meter as om  # noqa: E402


class ScoringTests(unittest.TestCase):
    def test_control_probe_slop_gt_zero_clean_is_zero(self):
        sloppy = om.lint(om.SLOPPY_SAMPLE)
        clean = om.lint(om.CLEAN_SAMPLE)
        self.assertGreater(sloppy["score"], 0, "seeded slop must be caught")
        self.assertEqual(clean["score"], 0, "clean reply must score exactly 0")
        self.assertEqual(om.probe()["slop_score"], sloppy["score"])
        self.assertEqual(om.probe()["clean_score"], 0)
        self.assertTrue(om.probe()["pass"])

    def test_scores_invariants_not_raw_length(self):
        # A long but clean reply stays at 0; a one-line sloppy reply is caught.
        long_clean = " ".join([om.CLEAN_SAMPLE] * 12)
        self.assertGreater(len(long_clean.split()), 100)
        self.assertEqual(om.lint(long_clean)["score"], 0)
        self.assertGreater(om.lint("This is a robust solution.")["score"], 0)

        # Score is exactly the sum of named invariant hits; length is metadata.
        row = om.lint(om.SLOPPY_SAMPLE)
        self.assertEqual(row["score"], sum(row["violations"].values()))
        self.assertTrue(set(row["violations"]).issubset(set(om.INVARIANTS)))
        self.assertIn("words", row)
        self.assertNotIn("words", row["violations"])
        self.assertNotIn("sentences", row["violations"])

    def test_each_named_invariant_is_measurable(self):
        seeds = {
            "slop_word": "This is robust and comprehensive.",
            "filler_phrase": "Certainly! I hope this helps.",
            "hedge": "I think perhaps this might work.",
            "ing_clause": "It changed, making the build faster.",
            "latin_abbrev": "Two paths exist, e.g. fast and slow.",
            "exclamation_stack": "Ship it!!",
            "trailing_offer": "Let me know if you have any questions.",
        }
        for name, text in seeds.items():
            with self.subTest(invariant=name):
                self.assertIn(name, om.lint(text)["violations"], text)

    def test_probe_cli_is_a_real_gate(self):
        proc = subprocess.run(
            [sys.executable, str(SKILL / "output_meter.py"), "probe"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["pass"])

    def test_score_cli_emits_json(self):
        proc = subprocess.run(
            [sys.executable, str(SKILL / "output_meter.py"),
             "score", "--text", "This is a robust solution."],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertGreater(out["score"], 0)
        self.assertIn("slop_word", out["violations"])


class LoopGateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _marker_on(self):
        (self.root / om.MARKER_DEFAULT).write_text("on\n", encoding="utf-8")

    def test_marker_default_off(self):
        self.assertFalse(om.marker_enabled(self.root))
        self.assertFalse(self.root.joinpath(om.MARKER_DEFAULT).exists())
        self._marker_on()
        self.assertTrue(om.marker_enabled(self.root))

    def test_no_marker_means_no_loop(self):
        res = om.idle("s1", om.SLOPPY_SAMPLE, root=self.root)
        self.assertEqual(res.get("skipped"), "no_marker")
        self.assertIsNone(om.read_session_score("s1", root=self.root))
        self.assertEqual(om.context("s1", root=self.root)["injection"], "")

    def test_idle_writes_per_session_score(self):
        self._marker_on()
        res = om.idle("s1", om.SLOPPY_SAMPLE, root=self.root)
        self.assertGreater(res["score"], 0)
        self.assertTrue(Path(res["written"]).is_file())
        stored = om.read_session_score("s1", root=self.root)
        self.assertEqual(stored["score"], res["score"])
        self.assertEqual(stored["violations"], res["violations"])

    def test_context_injects_violations_next_turn(self):
        self._marker_on()
        om.idle("s2", om.SLOPPY_SAMPLE, root=self.root)
        text = om.context_injection("s2", root=self.root)
        self.assertIn("Output meter advisory", text)
        first_invariant = om.lint(om.SLOPPY_SAMPLE)["top"][0]
        self.assertIn(first_invariant, text)

        om.idle("clean", om.CLEAN_SAMPLE, root=self.root)
        self.assertEqual(om.context_injection("clean", root=self.root), "")

    def test_creative_writing_excluded(self):
        self._marker_on()
        creative = "/home/rodri/src/novel/drafts/chapter.md"
        self.assertTrue(om.is_creative(path=creative))
        res = om.idle("writer", om.SLOPPY_SAMPLE, root=self.root, path=creative)
        self.assertEqual(res.get("skipped"), "creative")
        self.assertIsNone(om.read_session_score("writer", root=self.root))

        (self.root / om.CREATIVE_MARKER).write_text("on\n", encoding="utf-8")
        self.assertTrue(om.is_creative(root=self.root))
        res = om.idle("writer2", om.SLOPPY_SAMPLE, root=self.root)
        self.assertEqual(res.get("skipped"), "creative")

    def test_technical_path_not_excluded(self):
        self.assertFalse(om.is_creative(path="/home/rodri/src/my-agent-skills/glitch-cat/output-meter"))
        self._marker_on()
        res = om.idle("s3", om.SLOPPY_SAMPLE, root=self.root,
                      path="/home/rodri/src/project/tests/test_x.py")
        self.assertNotIn("skipped", res)


class PluginWiringTests(unittest.TestCase):
    def test_plugin_wires_idle_and_context_fail_open(self):
        plugin = SKILL / "opencode-plugin" / "output-meter.js"
        self.assertTrue(plugin.is_file(), "OpenCode plugin must exist")
        src = plugin.read_text(encoding="utf-8")
        self.assertIn("session.idle", src)
        self.assertIn('"context"', src)
        self.assertIn(om.MARKER_DEFAULT, src)
        self.assertIn("output_meter.py", src)
        self.assertIn("spawnSync", src)
        self.assertIn('OUTPUT_METER === "0"', src)  # kill switch

    def test_environment_marker_override(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            os.environ[om.MARKER_NAME] = ".custom-marker"
            try:
                self.assertFalse(om.marker_enabled(root))
                (root / ".custom-marker").write_text("on", encoding="utf-8")
                self.assertTrue(om.marker_enabled(root))
            finally:
                os.environ.pop(om.MARKER_NAME, None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
