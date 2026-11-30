#!/usr/bin/env python3
"""
test_models_config.py — the router's dated tier table (config/models.json).

Checks the three things the ageing pass promises:
  1. the JSON loads and carries an `as_of` date,
  2. it pins the same three tiers, model ids and costs as the in-code fallback,
  3. a missing (or unparsable) file still yields three tiers by falling back.

Run: python3 glitch-cat/eval-router/tests/test_models_config.py -v
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
MODELS_PATH = SKILL_DIR / "config" / "models.json"

sys.path.insert(0, str(SKILL_DIR / "scripts"))
import router  # type: ignore  # noqa: E402


class ModelsConfigTest(unittest.TestCase):
    def test_config_file_loads_with_as_of(self):
        self.assertTrue(MODELS_PATH.is_file(), f"missing {MODELS_PATH}")
        data = json.loads(MODELS_PATH.read_text(encoding="utf-8"))
        self.assertIn("as_of", data)
        self.assertRegex(str(data["as_of"]), r"^\d{4}-\d{2}$")
        self.assertIn("tiers", data)

    def test_same_tiers_models_and_costs_as_code_fallback(self):
        data = json.loads(MODELS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(sorted(data["tiers"]), sorted(router.DEFAULT_TIERS))
        self.assertEqual(sorted(data["tiers"]), ["easy", "hard", "moderate"])
        for tier, fallback in router.DEFAULT_TIERS.items():
            entry = data["tiers"][tier]
            self.assertEqual(entry["model"], fallback["model"], tier)
            self.assertEqual(float(entry["cost_input"]), float(fallback["cost_input"]), tier)
            self.assertEqual(float(entry["cost_output"]), float(fallback["cost_output"]), tier)

    def test_load_tier_table_reads_the_file(self):
        table = router.load_tier_table()
        self.assertEqual(sorted(table), ["easy", "hard", "moderate"])
        self.assertEqual(
            table["hard"]["model"], json.loads(MODELS_PATH.read_text(encoding="utf-8"))["tiers"]["hard"]["model"]
        )

    def test_file_values_win_over_fallback(self):
        # Sentinel values prove the file is actually read: they differ from the
        # in-code table, so a load_tier_table() that ignores the file fails here.
        original = router.MODELS_PATH
        with tempfile.TemporaryDirectory() as tmpdir:
            probe = Path(tmpdir) / "models.json"
            probe.write_text(
                json.dumps({"as_of": "2099-01", "tiers": {"sentinel": {"model": "sentinel/model", "cost_input": 1, "cost_output": 2}}}),
                encoding="utf-8",
            )
            router.MODELS_PATH = probe
            try:
                table = router.load_tier_table()
                self.assertEqual(sorted(table), ["sentinel"])
                self.assertEqual(table["sentinel"]["model"], "sentinel/model")
                self.assertEqual(router.load_config()["tiers"]["sentinel"]["model"], "sentinel/model")
            finally:
                router.MODELS_PATH = original

    def test_missing_file_falls_back(self):
        original = router.MODELS_PATH
        with tempfile.TemporaryDirectory() as tmpdir:
            router.MODELS_PATH = Path(tmpdir) / "models.json"
            try:
                table = router.load_tier_table()
                self.assertEqual(sorted(table), ["easy", "hard", "moderate"])
                for tier, fallback in router.DEFAULT_TIERS.items():
                    self.assertEqual(table[tier]["model"], fallback["model"], tier)
                self.assertEqual(router.load_config()["tiers"], table)
            finally:
                router.MODELS_PATH = original

    def test_unparsable_file_falls_back(self):
        original = router.MODELS_PATH
        with tempfile.TemporaryDirectory() as tmpdir:
            broken = Path(tmpdir) / "models.json"
            broken.write_text("{not json", encoding="utf-8")
            router.MODELS_PATH = broken
            try:
                self.assertEqual(sorted(router.load_tier_table()), ["easy", "hard", "moderate"])
            finally:
                router.MODELS_PATH = original

    def test_json_without_tiers_falls_back(self):
        original = router.MODELS_PATH
        with tempfile.TemporaryDirectory() as tmpdir:
            empty = Path(tmpdir) / "models.json"
            empty.write_text(json.dumps({"as_of": "2026-11"}), encoding="utf-8")
            router.MODELS_PATH = empty
            try:
                self.assertEqual(sorted(router.load_tier_table()), ["easy", "hard", "moderate"])
            finally:
                router.MODELS_PATH = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
