#!/usr/bin/env python3
"""Tests for the stale-noun gate in doc_drift_check.py.

Plain unittest (pytest is not installed). Every case builds a throwaway
glitch-cat/*/SKILL.md tree, so the real repo docs are never touched.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import doc_drift_check  # noqa: E402

TITLE = "# Test Skill\n\n"


class StaleNounsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def skill(self, name, body):
        path = self.root / "glitch-cat" / name / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def items(self):
        return {i["name"]: i for i in doc_drift_check.stale_nouns(self.root)}

    def only(self, name="demo"):
        return self.items()[f"stale_nouns:glitch-cat/{name}/SKILL.md"]

    def test_price_without_marker_fails(self):
        self.skill("demo", TITLE + "Frontier inference costs $15/M on the hosted tier.\n")
        entry = self.only()
        self.assertEqual(entry["status"], "FAIL")
        self.assertIn("$15/M", entry["detail"])
        self.assertIn("without an as-of marker", entry["detail"])

    def test_price_with_marker_passes(self):
        self.skill("demo", TITLE
                   + "Currency: model and price references as of 2026-11.\n\n"
                   + "Frontier inference costs $15/M on the hosted tier.\n")
        self.assertEqual(self.only()["status"], "PASS")

    def test_versioned_model_without_marker_fails(self):
        self.skill("demo", TITLE + "Route hard prompts to `claude-3.7-sonnet`.\n")
        entry = self.only()
        self.assertEqual(entry["status"], "FAIL")
        self.assertIn("claude-3.7-sonnet", entry["detail"])
        self.assertIn("without an as-of marker", entry["detail"])

    def test_marker_in_front_matter_passes(self):
        body = ("---\nname: demo\ndescription: >\n  Prices as of 2026-11.\n---\n\n"
                "# Demo\n\nRun Nemotron Ultra for the free tier.\n")
        self.skill("demo", body)
        self.assertEqual(self.only()["status"], "PASS")

    def test_prose_without_versions_passes(self):
        """Product names, ports and file names are not claims."""
        body = TITLE + (
            "Point any coding assistant (Cursor, Claude Code, Cline, OpenCode) at\n"
            "the local endpoint on port 8083 and 8084.\n\n"
            "- Guard file: `harnesses/claude-code.md`\n"
            "- Sibling doc: `glitch-cat/eval-router/SKILL.md`\n"
            "- Judge scores are 0.998 and 0.990; a 0.5B local model missed one pair.\n"
            "- Costs zero tokens when the cache hits.\n"
        )
        self.skill("demo", body)
        entry = self.only()
        self.assertEqual(entry["status"], "PASS", entry["detail"])

    def test_one_item_per_file(self):
        self.skill("old", TITLE + "Serve `opus` on the heavy lane.\n")
        self.skill("new", TITLE + "Currency: model and price references as of 2026-11.\n\n"
                   + "Serve `opus` on the heavy lane.\n")
        items = self.items()
        self.assertEqual(len(items), 2)
        self.assertEqual(items["stale_nouns:glitch-cat/old/SKILL.md"]["status"], "FAIL")
        self.assertEqual(items["stale_nouns:glitch-cat/new/SKILL.md"]["status"], "PASS")

    def test_main_reports_stale_nouns(self):
        checks = doc_drift_check.stale_nouns()
        self.assertTrue(checks)
        self.assertTrue(all(c["name"].startswith("stale_nouns:glitch-cat/")
                            for c in checks))


if __name__ == "__main__":
    unittest.main()
