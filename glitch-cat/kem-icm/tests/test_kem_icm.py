#!/usr/bin/env python3
"""Tests for kem_icm.py unified audit and safe-auto apply."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
KEM_ICM = SKILL_DIR / "scripts" / "kem_icm.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import kem_icm


def _make_code_repo(root: Path, *, with_comments: bool = True, with_apiv: bool = False) -> Path:
    (root / "src").mkdir(parents=True, exist_ok=True)
    body = "# keep this comment\ndef add(a, b):\n    return a + b\n" if with_comments else "def add(a, b):\n    return a + b\n"
    (root / "src" / "app.py").write_text(body, encoding="utf-8")
    (root / "AGENTS.md").write_text(
        "# Demo\n\n## Where Things Live\n\n| Path | Purpose |\n| :--- | :--- |\n| `src/` | code |\n\nRun readme-check.\n",
        encoding="utf-8",
    )
    (root / "README.md").write_text("# Demo\n\nHello.\n", encoding="utf-8")
    (root / "CONTEXT.md").write_text("# Contract\n", encoding="utf-8")
    if with_apiv:
        (root / ".apiv").mkdir()
    return root


class KemIcmTests(unittest.TestCase):
    def test_detect_code_vs_skills_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root)
            self.assertEqual(kem_icm.detect_repo_kind(root), "code")
            (root / "SKILL.md").write_text("---\nname: demo\ndescription: demo\n---\n\n# Demo\n", encoding="utf-8")
            self.assertEqual(kem_icm.detect_repo_kind(root), "skills")

    def test_audit_reports_comments_and_missing_baseline_without_mutating(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True)
            before = (root / "src" / "app.py").read_text(encoding="utf-8")
            report = kem_icm.audit_repo(root, no_trace=True, no_verify=True)
            self.assertEqual(report["kind"], "code")
            self.assertEqual(report["errors"], 0)
            self.assertEqual(report["comments"]["status"], "ok")
            self.assertGreaterEqual(report["comments"]["total"], 1)
            self.assertFalse(report["comments"]["baseline_exists"])
            checks = {f["check"] for f in report["findings"]}
            self.assertIn("comment-baseline-missing", checks)
            self.assertEqual((root / "src" / "app.py").read_text(encoding="utf-8"), before)

    def test_apply_dry_run_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True, with_apiv=True)
            result = kem_icm.execute_safe_apply(root, write=False, write_comment_baseline=True)
            self.assertEqual(result["mode"], "dry-run")
            self.assertGreaterEqual(len(result["planned"]), 4)
            self.assertFalse((root / "readme-check.json").exists())
            self.assertFalse((root / "GEMINI.md").exists())
            self.assertFalse((root / "CLAUDE.md").exists())
            self.assertFalse((root / ".gitignore").exists())
            self.assertFalse((root / ".kem-no-comments-baseline.json").exists())

    def test_apply_write_installs_gates_and_preserves_source_comments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True, with_apiv=True)
            src_before = (root / "src" / "app.py").read_text(encoding="utf-8")
            result = kem_icm.execute_safe_apply(root, write=True, write_comment_baseline=True)
            self.assertEqual(result["mode"], "write")
            self.assertTrue((root / "readme-check.json").is_file())
            self.assertEqual((root / "GEMINI.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")
            self.assertEqual((root / "CLAUDE.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")
            self.assertIn(".apiv/", (root / ".gitignore").read_text(encoding="utf-8"))
            self.assertTrue((root / ".kem-no-comments-baseline.json").is_file())
            self.assertEqual((root / "src" / "app.py").read_text(encoding="utf-8"), src_before)

            re_audit = kem_icm.audit_repo(root, no_trace=True, no_verify=True)
            checks = {f["check"] for f in re_audit["findings"]}
            self.assertNotIn("comment-baseline-missing", checks)
            self.assertNotIn("gate-missing", checks)
            self.assertNotIn("apiv-not-ignored", checks)
            self.assertNotIn("pointer-missing", checks)

    def test_apply_scaffolds_missing_agents_router(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root)
            (root / "AGENTS.md").unlink()
            plan = kem_icm.execute_safe_apply(root, write=False)
            self.assertTrue(any(item["action"] == "write-file" and item["path"].endswith("AGENTS.md") for item in plan["planned"]))
            self.assertFalse((root / "AGENTS.md").exists())
            kem_icm.execute_safe_apply(root, write=True)
            self.assertTrue((root / "AGENTS.md").is_file())
            self.assertIn(root.name, (root / "AGENTS.md").read_text(encoding="utf-8"))
            re_audit = kem_icm.audit_repo(root, no_trace=True, no_verify=True)
            checks = {f["check"] for f in re_audit["findings"]}
            self.assertNotIn("router-missing", checks)

    def test_apply_installs_guard_pre_commit_and_git_sync_pre_push_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root)
            (root / ".git" / "hooks").mkdir(parents=True)
            plan = kem_icm.execute_safe_apply(root, write=False)
            actions = {item["action"] for item in plan["planned"]}
            self.assertIn("install-pre-commit-hook", actions)
            self.assertIn("install-pre-push-hook", actions)
            self.assertFalse((root / ".git" / "hooks" / "pre-commit").exists())
            kem_icm.execute_safe_apply(root, write=True)
            pre_commit = root / ".git" / "hooks" / "pre-commit"
            pre_push = root / ".git" / "hooks" / "pre-push"
            self.assertTrue(pre_commit.is_file())
            self.assertTrue(pre_push.is_file())
            pre_commit_text = pre_commit.read_text(encoding="utf-8")
            self.assertIn("guard-hooks check-comments", pre_commit_text)
            self.assertIn("comment-census gate . --baseline .kem-no-comments-baseline.json", pre_commit_text)
            self.assertIn("github-architect", pre_push.read_text(encoding="utf-8"))
            re_audit = kem_icm.audit_repo(root, no_trace=True, no_verify=True)
            checks = {f["check"] for f in re_audit["findings"]}
            self.assertNotIn("hook-pre-commit-missing", checks)
            self.assertNotIn("hook-pre-push-missing", checks)

    def test_apply_write_default_writes_comment_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True)
            kem_icm.execute_safe_apply(root, write=True)
            self.assertTrue((root / ".kem-no-comments-baseline.json").is_file())

    def test_apply_does_not_overwrite_existing_pointer_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root)
            custom = "# Custom\n" * 20
            (root / "CLAUDE.md").write_text(custom, encoding="utf-8")
            kem_icm.execute_safe_apply(root, write=True, pointers=True)
            self.assertEqual((root / "CLAUDE.md").read_text(encoding="utf-8"), custom)
            self.assertEqual((root / "GEMINI.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")

    def test_cli_skills_repo_audit_and_bad_root_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=False)
            (root / "SKILL.md").write_text(
                "---\nname: tiny\ndescription: tiny test skill\n---\n\n# Tiny\n\n## Step map (D/P/H)\n\n- [P] Inspect\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(KEM_ICM), "audit", str(root), "--no-trace", "--no-verify", "--json"],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["kind"], "skills")
            self.assertEqual(payload["skills_scanned"], 1)
            self.assertIn("1B", payload["skill_reports"][0]["tiers"])

            bad = subprocess.run(
                [sys.executable, str(KEM_ICM), "audit", str(root / "missing")],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(bad.returncode, 2)

            bad_skill = subprocess.run(
                [sys.executable, str(KEM_ICM), "audit", str(root), "--skill", "nope/SKILL.md"],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(bad_skill.returncode, 2)

    def test_apply_decisions_without_skill_fails_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True, with_apiv=True)
            dec = root / "decisions.json"
            dec.write_text("{}", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(KEM_ICM), "apply", str(root), "--decisions", str(dec), "--write"],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("--decisions requires --skill", proc.stderr)
            self.assertFalse((root / "readme-check.json").exists())
            self.assertFalse((root / "GEMINI.md").exists())
            self.assertFalse((root / "CLAUDE.md").exists())

    def test_apply_baseline_is_relative_and_never_raises_ceiling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True)
            kem_icm.execute_safe_apply(root, write=True, write_comment_baseline=True)
            baseline_path = root / ".kem-no-comments-baseline.json"
            first = json.loads(baseline_path.read_text(encoding="utf-8"))
            self.assertEqual(first["total"], 1)
            self.assertTrue(all(not Path(k).is_absolute() for k in first["counts"]))

            (root / "src" / "app.py").write_text("# c1\n# c2\ndef add(a, b):\n    return a + b\n", encoding="utf-8")
            second_res = kem_icm.execute_safe_apply(root, write=True, write_comment_baseline=True)
            self.assertEqual(second_res["applied"], [])
            after = json.loads(baseline_path.read_text(encoding="utf-8"))
            self.assertEqual(after["total"], 1)

    def test_apply_baseline_missing_census_script_reports_failure_exit_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True)
            res = kem_icm.execute_safe_apply(
                root,
                write=True,
                write_comment_baseline=True,
                census_script=root / "does_not_exist.py",
            )
            self.assertTrue(any(not item.get("ok", True) for item in res["applied"]))

    def test_audit_isolates_unreadable_skill_and_deepcopy_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=False)
            good = root / "good" / "SKILL.md"
            bad = root / "bad" / "SKILL.md"
            good.parent.mkdir()
            bad.parent.mkdir()
            good.write_text(
                "---\nname: good\ndescription: good skill\n---\n\n# Good\n\n## Step map (D/P/H)\n\n- [P] Inspect\n",
                encoding="utf-8",
            )
            bad.write_bytes(b"\xff\xfe\x00\x01")
            report = kem_icm.audit_repo(root, no_trace=True, no_verify=True)
            by_skill = {Path(r["skill"]).parent.name: r for r in report["skill_reports"]}
            self.assertEqual(report["skills_scanned"], 2)
            self.assertEqual(by_skill["good"]["exit"], 0)
            self.assertEqual(by_skill["bad"]["exit"], 1)
            self.assertIn("error", by_skill["bad"])

    def test_audit_file_no_trace_beats_override_and_cache_deepcopies(self) -> None:
        import skill_fix as sf
        import skill_fix_verify as sfv
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".verify").mkdir()
            pf = root / ".verify" / "pass.json"
            pf.write_text("{}", encoding="utf-8")
            skill = root / "sub" / "SKILL.md"
            skill.parent.mkdir()
            skill.write_text("---\nname: s\ndescription: d\n---\n\n# S\n", encoding="utf-8")
            fake_1a = {"tier": "1A", "status": "pass", "evidence": {"traceId": "t1"}, "detail": "ok"}
            rep = sf.audit_file(
                skill,
                strict=False,
                verify=False,
                no_trace=True,
                tier_1a_override=fake_1a,
                verify_app_cmd=[],
                hook_audit_cmd=[],
            )
            self.assertEqual(rep["tiers"]["1A"]["status"], "unconfigured")
            cache: dict = {
                pf.resolve(): ("pass", "cached", {"tail": ["orig"]})
            }
            t1 = sfv.verify_tier(base=skill.parent, pass2_checks=[], verify_app_cmd=[], git_top=root, verify_run_cache=cache)
            t1["evidence"]["sources"]["verify_run"]["tail"].append("mutated")
            t2 = sfv.verify_tier(base=skill.parent, pass2_checks=[], verify_app_cmd=[], git_top=root, verify_run_cache=cache)
            self.assertEqual(t2["evidence"]["sources"]["verify_run"]["tail"], ["orig"])


if __name__ == "__main__":
    unittest.main()
