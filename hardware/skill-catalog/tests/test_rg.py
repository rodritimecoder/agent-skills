"""Tests for the ripgrep retrieval core (slice 2).

stdlib unittest only. No network, no model. Uses the real rg binary at
rg_retrieve.RG_BIN for end-to-end retrieval, and mocks subprocess.run to
assert the exact argv contract.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Locate the scripts dir so `python3 hardware/skill-catalog/tests/test_rg.py`
# works from the repo root (and under unittest discovery).
SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import rg_retrieve  # type: ignore


def _catalog_entries():
    return [
        {"name": "vulkan-render", "description": "render with --vulkan backend", "path": "hardware/vulkan-render"},
        {"name": "vulkan-notes", "description": "vulkan support notes", "path": "hardware/vulkan-notes"},
        {"name": "git-commit", "description": "git commit and branch hygiene", "path": "glitch-cat/git-commit"},
        {"name": "commit-tools", "description": "commit helpers only", "path": "glitch-cat/commit-tools"},
        {"name": "pdf-search", "description": "FTS5 full-text search over PDFs", "path": "multimodal/pdf-search"},
        {"name": "guard-hooks", "description": "guard destructive rm -rf commands", "path": "glitch-cat/guard-hooks"},
    ]


class RgRetrieveTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.catalog = Path(self._tmp.name) / "skills.jsonl"
        lines = [json.dumps(e) for e in _catalog_entries()]
        self.catalog.write_text("\n".join(lines) + "\n")

    def _search(self, terms, top_k=5):
        if not Path(rg_retrieve.RG_BIN).is_file():
            self.skipTest(f"rg binary missing: {rg_retrieve.RG_BIN}")
        return rg_retrieve.search(terms, self.catalog, top_k=top_k)

    def test_exact_flag_matching(self):
        # "--vulkan" must hit only the entry with the literal flag, not the
        # bare "vulkan" entry.
        results = self._search(["--vulkan"])
        self.assertEqual([r["skill"] for r in results], ["vulkan-render"])
        # And the flag token survives extraction intact.
        terms = rg_retrieve.heuristic_term_extract("enable --vulkan")
        self.assertIn("--vulkan", terms)
        self.assertEqual(terms.count("--vulkan"), 1)

    def test_multi_term_scoring_ordering(self):
        # git-commit matches both "git" and "commit" (score 2); commit-tools
        # matches only "commit" (score 1). Higher score ranks first.
        results = self._search(["git", "commit"])
        self.assertEqual(results[0]["skill"], "git-commit")
        self.assertEqual(results[0]["score"], 2)
        self.assertEqual(results[0]["matches"], ["git", "commit"])
        self.assertIn("commit-tools", [r["skill"] for r in results])
        scores = [r["score"] for r in results]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_case_insensitive(self):
        results = self._search(["GIT"])
        self.assertIn("git-commit", [r["skill"] for r in results])

    def test_no_match_abstain(self):
        self.assertEqual(self._search(["zzzznothing"]), [])
        # Empty terms are also an abstain signal.
        self.assertEqual(self._search([]), [])

    def test_stopword_dropping(self):
        terms = rg_retrieve.heuristic_term_extract("how do I use git to commit")
        self.assertEqual(terms, ["git", "commit"])
        # Punctuation-bearing tokens are preserved, not mangled or dropped.
        self.assertEqual(
            rg_retrieve.heuristic_term_extract("use FTS5 with SKILL.md"),
            ["FTS5", "SKILL.md"],
        )
        self.assertEqual(
            rg_retrieve.heuristic_term_extract("guard rm -rf"),
            ["guard", "rm", "-rf"],
        )

    def test_rg_argv_absolute_path(self):
        fake = mock.Mock()
        fake.returncode = 0
        fake.stdout = ""
        fake.stderr = ""
        with mock.patch.object(rg_retrieve.subprocess, "run", return_value=fake) as run:
            rg_retrieve.search(["git"], self.catalog)

        self.assertEqual(run.call_count, 1)
        argv = run.call_args[0][0]
        self.assertIsInstance(argv, list)  # argv list, never shell=True string
        self.assertEqual(argv[0], rg_retrieve.RG_BIN)
        self.assertTrue(argv[0].startswith("/"))  # absolute binary path
        self.assertIn("--", argv)
        self.assertIn(str(self.catalog), argv)
        self.assertIn("-i", argv)
        self.assertIn("-F", argv)

    def test_score_entry_is_pure(self):
        entry = {"name": "git-commit", "description": "git commit and branch hygiene"}
        score, positions = rg_retrieve.score_entry(entry, ["git", "commit"])
        self.assertEqual(score, 2)
        self.assertEqual(len(positions), 2)
        self.assertEqual(list(positions), sorted(positions))
        # No terms -> zero score, empty positions.
        self.assertEqual(rg_retrieve.score_entry(entry, []), (0, ()))


if __name__ == "__main__":
    unittest.main()
