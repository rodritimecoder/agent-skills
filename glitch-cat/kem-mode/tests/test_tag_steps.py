"""Control probes for the D/P/H step-tagging gate (tag_steps.py).

Run: python3 -m unittest discover -s glitch-cat/kem-mode/tests -p 'test_tag_steps.py' -v

The passing cases are the contract; the failing cases are the gate. Plain
unittest driven through subprocess so the exit codes themselves are asserted,
mirroring test_mode_cite.py.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / "scripts" / "tag_steps.py"
REAL_SKILL = SKILL_DIR / "SKILL.md"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


class TagStepsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        scripts = self.tmp / "scripts"
        scripts.mkdir()
        (scripts / "tool.py").write_text("# dummy script\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def artifact(self, text: str, name: str = "SKILL.md") -> Path:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_clean_pass_with_real_script(self) -> None:
        path = self.artifact(
            "## Steps\n\n- [D] Run the checker via `scripts/tool.py`\n- [P] Ask the model\n"
        )
        result = run("check", str(path))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK", result.stdout)

    def test_markdown_link_d_step_passes(self) -> None:
        path = self.artifact(
            "## Steps\n\n- [D] Run [the tool](scripts/tool.py) now\n- [P] Ask the model\n"
        )
        result = run("check", str(path))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_bold_code_d_step_passes(self) -> None:
        path = self.artifact(
            "## Steps\n\n- [D] Run **`scripts/tool.py`** now\n- [P] Ask the model\n"
        )
        result = run("check", str(path))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_transcripts_dir_is_not_a_script_token(self) -> None:
        path = self.artifact(
            "## Steps\n\n- [D] Zoom downloads transcripts/keyframes only\n"
        )
        result = run("check", str(path))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)

    def test_p_without_script_passes(self) -> None:
        path = self.artifact("## Steps\n\n- [P] Ask the model to draft the mapping\n")
        self.assertEqual(run("check", str(path)).returncode, 0)

    def test_h_without_script_passes(self) -> None:
        path = self.artifact("## Steps\n\n- [H] Operator approves the plan\n")
        self.assertEqual(run("check", str(path)).returncode, 0)

    def test_out_of_scope_untagged_passes_by_default(self) -> None:
        path = self.artifact("## Other\n\n- Untagged prose item\n")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_real_kem_mode_skill_passes_check(self) -> None:
        result = run("check", str(REAL_SKILL))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_parent_relative_script_token_preserved(self) -> None:
        sys.path.insert(0, str(SKILL_DIR / "scripts"))
        import tag_steps as ts

        sibling = self.tmp / "sibling" / "scripts"
        sibling.mkdir(parents=True)
        (sibling / "helper.py").write_text("pass\n", encoding="utf-8")
        child = self.tmp / "child"
        child.mkdir()
        line = "Run `python3 ../sibling/scripts/helper.py audit`."
        tokens = ts.script_tokens(line)
        self.assertIn("../sibling/scripts/helper.py", tokens)
        self.assertTrue(ts.resolves_anywhere("../sibling/scripts/helper.py", child))
        self.assertFalse(ts.resolves_anywhere("../sibling/scripts/missing.py", child))
        payload_result = run("check", str(REAL_SKILL), "--json")
        self.assertEqual(payload_result.returncode, 0, payload_result.stderr)
        payload = json.loads(payload_result.stdout)
        self.assertTrue(payload["ok"], payload["errors"])
        self.assertGreater(len(payload["steps"]), 0)

    def test_fenced_untagged_step_is_excluded(self) -> None:
        path = self.artifact("## Steps\n\n- [P] Real step\n\n```\n- Untagged in fence\n```\n")
        self.assertEqual(run("check", str(path)).returncode, 0)

    def test_untagged_in_scope_fails(self) -> None:
        path = self.artifact("## Steps\n\n- Draft the mapping\n")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("no [D]/[P]/[H] tag", result.stderr)

    def test_d_without_script_fails(self) -> None:
        path = self.artifact("## Steps\n\n- [D] Run the checker carefully\n")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("no script token", result.stderr)

    def test_d_with_missing_script_fails(self) -> None:
        path = self.artifact("## Steps\n\n- [D] Run `scripts/missing.py`\n")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not resolve", result.stderr)
        self.assertIn("scripts/missing.py", result.stderr)

    def test_bad_tag_fails(self) -> None:
        path = self.artifact("## Steps\n\n- [X] Mystery step\n")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown bracket tag", result.stderr)
        self.assertIn("[X]", result.stderr)

    def test_out_of_scope_untagged_fails_strict(self) -> None:
        path = self.artifact("## Other\n\n- Untagged prose item\n")
        result = run("check", str(path), "--strict")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no [D]/[P]/[H] tag", result.stderr)

    def test_multiple_tags_fail(self) -> None:
        path = self.artifact("## Steps\n\n- [D] [P] Run `scripts/tool.py`\n")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("multiple tags", result.stderr)

    def test_suggest_lists_exactly_the_untagged(self) -> None:
        path = self.artifact(
            "## Steps\n"
            "- [P] Tagged step\n"
            "- Untagged one\n"
            "- Untagged two\n"
            "\n"
            "## Other\n"
            "- Out of scope untagged\n"
        )
        result = run("suggest", str(path), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual([c["line"] for c in payload["candidates"]], [3, 4])
        self.assertEqual(
            [c["text"] for c in payload["candidates"]],
            ["- Untagged one", "- Untagged two"],
        )

        text_result = run("suggest", str(path))
        self.assertEqual(text_result.returncode, 0, text_result.stderr)
        self.assertIn(":3: - Untagged one", text_result.stdout)
        self.assertIn(":4: - Untagged two", text_result.stdout)
        self.assertNotIn("Tagged step", text_result.stdout)
        self.assertNotIn("Out of scope untagged", text_result.stdout)

    def test_suggest_strict_lists_out_of_scope_too(self) -> None:
        path = self.artifact(
            "## Steps\n"
            "- [P] Tagged step\n"
            "- Untagged one\n"
            "\n"
            "## Other\n"
            "- Out of scope untagged\n"
        )
        result = run("suggest", str(path), "--strict", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["strict"])
        self.assertEqual(
            [c["text"] for c in payload["candidates"]],
            ["- Untagged one", "- Out of scope untagged"],
        )

    def test_json_ok_contract(self) -> None:
        path = self.artifact("## Steps\n\n- [P] Ask the model\n")
        result = run("check", str(path), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["ok"], True)
        self.assertEqual(len(payload["steps"]), 1)
        self.assertEqual(payload["steps"][0]["tag"], "P")
        self.assertEqual(payload["steps"][0]["line"], 3)
        self.assertEqual(payload["errors"], [])

    def test_json_failure_contract(self) -> None:
        path = self.artifact("## Steps\n\n- Draft the mapping\n")
        result = run("check", str(path), "--json")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["ok"], False)
        self.assertTrue(payload["errors"])

    def test_usage_error_without_subcommand(self) -> None:
        self.assertEqual(run().returncode, 2)

    def test_usage_error_for_missing_file(self) -> None:
        self.assertEqual(run("check", str(self.tmp / "does-not-exist.md")).returncode, 2)
        self.assertEqual(run("suggest", str(self.tmp / "does-not-exist.md")).returncode, 2)

    def test_self_test_reports_every_case(self) -> None:
        result = run("--self-test")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for case in (
            "valid-d-with-script",
            "valid-p-without-script",
            "untagged-in-scope",
            "d-without-script",
            "d-missing-script",
            "bad-tag",
            "out-of-scope-untagged-strict",
            "suggest-lists-untagged",
        ):
            self.assertIn(f"PASS {case}", result.stdout)
        self.assertNotIn("FAIL ", result.stdout)
        self.assertIn("cases passed", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
