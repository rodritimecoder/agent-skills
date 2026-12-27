"""Tests for scripts/plan_check.py CLI."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "plan_check.py"
H1 = "#"
H2 = "#" * 2
H3 = "#" * 3

CLEAN_PLAN = f"""{H1} Plan: sample-feature

{H2} Goal
Ship the sample feature with minimal churn.

{H2} How it runs
- Slice 1 implements core logic.
- Slice 2 wires the CLI entrypoint.

{H2} Slices
{H3} Slice 1: Core logic
- Files: `src/core.py`, `src/types.py`
- Verify: unit tests pass.

{H3} Slice 2: CLI wiring
- Files: `src/cli.py`
- Verify: smoke test exits 0.

{H2} Progress
- [ ] Slice 1
- [ ] Slice 2

{H2} §7 Plan review
- [x] Fresh-context reviewer approved slice boundaries.
- [x] Closed prior note; nothing pending.
"""


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def write_plan(directory: str, name: str, content: str) -> Path:
    path = Path(directory) / name
    path.write_text(content, encoding="utf-8")
    return path


class PlanCheckCliTests(unittest.TestCase):
    def assert_json_schema(
        self, payload: object, expected_mode: str, expected_count: int
    ) -> list[dict[str, object]]:
        self.assertIsInstance(payload, dict)
        assert isinstance(payload, dict)
        self.assertEqual(payload.get("mode"), expected_mode)
        files = payload.get("files")
        self.assertIsInstance(files, list)
        assert isinstance(files, list)
        self.assertEqual(len(files), expected_count)
        for entry in files:
            self.assertIsInstance(entry, dict)
            self.assertIsInstance(entry.get("path"), str)
            self.assertIsInstance(entry.get("ok"), bool)
            findings = entry.get("findings")
            self.assertIsInstance(findings, list)
            for finding in findings:
                self.assertIsInstance(finding, dict)
                self.assertIsInstance(finding.get("code"), str)
                self.assertIsInstance(finding.get("message"), str)
                line = finding.get("line")
                self.assertTrue(
                    line is None or (isinstance(line, int) and not isinstance(line, bool))
                )
        return files

    def test_clean_valid_plan_observe_and_enforce(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = write_plan(tmp, "clean.md", CLEAN_PLAN)

            obs = run_cli("--json", str(plan))
            self.assertEqual(obs.returncode, 0, obs.stderr)
            obs_files = self.assert_json_schema(json.loads(obs.stdout), "observe", 1)
            self.assertTrue(obs_files[0]["ok"])
            self.assertEqual(obs_files[0]["findings"], [])

            enf = run_cli("--enforce", "--json", str(plan))
            self.assertEqual(enf.returncode, 0, enf.stderr)
            enf_files = self.assert_json_schema(json.loads(enf.stdout), "enforce", 1)
            self.assertTrue(enf_files[0]["ok"])
            self.assertEqual(enf_files[0]["findings"], [])

            enf_mode = run_cli("--mode", "enforce", "--json", str(plan))
            self.assertEqual(enf_mode.returncode, 0, enf_mode.stderr)
            mode_files = self.assert_json_schema(json.loads(enf_mode.stdout), "enforce", 1)
            self.assertTrue(mode_files[0]["ok"])
            self.assertEqual(mode_files[0]["findings"], [])

    def test_missing_sections_observe_warns_and_enforce_fails(self) -> None:
        content = f"""{H1} Plan: missing-sections

{H2} Goal
Check missing required sections.

{H2} Slices
{H3} Slice 1
- Files: `src/a.py`

{H2} §7 Plan review
- [x] Reviewed.
"""
        with tempfile.TemporaryDirectory() as tmp:
            plan = write_plan(tmp, "missing_sections.md", content)

            obs_text = run_cli(str(plan))
            self.assertEqual(obs_text.returncode, 0)
            combined = f"{obs_text.stdout}\n{obs_text.stderr}".lower()
            self.assertTrue("observe" in combined or "would block" in combined, combined)

            obs_json = run_cli("--json", str(plan))
            self.assertEqual(obs_json.returncode, 0)
            obs_files = self.assert_json_schema(json.loads(obs_json.stdout), "observe", 1)
            self.assertFalse(obs_files[0]["ok"])
            codes = {f["code"] for f in obs_files[0]["findings"]}
            self.assertIn("missing_section", codes)

            enf = run_cli("--enforce", "--json", str(plan))
            self.assertEqual(enf.returncode, 1)
            enf_files = self.assert_json_schema(json.loads(enf.stdout), "enforce", 1)
            self.assertFalse(enf_files[0]["ok"])
            enf_codes = {f["code"] for f in enf_files[0]["findings"]}
            self.assertIn("missing_section", enf_codes)

    def test_missing_review_section(self) -> None:
        content = f"""{H1} Plan: no-review

{H2} Goal
Ship feature without review section.

{H2} How it runs
- Slice 1 runs.

{H2} Slices
{H3} Slice 1
- Files: `src/a.py`

{H2} Progress
- [ ] Slice 1
"""
        with tempfile.TemporaryDirectory() as tmp:
            plan = write_plan(tmp, "no_review.md", content)

            obs = run_cli("--json", str(plan))
            self.assertEqual(obs.returncode, 0)
            obs_files = self.assert_json_schema(json.loads(obs.stdout), "observe", 1)
            self.assertFalse(obs_files[0]["ok"])
            self.assertIn("missing_review", {f["code"] for f in obs_files[0]["findings"]})

            enf = run_cli("--mode", "enforce", "--json", str(plan))
            self.assertEqual(enf.returncode, 1)
            enf_files = self.assert_json_schema(json.loads(enf.stdout), "enforce", 1)
            self.assertIn("missing_review", {f["code"] for f in enf_files[0]["findings"]})

    def test_unresolved_review_checkbox(self) -> None:
        content = CLEAN_PLAN.replace(
            "- [x] Fresh-context reviewer approved slice boundaries.",
            "- [ ] Confirm rollback path with reviewer.",
        )
        with tempfile.TemporaryDirectory() as tmp:
            plan = write_plan(tmp, "unresolved_checkbox.md", content)

            obs = run_cli("--json", str(plan))
            self.assertEqual(obs.returncode, 0)
            obs_files = self.assert_json_schema(json.loads(obs.stdout), "observe", 1)
            self.assertFalse(obs_files[0]["ok"])
            self.assertIn("unresolved_review", {f["code"] for f in obs_files[0]["findings"]})

            enf = run_cli("--enforce", "--json", str(plan))
            self.assertEqual(enf.returncode, 1)
            enf_files = self.assert_json_schema(json.loads(enf.stdout), "enforce", 1)
            self.assertIn("unresolved_review", {f["code"] for f in enf_files[0]["findings"]})

    def test_unresolved_review_open_marker(self) -> None:
        content = CLEAN_PLAN.replace(
            "- [x] Closed prior note; nothing pending.",
            "- OPEN: clarify timeout retry policy.",
        )
        with tempfile.TemporaryDirectory() as tmp:
            plan = write_plan(tmp, "unresolved_open.md", content)

            obs = run_cli("--json", str(plan))
            self.assertEqual(obs.returncode, 0)
            obs_files = self.assert_json_schema(json.loads(obs.stdout), "observe", 1)
            self.assertIn("unresolved_review", {f["code"] for f in obs_files[0]["findings"]})

            enf = run_cli("--enforce", "--json", str(plan))
            self.assertEqual(enf.returncode, 1)
            enf_files = self.assert_json_schema(json.loads(enf.stdout), "enforce", 1)
            self.assertIn("unresolved_review", {f["code"] for f in enf_files[0]["findings"]})

    def test_slice_too_broad(self) -> None:
        content = CLEAN_PLAN.replace(
            "- Files: `src/core.py`, `src/types.py`",
            "- Files: `src/a.py`, `src/b.py`, `src/c.py`",
        )
        with tempfile.TemporaryDirectory() as tmp:
            plan = write_plan(tmp, "broad_slice.md", content)

            obs = run_cli("--json", str(plan))
            self.assertEqual(obs.returncode, 0)
            obs_files = self.assert_json_schema(json.loads(obs.stdout), "observe", 1)
            self.assertFalse(obs_files[0]["ok"])
            self.assertIn("slice_too_broad", {f["code"] for f in obs_files[0]["findings"]})

            enf = run_cli("--enforce", "--json", str(plan))
            self.assertEqual(enf.returncode, 1)
            enf_files = self.assert_json_schema(json.loads(enf.stdout), "enforce", 1)
            self.assertIn("slice_too_broad", {f["code"] for f in enf_files[0]["findings"]})

    def test_slice_excludes_tests_and_docs(self) -> None:
        content = CLEAN_PLAN.replace(
            "- Files: `src/core.py`, `src/types.py`",
            "- Files: `src/a.py`, `src/b.py`, `tests/test_a.py`, `src/b.test.ts`, `docs/design.md`",
        )
        with tempfile.TemporaryDirectory() as tmp:
            plan = write_plan(tmp, "excluded_files.md", content)

            enf = run_cli("--enforce", "--json", str(plan))
            self.assertEqual(enf.returncode, 0, enf.stderr)
            files = self.assert_json_schema(json.loads(enf.stdout), "enforce", 1)
            self.assertTrue(files[0]["ok"])
            self.assertEqual(files[0]["findings"], [])

    def test_nonexistent_file_exits_two(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.md"

            obs = run_cli(str(missing))
            self.assertEqual(obs.returncode, 2)

            enf = run_cli("--enforce", str(missing))
            self.assertEqual(enf.returncode, 2)

    def test_json_schema_clean_and_failing(self) -> None:
        failing_content = f"""{H1} Plan: failing

{H2} Goal
Trigger findings.
"""
        with tempfile.TemporaryDirectory() as tmp:
            clean = write_plan(tmp, "clean.md", CLEAN_PLAN)
            failing = write_plan(tmp, "failing.md", failing_content)

            for args, expected_mode, expected_rc in [
                (["--json", str(clean)], "observe", 0),
                (["--enforce", "--json", str(clean)], "enforce", 0),
                (["--json", str(failing)], "observe", 0),
                (["--enforce", "--json", str(failing)], "enforce", 1),
            ]:
                proc = run_cli(*args)
                self.assertEqual(proc.returncode, expected_rc, proc.stderr)
                payload = json.loads(proc.stdout)
                self.assertEqual(set(payload.keys()), {"mode", "files"})
                files = self.assert_json_schema(payload, expected_mode, 1)
                self.assertEqual(set(files[0].keys()), {"path", "ok", "findings"})
                for finding in files[0]["findings"]:
                    self.assertEqual(set(finding.keys()), {"code", "message", "line"})

    def test_multiple_files_reported_separately(self) -> None:
        broad_content = CLEAN_PLAN.replace(
            "- Files: `src/core.py`, `src/types.py`",
            "- Files: `src/a.py`, `src/b.py`, `src/c.py`",
        )
        with tempfile.TemporaryDirectory() as tmp:
            clean = write_plan(tmp, "clean.md", CLEAN_PLAN)
            broad = write_plan(tmp, "broad.md", broad_content)

            obs = run_cli("--json", str(clean), str(broad))
            self.assertEqual(obs.returncode, 0)
            obs_files = self.assert_json_schema(json.loads(obs.stdout), "observe", 2)
            by_name = {Path(str(f["path"])).name: f for f in obs_files}
            self.assertEqual(set(by_name.keys()), {"clean.md", "broad.md"})
            self.assertTrue(by_name["clean.md"]["ok"])
            self.assertEqual(by_name["clean.md"]["findings"], [])
            self.assertFalse(by_name["broad.md"]["ok"])
            self.assertIn(
                "slice_too_broad", {item["code"] for item in by_name["broad.md"]["findings"]}
            )

            enf = run_cli("--enforce", "--json", str(clean), str(broad))
            self.assertEqual(enf.returncode, 1)
            enf_files = self.assert_json_schema(json.loads(enf.stdout), "enforce", 2)
            enf_by_name = {Path(str(f["path"])).name: f for f in enf_files}
            self.assertTrue(enf_by_name["clean.md"]["ok"])
            self.assertFalse(enf_by_name["broad.md"]["ok"])

    def test_parallel_overlap_missing_bar_missing_proof_and_strict(self) -> None:
        good_parallel = f"""{H1} demo

{H2} Goal
Ship parallel slices.

{H2} How it runs
Parallel disjoint slices.

{H2} Slices
- [ ] 1. src/a.py — feat A | `pytest tests/test_a.py` (parallel: yes — disjoint)
- [ ] 2. src/b.py — feat B | `pytest tests/test_b.py` (parallel: yes — disjoint)

{H2} Proof (mutations)
- Flip return in src/a.py -> must fail tests/test_a.py

{H2} Progress
- planned

{H2} Review
- Approved; no open items.
"""
        bad_parallel = f"""{H1} demo

{H2} Goal
Ship.

{H2} How it runs
Parallel.

{H2} Slices
- [ ] 1. src/a.py, src/shared.py — feat A | pytest tests/test_a.py (parallel: yes)
- [ ] 2. src/b.py, src/shared.py — feat B (parallel: yes)

{H2} Proof
- TBD

{H2} Progress
- planned

{H2} Review
- No open issues.
"""
        table_parallel = f"""{H2} Goal
ok
{H2} How it runs
ok
{H2} Slices
| Slice | Files | Bar | Parallel |
| --- | --- | --- | --- |
| 1 | src/a.py, tests/test_shared.py | `pytest a` | yes |
| 2 | src/b.py, tests/test_shared.py | | yes |
{H2} Proof
- break a -> fail a
{H2} Progress
ok
{H2} Review
- No open issues.
"""
        with tempfile.TemporaryDirectory() as tmp:
            good = write_plan(tmp, "good.md", good_parallel)
            bad = write_plan(tmp, "bad.md", bad_parallel)
            table = write_plan(tmp, "table.md", table_parallel)
            serial = write_plan(tmp, "serial.md", CLEAN_PLAN)

            ok = run_cli("--enforce", "--strict", "--json", str(good))
            self.assertEqual(ok.returncode, 0, ok.stderr)

            bad_res = run_cli("--enforce", "--json", str(bad))
            self.assertEqual(bad_res.returncode, 1)
            bad_codes = {f["code"] for f in json.loads(bad_res.stdout)["files"][0]["findings"]}
            self.assertIn("parallel_file_overlap", bad_codes)
            self.assertIn("missing_bar", bad_codes)
            self.assertIn("missing_proof", bad_codes)

            table_res = run_cli("--enforce", "--json", str(table))
            self.assertEqual(table_res.returncode, 1)
            table_codes = {f["code"] for f in json.loads(table_res.stdout)["files"][0]["findings"]}
            self.assertIn("parallel_file_overlap", table_codes)
            self.assertIn("missing_bar", table_codes)

            serial_strict = run_cli("--enforce", "--strict", "--json", str(serial))
            self.assertEqual(serial_strict.returncode, 1)
            strict_codes = {
                f["code"] for f in json.loads(serial_strict.stdout)["files"][0]["findings"]
            }
            self.assertIn("missing_bar", strict_codes)
            self.assertIn("missing_proof", strict_codes)


if __name__ == "__main__":
    unittest.main()
