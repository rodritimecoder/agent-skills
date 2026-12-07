"""Control probes for the /kem-mode citation gate (mode_cite.py).

Run: python3 glitch-cat/kem-mode/tests/test_mode_cite.py -v

The passing cases are the contract; the failing cases are the gate. Plain
unittest — pytest is not installed in this environment — driven through
subprocess so the exit codes themselves are what is asserted.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / "scripts" / "mode_cite.py"
PRINCIPLES = SKILL_DIR / "principles"

# A real slug so a failure is attributable to the case, not to the slug.
SLUG = "code-decides" if (PRINCIPLES / "code-decides.md").exists() else sorted(
    path.stem for path in PRINCIPLES.glob("*.md") if path.stem.lower() != "index"
)[0]

# The typo from the plan's negative control: one letter changed.
UNKNOWN_SLUG = "code-desides"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


class ModeCiteTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def artifact(self, text: str, name: str = "artifact.md") -> Path:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    # --- the gate must pass real citations -------------------------------

    def test_valid_citation_passes(self) -> None:
        path = self.artifact(f"# Plan\n\nprinciple: {SLUG} — changed: made the gate executable\n")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK", result.stdout)

    def test_ascii_dash_separator_passes(self) -> None:
        path = self.artifact(f"principle: {SLUG} -- changed: rejected placeholder decisions\n")
        self.assertEqual(run("check", str(path)).returncode, 0)

    def test_citation_inside_fenced_block_counts(self) -> None:
        text = f"```\nprinciple: {SLUG} — changed: line scan only\n```\n"
        path = self.artifact(text)
        self.assertEqual(run("check", str(path)).returncode, 0)

    def test_require_two_with_two_citations_passes(self) -> None:
        text = (
            f"principle: {SLUG} — changed: first decision\n"
            f"principle: {SLUG} — changed: second decision\n"
        )
        path = self.artifact(text)
        self.assertEqual(run("check", str(path), "--require", "2").returncode, 0)

    def test_retired_slug_still_resolves(self) -> None:
        retired = "a-gate-is-code-that-can-fail"
        path = self.artifact(
            f"principle: {retired} — changed: archived plan from before the rename\n"
        )
        result = run("check", str(path), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["citations"][0]["slug"], "gates-can-fail")
        self.assertEqual(payload["citations"][0]["cited_as"], retired)
        self.assertIn("deprecated", result.stderr)

    def test_alias_map_points_at_live_principles(self) -> None:
        sys.path.insert(0, str(SKILL_DIR / "scripts"))
        import mode_cite

        live = mode_cite.valid_slugs()
        self.assertTrue(live, "no live principles found")
        for retired, canonical in mode_cite.ALIASES.items():
            with self.subTest(retired=retired):
                self.assertIn(canonical, live, f"alias target '{canonical}' is not a live principle")
                self.assertNotIn(
                    retired,
                    live,
                    f"alias '{retired}' shadows a live principle; drop the alias",
                )

    # --- the gate must fail every bad shape ------------------------------

    def test_unknown_slug_fails(self) -> None:
        path = self.artifact(f"principle: {UNKNOWN_SLUG} — changed: guessed the slug\n")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown principle slug", result.stderr)
        self.assertIn(UNKNOWN_SLUG, result.stderr)

    def test_missing_changed_clause_fails(self) -> None:
        path = self.artifact(f"principle: {SLUG} — the gate is real\n")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("malformed citation", result.stderr)

    def test_missing_separator_fails(self) -> None:
        # A bare "principle: x changed: y" must never count.
        path = self.artifact(f"principle: {SLUG} changed: flipped the gate\n")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("malformed citation", result.stderr)

    def test_placeholder_changed_value_fails(self) -> None:
        for placeholder in ("tbd", "TODO", "none", "N/A"):
            with self.subTest(placeholder=placeholder):
                path = self.artifact(f"principle: {SLUG} — changed: {placeholder}\n")
                result = run("check", str(path))
                self.assertEqual(result.returncode, 1, placeholder)
                self.assertIn("placeholder", result.stderr)

    def test_require_two_with_one_citation_fails(self) -> None:
        path = self.artifact(f"principle: {SLUG} — changed: only one citation here\n")
        result = run("check", str(path), "--require", "2")
        self.assertEqual(result.returncode, 1)
        self.assertIn("need at least 2", result.stderr)

    def test_empty_file_fails(self) -> None:
        path = self.artifact("")
        result = run("check", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("need at least 1", result.stderr)

    def test_file_without_citation_fails_by_default(self) -> None:
        path = self.artifact("# Plan\n\nWe will be careful and think about it.\n")
        self.assertEqual(run("check", str(path)).returncode, 1)

    # --- report contracts -------------------------------------------------

    def test_json_ok_contract(self) -> None:
        path = self.artifact(f"principle: {SLUG} — changed: the gate decides\n")
        result = run("check", str(path), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["ok"], True)
        self.assertEqual(len(payload["citations"]), 1)
        self.assertEqual(payload["citations"][0]["slug"], SLUG)
        self.assertEqual(payload["errors"], [])

    def test_json_failure_contract(self) -> None:
        path = self.artifact(f"principle: {UNKNOWN_SLUG} — changed: guessed the slug\n")
        result = run("check", str(path), "--json")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["ok"], False)
        self.assertTrue(payload["errors"])

    # --- exit code 2 is usage, not a verdict -----------------------------

    def test_usage_error_without_subcommand(self) -> None:
        self.assertEqual(run().returncode, 2)

    def test_usage_error_for_missing_file(self) -> None:
        self.assertEqual(run("check", str(self.tmp / "does-not-exist.md")).returncode, 2)

    def test_negative_require_is_usage_error(self) -> None:
        path = self.artifact(f"principle: {SLUG} — changed: anything\n")
        self.assertEqual(run("check", str(path), "--require", "-1").returncode, 2)

    # --- the built-in control probe --------------------------------------

    def test_self_test_reports_every_case(self) -> None:
        result = run("--self-test")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # A case "passes" when it behaved as expected, including the failing cases.
        for case in (
            "valid-em-dash",
            "unknown-slug",
            "missing-changed",
            "missing-separator",
            "require-two-with-one",
        ):
            self.assertIn(f"PASS {case}", result.stdout)
        self.assertNotIn("FAIL ", result.stdout)
        self.assertIn("cases passed", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
