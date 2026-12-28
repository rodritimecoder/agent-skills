#!/usr/bin/env python3
"""Tests for repo_doctor.py subprocess boundary, hook_3a, and safe-auto apply."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parents[1]
REPO_DOCTOR = SKILL_DIR / "scripts" / "repo_doctor.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import repo_doctor

FORBIDDEN_IMPORTS = {
    "skill_fix",
    "skill_fix_hooks",
    "skill_fix_trace",
    "skill_fix_verify",
    "kem_skill_fix",
}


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


def _add_skill(root: Path, name: str = "demo") -> Path:
    skill = root / name / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text(
        f"---\nname: {name}\ndescription: {name} skill\n---\n\n# {name}\n\n## Step map (D/P/H)\n\n- [P] Inspect\n",
        encoding="utf-8",
    )
    return skill


def _write_fake_skill_fix(path: Path, body: str) -> Path:
    path.write_text("#!/usr/bin/env python3\n" + body, encoding="utf-8")
    return path


class RepoDoctorTests(unittest.TestCase):
    def test_zero_forbidden_skill_fix_imports(self) -> None:
        scripts = sorted((SKILL_DIR / "scripts").glob("*.py"))
        self.assertTrue(scripts)
        for script in scripts:
            tree = ast.parse(script.read_text(encoding="utf-8"), filename=str(script))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".", 1)[0]
                        self.assertNotIn(top, FORBIDDEN_IMPORTS, f"{script}: imports {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".", 1)[0]
                    self.assertNotIn(top, FORBIDDEN_IMPORTS, f"{script}: imports from {node.module}")

    def test_detect_code_vs_skills_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root)
            self.assertEqual(repo_doctor.detect_repo_kind(root), "code")
            _add_skill(root, "alpha")
            self.assertEqual(repo_doctor.detect_repo_kind(root), "skills")

    def test_audit_reports_comments_and_missing_baseline_without_mutating(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True)
            before = (root / "src" / "app.py").read_text(encoding="utf-8")
            report = repo_doctor.audit_repo(root, no_trace=True, no_verify=True)
            self.assertEqual(report["kind"], "code")
            self.assertEqual(report["errors"], 0)
            self.assertEqual(report["comments"]["status"], "ok")
            self.assertGreaterEqual(report["comments"]["total"], 1)
            self.assertFalse(report["comments"]["baseline_exists"])
            self.assertNotIn("skill_fix_status", report)
            checks = {f["check"] for f in report["findings"]}
            self.assertIn("comment-baseline-missing", checks)
            self.assertEqual((root / "src" / "app.py").read_text(encoding="utf-8"), before)

    def test_audit_ghost_router_path_exits_1_via_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=False)
            agents = root / "AGENTS.md"
            agents.write_text(
                agents.read_text(encoding="utf-8").replace(
                    "| `src/` | code |",
                    "| `ghost/` | missing |\n| `src/` | code |",
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(REPO_DOCTOR), "audit", str(root), "--no-trace", "--no-verify", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            payload = json.loads(proc.stdout)
            checks = {f["check"] for f in payload["findings"]}
            self.assertIn("router-path", checks)

    def test_fake_skill_fix_exit_0_mapping_and_argv_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=False)
            skill = _add_skill(root, "alpha")
            argv_log = root / "argv.json"
            fake = _write_fake_skill_fix(
                root / "fake_skill_fix.py",
                (
                    "import json, sys\n"
                    "from pathlib import Path\n"
                    f"Path({str(argv_log)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n"
                    "files = [a for a in sys.argv[2:] if not a.startswith('--')]\n"
                    "tiers = {'1B': {'tier': '1B', 'status': 'pass', 'evidence': {}, 'detail': 'ok'}}\n"
                    "print(json.dumps({'reports': [{'file': f, 'pass1': {'errors': []}, 'tiers': tiers} for f in files]}))\n"
                ),
            )

            rep = repo_doctor.audit_repo(
                root,
                no_trace=False,
                no_verify=False,
                skill_fix_script=fake,
            )
            self.assertEqual(rep["kind"], "skills")
            self.assertEqual(rep["skills_scanned"], 1)
            self.assertEqual(rep["skills_total"], 1)
            self.assertNotIn("skill_fix_status", rep)
            self.assertEqual(
                rep["skill_reports"],
                [
                    {
                        "skill": str(skill.resolve()),
                        "exit": 0,
                        "tiers": {"1B": {"tier": "1B", "status": "pass", "evidence": {}, "detail": "ok"}},
                        "tag_errors": [],
                    }
                ],
            )
            argv = json.loads(argv_log.read_text(encoding="utf-8"))
            self.assertEqual(argv[0], "audit")
            self.assertIn("--json", argv)
            self.assertIn("--no-state", argv)
            self.assertNotIn("--no-trace", argv)
            self.assertNotIn("--no-verify", argv)

            repo_doctor.audit_repo(root, no_trace=True, no_verify=False, skill_fix_script=fake)
            argv_trace = json.loads(argv_log.read_text(encoding="utf-8"))
            self.assertIn("--no-state", argv_trace)
            self.assertIn("--no-trace", argv_trace)
            self.assertNotIn("--no-verify", argv_trace)

            repo_doctor.audit_repo(root, no_trace=False, no_verify=True, skill_fix_script=fake)
            argv_verify = json.loads(argv_log.read_text(encoding="utf-8"))
            self.assertIn("--no-state", argv_verify)
            self.assertNotIn("--no-trace", argv_verify)
            self.assertIn("--no-verify", argv_verify)

    def test_fake_skill_fix_exit_1_error_and_pass1_errors_mapping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=False)
            good = _add_skill(root, "alpha")
            bad_tags = _add_skill(root, "beta")
            bad_err = _add_skill(root, "gamma")
            empty_err = _add_skill(root, "delta")
            fake = _write_fake_skill_fix(
                root / "fake_skill_fix.py",
                (
                    "import json, sys\n"
                    "print(json.dumps({'reports': [\n"
                    f"  {{'file': {str(good.resolve())!r}, 'pass1': {{'errors': []}}, 'tiers': {{'1B': {{'status': 'pass'}}}}}},\n"
                    f"  {{'file': {str(bad_tags.resolve())!r}, 'pass1': {{'errors': ['line 3 missing tag']}}, 'tiers': {{'1B': {{'status': 'fail'}}}}}},\n"
                    f"  {{'file': {str(bad_err.resolve())!r}, 'error': 'utf-8 decode failed'}},\n"
                    f"  {{'file': {str(empty_err.resolve())!r}, 'error': ''}},\n"
                    "]}))\n"
                    "raise SystemExit(1)\n"
                ),
            )
            rep = repo_doctor.audit_repo(root, no_trace=True, no_verify=True, skill_fix_script=fake)
            self.assertNotIn("skill_fix_status", rep)
            self.assertEqual(rep["errors"], 0)
            self.assertEqual(rep["skills_scanned"], 4)
            self.assertEqual(rep["skills_total"], 4)
            by_name = {Path(r["skill"]).parent.name: r for r in rep["skill_reports"]}
            self.assertEqual(by_name["alpha"]["exit"], 0)
            self.assertNotIn("error", by_name["alpha"])
            self.assertEqual(by_name["beta"]["exit"], 1)
            self.assertEqual(by_name["beta"]["tag_errors"], ["line 3 missing tag"])
            self.assertEqual(by_name["gamma"]["exit"], 1)
            self.assertEqual(by_name["gamma"]["error"], "utf-8 decode failed")
            self.assertEqual(by_name["gamma"]["tiers"], {})
            self.assertEqual(by_name["gamma"]["tag_errors"], [])
            self.assertEqual(by_name["delta"]["exit"], 1)
            self.assertEqual(by_name["delta"]["error"], "")

    def test_skill_fix_unavailable_fallbacks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=False)
            _add_skill(root, "alpha")
            _add_skill(root, "beta")

            missing = root / "does_not_exist.py"
            exit2 = _write_fake_skill_fix(
                root / "exit2.py",
                "import sys\nsys.stderr.write('usage error\\n')\nraise SystemExit(2)\n",
            )
            bad_json = _write_fake_skill_fix(
                root / "bad_json.py",
                "print('not json{')\n",
            )
            missing_reports = _write_fake_skill_fix(
                root / "missing_reports.py",
                "import json\nprint(json.dumps({'wrong': []}))\n",
            )
            malformed_item = _write_fake_skill_fix(
                root / "malformed_item.py",
                "import json\nprint(json.dumps({'reports': [{'no_file': 1}]}))\n",
            )

            for label, script in (
                ("missing", missing),
                ("exit2", exit2),
                ("bad_json", bad_json),
                ("missing_reports", missing_reports),
                ("malformed_item", malformed_item),
            ):
                with self.subTest(case=label):
                    rep = repo_doctor.audit_repo(root, no_trace=True, no_verify=True, skill_fix_script=script)
                    self.assertEqual(rep["errors"], 0)
                    self.assertEqual(rep["skill_reports"], [])
                    self.assertEqual(rep["skills_scanned"], 0)
                    self.assertEqual(rep["skills_total"], 2)
                    self.assertEqual(rep["skill_fix_status"], "unconfigured")
                    warn_checks = [(f["check"], f["severity"]) for f in rep["findings"]]
                    self.assertIn(("skill-fix-unavailable", "warn"), warn_checks)

            real_run = subprocess.run

            def fake_run(cmd, *args, **kwargs):
                if any(str(part).endswith("slow_skill_fix.py") for part in cmd):
                    raise subprocess.TimeoutExpired(cmd=cmd, timeout=1)
                return real_run(cmd, *args, **kwargs)

            slow = _write_fake_skill_fix(root / "slow_skill_fix.py", "print('{}')\n")
            with self.subTest(case="timeout"):
                with mock.patch.object(repo_doctor.subprocess, "run", side_effect=fake_run):
                    rep = repo_doctor.audit_repo(root, no_trace=True, no_verify=True, skill_fix_script=slow)
                self.assertEqual(rep["errors"], 0)
                self.assertEqual(rep["skill_reports"], [])
                self.assertEqual(rep["skills_scanned"], 0)
                self.assertEqual(rep["skills_total"], 2)
                self.assertEqual(rep["skill_fix_status"], "unconfigured")
                self.assertIn(("skill-fix-unavailable", "warn"), [(f["check"], f["severity"]) for f in rep["findings"]])

            def fake_oserror(cmd, *args, **kwargs):
                if any(str(part).endswith("oserr_skill_fix.py") for part in cmd):
                    raise OSError("exec format error")
                return real_run(cmd, *args, **kwargs)

            oserr = _write_fake_skill_fix(root / "oserr_skill_fix.py", "print('{}')\n")
            with self.subTest(case="oserror"):
                with mock.patch.object(repo_doctor.subprocess, "run", side_effect=fake_oserror):
                    rep = repo_doctor.audit_repo(root, no_trace=True, no_verify=True, skill_fix_script=oserr)
                self.assertEqual(rep["errors"], 0)
                self.assertEqual(rep["skill_reports"], [])
                self.assertEqual(rep["skills_scanned"], 0)
                self.assertEqual(rep["skills_total"], 2)
                self.assertEqual(rep["skill_fix_status"], "unconfigured")
                self.assertIn(("skill-fix-unavailable", "warn"), [(f["check"], f["severity"]) for f in rep["findings"]])

    def test_max_skills_slices_passed_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=False)
            _add_skill(root, "alpha")
            _add_skill(root, "beta")
            _add_skill(root, "gamma")
            fake = _write_fake_skill_fix(
                root / "fake_skill_fix.py",
                (
                    "import json, sys\n"
                    "files = [a for a in sys.argv[2:] if not a.startswith('--')]\n"
                    "print(json.dumps({'reports': [{'file': f, 'pass1': {'errors': []}, 'tiers': {}} for f in files]}))\n"
                ),
            )
            rep = repo_doctor.audit_repo(root, no_trace=True, no_verify=True, skill_fix_script=fake, max_skills=2)
            self.assertEqual(rep["skills_scanned"], 2)
            self.assertEqual(rep["skills_total"], 3)
            self.assertEqual([Path(r["skill"]).parent.name for r in rep["skill_reports"]], ["alpha", "beta"])

    def test_cli_rejects_removed_skill_and_decisions_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=False)
            for cmd in (
                [sys.executable, str(REPO_DOCTOR), "audit", str(root), "--skill", "SKILL.md"],
                [sys.executable, str(REPO_DOCTOR), "apply", str(root), "--skill", "SKILL.md"],
                [sys.executable, str(REPO_DOCTOR), "apply", str(root), "--decisions", "d.json"],
            ):
                proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
                self.assertEqual(proc.returncode, 2, f"{cmd}: {proc.stderr}")

            missing = subprocess.run(
                [sys.executable, str(REPO_DOCTOR), "audit", str(root / "missing")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(missing.returncode, 2)

    def test_code_mode_hook_3a_pass_fail_and_unconfigured(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=False)
            hook_ok = _write_fake_skill_fix(
                root / "hook_ok.py",
                "import json\nprint(json.dumps({'ok': True, 'conflicts': []}))\n",
            )
            hook_conflict = _write_fake_skill_fix(
                root / "hook_conflict.py",
                "import json\nprint(json.dumps({'ok': False, 'conflicts': [{'id': 'c1'}]}))\nraise SystemExit(1)\n",
            )
            with mock.patch.dict(os.environ, {"SKILL_FIX_HOOK_AUDIT": str(hook_ok)}):
                rep = repo_doctor.audit_repo(root, no_trace=True, no_verify=True)
            self.assertEqual(
                rep["code_checks"]["hook_3a"],
                {
                    "tier": "3A",
                    "status": "pass",
                    "evidence": {"ok": True, "conflicts": 0, "conflict_names": [], "names": [], "exit": 0},
                    "detail": "hook_audit: no conflicts",
                },
            )
            with mock.patch.dict(os.environ, {"SKILL_FIX_HOOK_AUDIT": str(hook_conflict)}):
                rep_fail = repo_doctor.audit_repo(root, no_trace=True, no_verify=True)
            self.assertEqual(rep_fail["code_checks"]["hook_3a"]["status"], "fail")
            self.assertEqual(rep_fail["code_checks"]["hook_3a"]["evidence"]["conflict_names"], ["c1"])
            self.assertEqual(rep_fail["code_checks"]["hook_3a"]["evidence"]["exit"], 1)

            empty_guard = root / "no-guard"
            empty_guard.mkdir()
            with mock.patch.dict(os.environ, {"SKILL_FIX_HOOK_AUDIT": ""}):
                with mock.patch.object(repo_doctor, "GUARD_ROOT", empty_guard):
                    rep_missing = repo_doctor.audit_repo(root, no_trace=True, no_verify=True)
            self.assertEqual(rep_missing["code_checks"]["hook_3a"]["status"], "unconfigured")
            self.assertEqual(rep_missing["code_checks"]["hook_3a"]["evidence"]["exit"], None)

    def test_apply_dry_run_and_write_scaffolding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True, with_apiv=True)
            (root / "AGENTS.md").unlink()
            (root / ".git" / "hooks").mkdir(parents=True)
            dry = repo_doctor.execute_safe_apply(root, write=False)
            self.assertEqual(dry["mode"], "dry-run")
            self.assertNotIn("decisions", dry)
            self.assertFalse((root / "AGENTS.md").exists())
            self.assertFalse((root / "readme-check.json").exists())
            self.assertFalse((root / "GEMINI.md").exists())
            self.assertFalse((root / "CLAUDE.md").exists())
            self.assertFalse((root / ".gitignore").exists())
            self.assertFalse((root / ".kem-no-comments-baseline.json").exists())
            self.assertFalse((root / ".git" / "hooks" / "pre-commit").exists())

            src_before = (root / "src" / "app.py").read_text(encoding="utf-8")
            written = repo_doctor.execute_safe_apply(root, write=True)
            self.assertEqual(written["mode"], "write")
            self.assertNotIn("decisions", written)
            self.assertTrue((root / "AGENTS.md").is_file())
            self.assertIn(root.name, (root / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertTrue((root / "readme-check.json").is_file())
            self.assertEqual((root / "GEMINI.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")
            self.assertEqual((root / "CLAUDE.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")
            self.assertIn(".apiv/", (root / ".gitignore").read_text(encoding="utf-8"))
            self.assertTrue((root / ".kem-no-comments-baseline.json").is_file())
            pre_commit = (root / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8")
            pre_push = (root / ".git" / "hooks" / "pre-push").read_text(encoding="utf-8")
            self.assertIn("guard-hooks check-comments", pre_commit)
            self.assertIn("comment-census gate . --baseline .kem-no-comments-baseline.json", pre_commit)
            self.assertIn("github-architect", pre_push)
            self.assertEqual((root / "src" / "app.py").read_text(encoding="utf-8"), src_before)

            re_audit = repo_doctor.audit_repo(root, no_trace=True, no_verify=True)
            checks = {f["check"] for f in re_audit["findings"]}
            for cleared in (
                "router-missing",
                "comment-baseline-missing",
                "gate-missing",
                "apiv-not-ignored",
                "pointer-missing",
                "hook-pre-commit-missing",
                "hook-pre-push-missing",
            ):
                self.assertNotIn(cleared, checks)

    def test_apply_does_not_overwrite_existing_pointer_and_missing_census(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True)
            custom = "# Custom\n" * 20
            (root / "CLAUDE.md").write_text(custom, encoding="utf-8")
            res = repo_doctor.execute_safe_apply(
                root,
                write=True,
                pointers=True,
                census_script=root / "missing_census.py",
            )
            self.assertEqual((root / "CLAUDE.md").read_text(encoding="utf-8"), custom)
            self.assertEqual((root / "GEMINI.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")
            self.assertTrue(any(not item.get("ok", True) for item in res["applied"]))

    def test_apply_baseline_is_relative_and_never_raises_ceiling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_code_repo(root, with_comments=True)
            repo_doctor.execute_safe_apply(root, write=True)
            baseline_path = root / ".kem-no-comments-baseline.json"
            first = json.loads(baseline_path.read_text(encoding="utf-8"))
            self.assertEqual(first["total"], 1)
            self.assertTrue(all(not Path(k).is_absolute() for k in first["counts"]))

            (root / "src" / "app.py").write_text("# c1\n# c2\ndef add(a, b):\n    return a + b\n", encoding="utf-8")
            second_res = repo_doctor.execute_safe_apply(root, write=True)
            self.assertEqual(second_res["applied"], [])
            after = json.loads(baseline_path.read_text(encoding="utf-8"))
            self.assertEqual(after["total"], 1)


if __name__ == "__main__":
    unittest.main()
