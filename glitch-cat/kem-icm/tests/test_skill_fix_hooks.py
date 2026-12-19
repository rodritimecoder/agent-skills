"""Tests for skill_fix_hooks.py (Tier 3A hooks_tier, candidate_id, validate_prune).

Run: python3 -m unittest discover -s glitch-cat/kem-skill-fix/tests -p 'test_skill_fix_hooks.py' -v

hook_audit is exercised only through a shim script written into a temp
dir; the real hook_audit CLI is never invoked from these tests.
"""

import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / "scripts" / "skill_fix_hooks.py"

_spec = importlib.util.spec_from_file_location("skill_fix_hooks", SCRIPT)
assert _spec is not None and _spec.loader is not None
hooks = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hooks)

SHIM = '''#!/usr/bin/env python3
"""hook_audit shim: argv[1] selects the mode; trailing --root/--json ignored."""
import json
import sys

mode = sys.argv[1] if len(sys.argv) > 1 else "ok"
if mode == "ok":
    print(json.dumps({"root": "shim", "ok": True, "inventory": {}, "conflicts": []}))
    raise SystemExit(0)
if mode == "conflicts":
    print(json.dumps({
        "root": "shim",
        "ok": False,
        "inventory": {},
        "conflicts": [
            {"id": "config-missing", "detail": "no config"},
            {"id": "skill-missing", "detail": "no skill"},
        ],
    }))
    raise SystemExit(1)
if mode == "usage":
    print("usage: hook_audit.py [--root DIR] [--json]", file=sys.stderr)
    raise SystemExit(2)
if mode == "badjson":
    print("not json at all")
    raise SystemExit(0)
raise SystemExit(9)
'''


class HooksTierTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.shim = self.tmp / "hook_audit_shim.py"
        self.shim.write_text(SHIM, encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def tier(self, mode: str) -> dict:
        return hooks.hooks_tier(
            guard_root=self.tmp,
            hook_audit_cmd=[sys.executable, str(self.shim), mode],
        )

    def test_exit0_passes(self) -> None:
        result = self.tier("ok")
        self.assertEqual(result["tier"], "3A")
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["evidence"]["ok"], True)
        self.assertEqual(result["evidence"]["conflicts"], 0)

    def test_exit1_fails_with_conflict_evidence(self) -> None:
        result = self.tier("conflicts")
        self.assertEqual(result["tier"], "3A")
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["evidence"]["ok"], False)
        self.assertEqual(result["evidence"]["conflicts"], 2)
        self.assertEqual(
            result["evidence"]["conflict_names"],
            ["config-missing", "skill-missing"],
        )

    def test_exit2_fails_as_usage(self) -> None:
        result = self.tier("usage")
        self.assertEqual(result["status"], "fail")
        self.assertIn("usage", result["detail"].lower())
        self.assertEqual(result["evidence"]["ok"], False)

    def test_unparseable_json_is_unconfigured(self) -> None:
        result = self.tier("badjson")
        self.assertEqual(result["status"], "unconfigured")

    def test_missing_command_is_unconfigured(self) -> None:
        result = hooks.hooks_tier(
            guard_root=self.tmp,
            hook_audit_cmd=[str(self.tmp / "no-such-executable")],
        )
        self.assertEqual(result["status"], "unconfigured")


class CandidateIdTest(unittest.TestCase):
    def test_candidate_id_is_sha1_prefix_of_full_text(self) -> None:
        text = "run the deterministic check script now please"
        expected = hashlib.sha1(text.encode()).hexdigest()[:12]
        self.assertEqual(hooks.candidate_id(text), expected)
        self.assertEqual(len(hooks.candidate_id(text)), 12)

    def test_candidate_id_stable_across_tag_stripped_variants(self) -> None:
        variants = [
            "- [D] Run the deterministic check script now please",
            "- Run the deterministic check script now please",
            "- [P] RUN THE DETERMINISTIC CHECK SCRIPT NOW PLEASE!",
            "1. [H] Run the deterministic check script now please",
        ]
        ids = {hooks.candidate_id(hooks.normalize_line(v)) for v in variants}
        self.assertEqual(len(ids), 1, ids)

    def test_normalize_line_matches_duplicate_lines_rules(self) -> None:
        self.assertEqual(
            hooks.normalize_line("- [D] Run `scripts/x.py` NOW!"),
            "run scripts x py now",
        )
        self.assertEqual(
            hooks.normalize_line("12.  Assess the result carefully"),
            "assess the result carefully",
        )


class ValidatePruneTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lines = [
            "---",
            "name: fixture",
            "---",
            "# Fixture",
            "",
            "- [D] Run `scripts/real.py` now please",
            "- Assess the result carefully now",
            "```",
            "- fenced list item must not be prunable",
            "```",
            "1. Numbered step that is long enough to prune",
            "A plain paragraph line that is not a list item",
        ]

    def test_valid_prune_passes(self) -> None:
        prune = {"entries": [
            {"line": 6, "expect": "scripts/real.py", "action": "delete"},
            {"line": 11, "expect": "Numbered step", "action": "delete"},
        ]}
        self.assertEqual(hooks.validate_prune(list(self.lines), prune), [])

    def test_drift_returns_error_and_input_unchanged(self) -> None:
        prune = {"entries": [
            {"line": 7, "expect": "text that has drifted away", "action": "delete"},
        ]}
        lines_before = list(self.lines)
        prune_before = copy.deepcopy(prune)
        errors = hooks.validate_prune(self.lines, prune)
        self.assertEqual(len(errors), 1)
        self.assertIn("drift", errors[0])
        self.assertEqual(self.lines, lines_before)
        self.assertEqual(prune, prune_before)

    def test_non_delete_and_bad_line_types_error(self) -> None:
        prune = {"entries": [
            {"line": 6, "expect": "real.py", "action": "keep"},
            {"line": "6", "expect": "real.py", "action": "delete"},
        ]}
        errors = hooks.validate_prune(list(self.lines), prune)
        self.assertEqual(len(errors), 2)

    def test_non_visible_and_non_list_lines_error(self) -> None:
        prune = {"entries": [
            {"line": 2, "expect": "fixture", "action": "delete"},
            {"line": 9, "expect": "fenced", "action": "delete"},
            {"line": 12, "expect": "paragraph", "action": "delete"},
            {"line": 99, "expect": "nowhere", "action": "delete"},
        ]}
        errors = hooks.validate_prune(list(self.lines), prune)
        self.assertEqual(len(errors), 4)


if __name__ == "__main__":
    unittest.main()
