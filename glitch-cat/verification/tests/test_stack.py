#!/usr/bin/env python3
"""Tests for the Verification Stack commands: CLI/HTTP, --from-ref, --runs, ARIA, diff, affected, replay, audit, maintain."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.path.insert(0, str(HERE.parent / "modules"))

import cdp_lite  # noqa: E402
import verify  # noqa: E402
from test_verification import FixtureServer, cdp_alive  # noqa: E402


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)


def _init_git(repo: Path) -> None:
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")


class TestCliAndHttpSurfaces(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="verify-stack-surf-"))

    def test_s01_cli_surface_pass_and_fail(self):
        script = self.tmp / "tool.py"
        script.write_text(
            "import json, pathlib, sys\n"
            "pathlib.Path('out.txt').write_text('created-ok')\n"
            "print(json.dumps({'status': 'ready', 'nested': {'count': 2}}))\n",
            encoding="utf-8",
        )
        good = {
            "name": "cli-ok",
            "cli": {
                "command": [sys.executable, str(script)],
                "cwd": str(self.tmp),
                "expect_exit": 0,
                "expect_stdout": "ready",
                "expect_json": {"status": "ready", "nested.count": 2},
                "expect_files": [{"path": "out.txt", "contains": "created-ok"}],
            },
        }
        rep = verify.run_pass(good, out_dir=self.tmp / "art-ok")
        self.assertEqual(rep["verdict"], "pass", rep)
        self.assertEqual(rep["gate"], "full")
        self.assertEqual(rep["layers"]["cli"]["status"], "pass")

        bad = json.loads(json.dumps(good))
        bad["cli"]["expect_json"] = {"nested.count": 99}
        rep_fail = verify.run_pass(bad, out_dir=self.tmp / "art-fail")
        self.assertEqual(rep_fail["verdict"], "fail")
        self.assertEqual(rep_fail["exit"], verify.EXIT_FAIL)
        self.assertIn("cli", rep_fail["failed"])

    def test_s02_http_surface_pass_and_fail(self):
        with FixtureServer() as srv:
            good = {
                "name": "http-ok",
                "http": {
                    "method": "GET",
                    "url": srv.url("/api/health"),
                    "expect_status": 200,
                    "expect_json": {"ok": True, "service": "fixture"},
                },
            }
            rep = verify.run_pass(good, out_dir=self.tmp / "art-http-ok")
            self.assertEqual(rep["verdict"], "pass", rep)
            self.assertEqual(rep["gate"], "full")
            bad = json.loads(json.dumps(good))
            bad["http"]["url"] = srv.url("/missing")
            rep_fail = verify.run_pass(bad, out_dir=self.tmp / "art-http-fail")
            self.assertEqual(rep_fail["verdict"], "fail")
            self.assertIn("http", rep_fail["failed"])

    def test_s03_remote_url_guard_refuses_until_allow_remote(self):
        with self.assertRaises(verify.Dependency):
            verify.probe("https://example.com/checkout")
        with self.assertRaises(verify.Dependency):
            verify.run_http_surface({"url": "https://example.com/api"})
        rep = verify.run_pass(
            {"name": "remote-blocked", "http": {"url": "https://example.com/api", "expect_status": 200}},
            out_dir=self.tmp / "art-rem",
        )
        self.assertEqual(rep["verdict"], "fail")
        self.assertEqual(rep["exit"], verify.EXIT_DEPENDENCY)


class TestExamLockAndFlake(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="verify-stack-lock-"))

    def test_s04_from_ref_reads_immutable_base(self):
        repo = self.tmp / "repo"
        repo.mkdir()
        _init_git(repo)
        app = repo / "app.py"
        app.write_text("print('BROKEN')\n", encoding="utf-8")
        vdir = repo / ".verify"
        vdir.mkdir()
        pass_path = vdir / "pass.json"
        pass_path.write_text(json.dumps({
            "name": "cli-exam",
            "cli": {"command": [sys.executable, str(app)], "expect_exit": 0, "expect_stdout": "EXPECTED"},
        }))
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "base exam")

        pass_path.write_text(json.dumps({
            "name": "cli-exam",
            "cli": {"command": [sys.executable, str(app)], "expect_exit": 0, "expect_stdout": "BROKEN"},
        }))

        cfg, source = verify.load_pass_from_ref(Path(".verify/pass.json"), "HEAD", repo=repo)
        self.assertEqual(source["ref"], "HEAD")
        self.assertTrue(source["blob_sha"])
        rep = verify.run_pass(cfg, out_dir=repo / ".verify" / "art", pass_source=source, pass_label="HEAD:.verify/pass.json", repo=repo)
        self.assertEqual(rep["verdict"], "fail")
        self.assertEqual(rep["pass_source"]["ref"], "HEAD")

        with self.assertRaises(verify.Dependency):
            verify.load_pass_from_ref(Path(".verify/pass.json"), "refs/heads/nonexistent", repo=repo)

    def test_s05_runs_repeated_detects_flaky(self):
        outcomes = [
            {"verdict": "pass", "exit": verify.EXIT_PASS, "failed": []},
            {"verdict": "fail", "exit": verify.EXIT_FAIL, "failed": ["cli"]},
        ]
        idx = {"n": 0}

        def runner():
            res = outcomes[idx["n"] % len(outcomes)]
            idx["n"] += 1
            return dict(res)

        flaky = verify.run_repeated(runner, 2)
        self.assertEqual(flaky["verdict"], "flaky")
        self.assertEqual(flaky["exit"], verify.EXIT_FAIL)
        self.assertTrue(flaky["flaky"])
        self.assertIn("flake", flaky["failed"])

        stable = verify.run_repeated(lambda: {"verdict": "pass", "exit": verify.EXIT_PASS, "failed": []}, 2)
        self.assertEqual(stable["verdict"], "pass")
        self.assertFalse(stable["flaky"])

    def test_s06_attestation_trailer_includes_git_sha(self):
        repo = self.tmp / "repo"
        repo.mkdir()
        _init_git(repo)
        (repo / "README.md").write_text("hi\n")
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "init")
        head = _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
        att_pass = verify.build_attestation("pass", {"k": 1}, ".verify/pass.json", repo=repo)
        self.assertEqual(att_pass["head_sha"], head)
        self.assertIn(f"@{head}", att_pass["trailer"])
        att_fail = verify.build_attestation("fail", {"k": 1}, ".verify/pass.json", repo=repo)
        self.assertIsNone(att_fail["trailer"])


@unittest.skipUnless(cdp_alive(), "no CDP browser on :9222 — start `python3 multimodal/agent-browser/scripts/cdp_browser.py start`")
class TestAriaAndOrderedEyes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = FixtureServer().__enter__()
        cls.tmp = Path(tempfile.mkdtemp(prefix="verify-stack-aria-"))

    @classmethod
    def tearDownClass(cls):
        cls.fixture.__exit__(None, None, None)

    def test_s07_eyes_cli_flags_preserve_order(self):
        out_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf):
            rc = verify.main([
                "eyes", "--json",
                "--url", self.fixture.url("/form"),
                "--viewport", "390x844",
                "--fill", "#email", "ordered@example.com",
                "--click", "#save",
                "--expect-text", "Saved: ordered@example.com",
            ])
        self.assertEqual(rc, verify.EXIT_PASS, out_buf.getvalue())
        payload = json.loads(out_buf.getvalue())
        self.assertEqual([s["step"] for s in payload["journey"]], ["fill #email", "click #save"])

    def test_s08_aria_role_click_and_snapshot(self):
        snap_path = self.tmp / "aria.txt"
        report = verify.probe(
            self.fixture.url("/aria"),
            viewport="390x844",
            journey=[
                {"fill": ["role=textbox[name='Promo code']", "SAVE20"]},
                {"click": "role=button[name='Apply coupon']"},
            ],
            expect={"text": "Applied: SAVE20"},
            aria_snapshot=snap_path,
        )
        self.assertEqual(report["status"], "pass", report["problems"])
        self.assertTrue(snap_path.is_file())
        snap_text = snap_path.read_text(encoding="utf-8")
        self.assertIn('button "Apply coupon"', snap_text)


class TestStackOperations(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="verify-stack-ops-"))

    def test_s09_diff_oracle_match_divergence_and_allowlist(self):
        old_py = self.tmp / "old.py"
        new_py = self.tmp / "new.py"
        old_py.write_text(
            "import json, sys\n"
            "req = json.loads(sys.stdin.read())\n"
            "print(json.dumps({'ts': '2026-01-01T00:00:00Z', 'items': [{'val': req['x']}, {'val': req['x'] * 2}]}))\n"
        )
        new_py.write_text(
            "import json, sys\n"
            "req = json.loads(sys.stdin.read())\n"
            "val2 = 999 if req['x'] == 5 else req['x'] * 2\n"
            "print(json.dumps({'ts': '2026-12-07T00:00:00Z', 'items': [{'val': req['x']}, {'val': val2}]}))\n"
        )
        cases = [
            {"id": "c1", "stdin": json.dumps({"x": 3})},
            {"id": "c2", "stdin": json.dumps({"x": 5})},
        ]
        rep = verify.diff_oracle(
            f"{sys.executable} {old_py}",
            f"{sys.executable} {new_py}",
            cases,
            ignore_json_keys=["ts"],
        )
        self.assertEqual(rep["verdict"], "fail")
        self.assertEqual(rep["matched"], 1)
        self.assertEqual(rep["diverged"][0]["id"], "c2")
        self.assertEqual(rep["diverged"][0]["path"], "$.items[1].val")

        rep_ok = verify.diff_oracle(
            f"{sys.executable} {old_py}",
            f"{sys.executable} {new_py}",
            cases,
            ignore_json_keys=["ts"],
            allowlist={"c2": "known delta"},
        )
        self.assertEqual(rep_ok["verdict"], "pass")
        self.assertEqual(len(rep_ok["allowlisted"]), 1)

    def test_s10_affected_checks_maps_diff_to_passes_and_features(self):
        repo = self.tmp / "repo"
        (repo / ".verify").mkdir(parents=True)
        (repo / ".agents" / "skills" / "verify-app" / "features").mkdir(parents=True)
        (repo / ".verify" / "cart.json").write_text(json.dumps({"name": "cart", "watch": ["src/cart/**"]}))
        (repo / ".agents" / "skills" / "verify-app" / "features" / "auth.md").write_text(
            "# Auth\n\n- Source: `src/auth.py`.\n"
        )
        rep_hit = verify.affected_checks(repo, files=["src/cart/pay.py", "src/auth.py"])
        self.assertEqual(rep_hit["exit"], verify.EXIT_PASS)
        self.assertEqual(len(rep_hit["matched_passes"]), 1)
        self.assertEqual(len(rep_hit["matched_features"]), 1)
        self.assertEqual(rep_hit["unmatched_files"], [])

        rep_miss = verify.affected_checks(repo, files=["src/unmapped.py"])
        self.assertEqual(rep_miss["exit"], verify.EXIT_UNCONFIGURED)
        self.assertEqual(rep_miss["unmatched_files"], ["src/unmapped.py"])

    def test_s11_replay_incidents_measures_recall(self):
        repo = self.tmp / "repo"
        repo.mkdir()
        app = repo / "calc.py"
        app.write_text("import sys\nsys.exit(0 if int(sys.argv[1]) == 2 else 1)\n")
        test_ok = repo / "check_ok.py"
        test_ok.write_text(f"import subprocess, sys\nrc = subprocess.call([sys.executable, {str(app)!r}, '2'])\nsys.exit(0 if rc == 0 else 1)\n")
        inc_file = self.tmp / "incidents.json"
        inc_file.write_text(json.dumps([
            {"id": "inc-caught", "file": "calc.py", "find": "== 2", "replace": "== 99", "cmd": f"{sys.executable} {test_ok}"},
            {"id": "inc-missed", "file": "calc.py", "find": "else 1", "replace": "else 2", "cmd": f"{sys.executable} {test_ok}"},
        ]))
        rep_half = verify.replay_incidents(inc_file, repo, min_recall=1.0)
        self.assertEqual(rep_half["verdict"], "fail")
        self.assertEqual(rep_half["recall"], 0.5)
        self.assertEqual(rep_half["caught"], 1)

        inc_one = self.tmp / "inc_one.json"
        inc_one.write_text(json.dumps([
            {"id": "inc-caught", "file": "calc.py", "find": "== 2", "replace": "== 99", "cmd": f"{sys.executable} {test_ok}"},
        ]))
        rep_full = verify.replay_incidents(inc_one, repo, min_recall=1.0)
        self.assertEqual(rep_full["verdict"], "pass")
        self.assertEqual(rep_full["recall"], 1.0)

    def test_s12_audit_stack_flags_gaps_and_passes_covered(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        rep_empty = verify.audit_stack(empty)
        self.assertEqual(rep_empty["exit"], verify.EXIT_UNCONFIGURED)
        self.assertEqual(len(rep_empty["gaps"]), 8)

        full = self.tmp / "full"
        (full / ".apiv").mkdir(parents=True)
        (full / ".apiv" / "plan.md").write_text("# Plan\n")
        (full / "tests").mkdir()
        (full / "tests" / "test_app.py").write_text("def test_ok(): pass\n")
        (full / ".verify" / "artifacts").mkdir(parents=True)
        (full / ".verify" / "pass.json").write_text(json.dumps({"errors": {"sentry": {"org": "o", "project": "p"}}}))
        (full / ".verify" / "control.json").write_text("{}")
        (full / ".verify" / "incidents.json").write_text("[]")
        (full / ".agents" / "skills" / "verify-app" / "features").mkdir(parents=True)
        (full / "tsconfig.json").write_text("{}")
        (full / ".git" / "hooks").mkdir(parents=True)
        (full / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n")
        (full / ".git" / "hooks" / "commit-msg").write_text("#!/bin/sh\nguard-hooks check-stamp --file \"$1\"\n")
        (full / "REVIEW.md").write_text("# Rules\n")
        (full / ".sentryclirc").write_text("[defaults]\n")
        rep_full = verify.audit_stack(full)
        self.assertEqual(rep_full["exit"], verify.EXIT_PASS, rep_full)
        self.assertEqual(rep_full["gaps"], [])
        self.assertEqual(rep_full["covered"], 8)

    def test_s16_audit_sdlc_empty_repo_all_nothing(self):
        empty = self.tmp / "sdlc-empty"
        empty.mkdir()
        rep = verify.audit_stack(empty)
        self.assertEqual(list(rep["sdlc"]), ["align", "plan", "implement", "verify"])
        for stage in ("align", "plan", "implement", "verify"):
            self.assertEqual(rep["sdlc"][stage]["status"], "gap", rep["sdlc"])
            self.assertEqual(rep["sdlc"][stage]["checked_by"], "nothing", rep["sdlc"])
        self.assertEqual(rep["self_checked"], [])
        self.assertEqual(rep["exit"], verify.EXIT_UNCONFIGURED)
        self.assertEqual(len(rep["gaps"]), 8)

    def test_s17_audit_sdlc_self_only_plan_is_self_checked(self):
        repo = self.tmp / "sdlc-self-only"
        (repo / ".apiv").mkdir(parents=True)
        (repo / ".apiv" / "plan.md").write_text(
            "# Plan\n\n"
            "## Alignment\n\n"
            "- **Restatement:** Build the audit sdlc view for verification.\n\n"
            "## 1. Goal\n\n"
            "Do it.\n"
        )
        rep = verify.audit_stack(repo)
        self.assertEqual(rep["sdlc"]["align"]["status"], "partial")
        self.assertEqual(rep["sdlc"]["align"]["checked_by"], "self_only")
        self.assertIn(".apiv/plan.md", rep["sdlc"]["align"]["evidence"])
        self.assertEqual(rep["sdlc"]["plan"]["status"], "partial")
        self.assertEqual(rep["sdlc"]["plan"]["checked_by"], "self_only")
        self.assertEqual(rep["self_checked"], ["align", "plan"])

    def test_s18_audit_sdlc_signed_part7_plan_is_human_and_separate(self):
        repo = self.tmp / "sdlc-signed"
        (repo / ".apiv").mkdir(parents=True)
        (repo / ".apiv" / "plan.md").write_text(
            "# Plan\n\n"
            "## Alignment\n\n"
            "- **Restatement:** Build the audit sdlc view for verification.\n"
            "- Signed off by the operator.\n\n"
            "## 7. Plan review findings\n\n"
            "- **Findings:** A fresh-context reviewer checked the plan and found no blockers.\n"
        )
        rep = verify.audit_stack(repo)
        self.assertEqual(rep["sdlc"]["align"]["status"], "covered")
        self.assertEqual(rep["sdlc"]["align"]["checked_by"], "human")
        self.assertEqual(rep["sdlc"]["plan"]["status"], "covered")
        self.assertEqual(rep["sdlc"]["plan"]["checked_by"], "separate_reviewer")
        self.assertEqual(rep["self_checked"], [])

    def test_s19_audit_sdlc_pass_only_verify_is_self_only(self):
        repo = self.tmp / "sdlc-pass-only"
        (repo / ".verify").mkdir(parents=True)
        (repo / ".verify" / "pass.json").write_text("{}")
        rep = verify.audit_stack(repo)
        self.assertEqual(rep["sdlc"]["verify"]["status"], "partial")
        self.assertEqual(rep["sdlc"]["verify"]["checked_by"], "self_only")
        self.assertIn("verify", rep["self_checked"])

    def test_s20_audit_sdlc_review_and_codeowners_only_verify_are_separate_partial(self):
        repo = self.tmp / "sdlc-review-only"
        repo.mkdir()
        (repo / "REVIEW.md").write_text("# Review\n")
        rep = verify.audit_stack(repo)
        self.assertEqual(rep["sdlc"]["verify"]["status"], "partial")
        self.assertEqual(rep["sdlc"]["verify"]["checked_by"], "separate_reviewer")
        self.assertNotIn("verify", rep["self_checked"])

        owners = self.tmp / "sdlc-codeowners-only"
        (owners / ".github").mkdir(parents=True)
        (owners / ".github" / "CODEOWNERS").write_text("* @owner\n")
        rep_owners = verify.audit_stack(owners)
        self.assertEqual(rep_owners["sdlc"]["verify"]["status"], "partial")
        self.assertEqual(rep_owners["sdlc"]["verify"]["checked_by"], "separate_reviewer")
        self.assertNotIn("verify", rep_owners["self_checked"])

    def test_s21_audit_sdlc_tests_without_adv_is_partial_code(self):
        repo = self.tmp / "sdlc-tests-no-adv"
        (repo / "tests").mkdir(parents=True)
        (repo / "tests" / "test_app.py").write_text("def test_ok(): pass\n")
        rep = verify.audit_stack(repo)
        self.assertEqual(rep["sdlc"]["implement"]["status"], "partial")
        self.assertEqual(rep["sdlc"]["implement"]["checked_by"], "code")
        self.assertIn("test suite", rep["sdlc"]["implement"]["evidence"])
        self.assertNotIn("property/mutation check", rep["sdlc"]["implement"]["evidence"])

    def test_s22_audit_sdlc_full_fixture_preserves_top_level_semantics(self):
        full = self.tmp / "sdlc-full"
        (full / ".apiv").mkdir(parents=True)
        (full / ".apiv" / "plan.md").write_text("# Plan\n")
        (full / "tests").mkdir()
        (full / "tests" / "test_app.py").write_text("def test_ok(): pass\n")
        (full / ".verify" / "artifacts").mkdir(parents=True)
        (full / ".verify" / "pass.json").write_text(json.dumps({"errors": {"sentry": {"org": "o", "project": "p"}}}))
        (full / ".verify" / "control.json").write_text("{}")
        (full / ".verify" / "incidents.json").write_text("[]")
        (full / ".agents" / "skills" / "verify-app" / "features").mkdir(parents=True)
        (full / "tsconfig.json").write_text("{}")
        (full / ".git" / "hooks").mkdir(parents=True)
        (full / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n")
        (full / ".git" / "hooks" / "commit-msg").write_text("#!/bin/sh\nguard-hooks check-stamp --file \"$1\"\n")
        (full / "REVIEW.md").write_text("# Rules\n")
        (full / ".sentryclirc").write_text("[defaults]\n")
        rep = verify.audit_stack(full)
        self.assertEqual(rep["exit"], verify.EXIT_PASS, rep)
        self.assertEqual(rep["gaps"], [])
        self.assertEqual(rep["covered"], 8)
        self.assertEqual(
            [s["stage"] for s in rep["stages"]],
            ["plan", "build", "run", "before_review", "commit", "review", "live", "learn"],
        )
        self.assertEqual(set(rep["sdlc"]), {"align", "plan", "implement", "verify"})
        self.assertIn("self_checked", rep)


class TestForgeAndControlUpgrades(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="verify-stack-fc-"))

    def test_s13_forge_cli_repo_omits_playwright_gap_and_seeds_cli_pass(self):
        cli_repo = self.tmp / "mycli"
        cli_repo.mkdir()
        (cli_repo / "pyproject.toml").write_text(
            '[project]\nname = "mycli"\n[project.scripts]\nmycli = "mycli:main"\n',
            encoding="utf-8",
        )
        res = verify.forge(cli_repo, apply=True)
        self.assertEqual([s["surface"] for s in res["interview"]["surfaces"]], ["cli"])
        self.assertFalse(any("Playwright" in q for q in res["interview"]["open"]))
        pass_cfg = json.loads((cli_repo / ".verify" / "pass.json").read_text())
        self.assertIn("cli", pass_cfg)
        self.assertNotIn("api", pass_cfg)
        self.assertEqual(pass_cfg["cli"]["command"], "mycli")

    def test_s14_maintain_detects_clean_and_drift(self):
        repo = self.tmp / "webapp"
        (repo / "app" / "home").mkdir(parents=True)
        (repo / "package.json").write_text(json.dumps({
            "name": "webapp", "dependencies": {"next": "15.0.0"}, "scripts": {"dev": "next dev"},
        }))
        (repo / "app" / "home" / "page.tsx").write_text("export default function P() {}")

        missing = verify.maintain_skill(repo)
        self.assertEqual(missing["outcome"], "blocked")
        self.assertEqual(missing["exit"], verify.EXIT_UNCONFIGURED)

        verify.forge(repo, apply=True)
        clean = verify.maintain_skill(repo)
        self.assertEqual(clean["outcome"], "clean", clean)
        self.assertEqual(clean["exit"], verify.EXIT_PASS)

        (repo / "app" / "pricing").mkdir(parents=True)
        (repo / "app" / "pricing" / "page.tsx").write_text("export default function P() {}")
        drift = verify.maintain_skill(repo)
        self.assertEqual(drift["outcome"], "drift")
        self.assertEqual(drift["exit"], verify.EXIT_FAIL)
        self.assertTrue(drift["unmapped_surfaces"])

    def test_s15_control_rejects_exit3_crash_and_supports_reload_and_cmd(self):
        repo = self.tmp / "crepo"
        repo.mkdir()
        target = repo / "mod.py"
        target.write_text("def add(a, b):\n    return a + b\n")
        test_script = repo / "check.py"
        test_script.write_text("import mod, sys\nsys.exit(0 if mod.add(2, 3) == 5 else 1)\n")
        stamp = repo / "reloaded.txt"
        reload_py = repo / "reload.py"
        reload_py.write_text(f"import pathlib\npathlib.Path({str(stamp)!r}).write_text('yes')\n")

        crash_rep = verify.control(
            repo, target, "return a + b", "return a - b",
            runner=lambda: {"verdict": "error", "exit": verify.EXIT_DEPENDENCY, "failed": ["eyes"]},
            out_dir=self.tmp / "art1",
        )
        self.assertEqual(crash_rep["verdict"], "fail")
        self.assertIn("exit 3", crash_rep["detail"])

        ok_rep = verify.control(
            repo, target, "return a + b", "return a - b",
            cmd=f"{sys.executable} -B {test_script}",
            reload_cmd=f"{sys.executable} {reload_py}",
            out_dir=self.tmp / "art2",
        )
        self.assertEqual(ok_rep["verdict"], "pass", ok_rep)
        self.assertEqual(ok_rep["red"]["exit"], verify.EXIT_FAIL)
        self.assertTrue(stamp.is_file())

    def test_s23_check_commit_gate_fresh_and_stale(self):
        repo = self.tmp / "commit-repo"
        repo.mkdir()
        _init_git(repo)
        app = repo / "app.py"
        app.write_text("print('ok')\n", encoding="utf-8")
        _git(repo, "add", "app.py")
        _git(repo, "commit", "-q", "-m", "init")

        pass_cfg = {
            "name": "commit-exam",
            "cli": {"command": [sys.executable, str(app)], "expect_exit": 0, "expect_stdout": "ok"},
        }
        rep = verify.run_pass(pass_cfg, out_dir=repo / ".verify" / "artifacts", repo=repo)
        self.assertEqual(rep["schema"], 1)
        self.assertTrue(rep["treeSha"])

        out_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf):
            rc = verify.main(["check-commit", "--json", "--repo", str(repo)])
        self.assertEqual(rc, verify.EXIT_PASS, out_buf.getvalue())
        payload = json.loads(out_buf.getvalue())
        self.assertIn(f"Verified-by: verify-app tree={rep['treeSha']}", payload["trailer"])

        app.write_text("print('changed')\n", encoding="utf-8")
        _git(repo, "add", "app.py")
        out_stale = io.StringIO()
        with contextlib.redirect_stdout(out_stale):
            rc_stale = verify.main(["check-commit", "--json", "--repo", str(repo)])
        self.assertEqual(rc_stale, verify.EXIT_FAIL, out_stale.getvalue())
        self.assertIn("stale verify.json treeSha", json.loads(out_stale.getvalue())["detail"])

    def test_s24_review_brief_writes_bounded_brief_and_diff(self):
        repo = self.tmp / "brief-repo"
        repo.mkdir()
        _init_git(repo)
        target = repo / "mod.py"
        target.write_text("value = 1\n", encoding="utf-8")
        _git(repo, "add", "mod.py")
        _git(repo, "commit", "-q", "-m", "init")
        target.write_text("value = 2\n", encoding="utf-8")
        plan = repo / "plan.md"
        plan.write_text("# Demo\n## Goal\nBump value to 2.\n", encoding="utf-8")
        out_brief = repo / "brief.md"

        out_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf):
            rc = verify.main([
                "review-brief", "--json",
                "--repo", str(repo),
                "--plan", "plan.md",
                "--out", "brief.md",
            ])
        self.assertEqual(rc, verify.EXIT_PASS, out_buf.getvalue())
        payload = json.loads(out_buf.getvalue())
        self.assertTrue(out_brief.is_file())
        self.assertTrue(Path(payload["diffFile"]).is_file())
        brief_text = out_brief.read_text(encoding="utf-8")
        self.assertIn("Bump value to 2.", brief_text)
        self.assertIn("-value = 1", brief_text)
        self.assertIn("+value = 2", brief_text)
        self.assertIn("review.json", brief_text)

    def test_s25_control_ignores_stale_same_size_pyc(self):
        import py_compile
        repo = self.tmp / "pyc-repo"
        repo.mkdir()
        target = repo / "dur.py"
        target.write_text("HOUR_MS = 3_600_000\n", encoding="utf-8")
        test_file = repo / "test_dur.py"
        test_file.write_text(
            "import unittest, dur\n"
            "class T(unittest.TestCase):\n"
            "    def test_hour(self):\n"
            "        self.assertEqual(dur.HOUR_MS, 3_600_000)\n",
            encoding="utf-8",
        )
        py_compile.compile(str(target), doraise=True)
        pre = subprocess.run(
            [sys.executable, "-m", "unittest", "test_dur.py"],
            cwd=str(repo),
            capture_output=True,
            text=True,
        )
        self.assertEqual(pre.returncode, 0, pre.stderr)

        rep = verify.control(
            repo,
            target,
            "3_600_000",
            "3_000_000",
            cmd=f"{sys.executable} -m unittest test_dur.py",
            out_dir=self.tmp / "pyc-art",
        )
        self.assertEqual(rep["verdict"], "pass", rep)
        self.assertEqual(rep["red"]["exit"], verify.EXIT_FAIL)
        self.assertEqual(rep["green"]["exit"], verify.EXIT_PASS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
