from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parents[1]
APIV_BIN = SKILL_ROOT / "bin" / "apiv"
SCRIPT_DIR = SKILL_ROOT / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import apiv  # noqa: E402

GOOD_PLAN = "\n".join(
    [
        "# demo",
        "",
        "## Goal",
        "Build demo feature.",
        "",
        "## How it runs",
        "`python3 -m unittest`",
        "",
        "## Slices",
        "- [ ] 1. Wire src/main.py and src/core.py",
        "",
        "## Progress",
        "- planned",
        "",
        "## Plan Review",
        "- Approved; no open items.",
        "",
    ]
)


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    out = io.StringIO()
    err = io.StringIO()
    prev_cwd = Path.cwd() if cwd is not None else None
    try:
        if cwd is not None:
            os.chdir(cwd)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = apiv.main(list(args))
            except SystemExit as exc:
                code = exc.code
                rc = code if isinstance(code, int) else (0 if code is None else 1)
    finally:
        if prev_cwd is not None:
            os.chdir(prev_cwd)
    return subprocess.CompletedProcess([str(APIV_BIN), *args], rc, out.getvalue(), err.getvalue())


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def init_git_repo(repo: Path) -> str:
    git(repo, "init")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test User")
    (repo / ".gitignore").write_text(".apiv/\n", encoding="utf-8")
    (repo / "app.py").write_text("print('v1')\n", encoding="utf-8")
    git(repo, "add", ".gitignore", "app.py")
    git(repo, "commit", "-m", "initial")
    return git(repo, "rev-parse", "HEAD^{tree}")


class ApivCliTests(unittest.TestCase):
    def test_slug_validation_rejects_traversal_and_reserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for bad in ("..", "../evil", "foo/../bar", "a..b", ".hidden", "a/b", "active", "a" * 65, ""):
                res = run_cli("--repo", str(repo), "init", bad)
                self.assertEqual(res.returncode, 2, f"slug {bad!r} should fail: {res.stdout} {res.stderr}")

            pointer = repo / ".apiv" / "active"
            pointer.parent.mkdir(parents=True, exist_ok=True)
            pointer.write_text("../escape\n", encoding="utf-8")
            bad_active = run_cli("--repo", str(repo), "active")
            self.assertEqual(bad_active.returncode, 1)

            pointer.unlink()
            outside = repo / "outside"
            outside.mkdir()
            pointer.symlink_to(outside)
            sym_active = run_cli("--repo", str(repo), "active")
            self.assertEqual(sym_active.returncode, 1)

    def test_global_json_before_and_after_subcommand(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            before = run_cli("--json", "--repo", str(repo), "init", "alpha", "--goal", "ship", "--activate")
            self.assertEqual(before.returncode, 0, before.stderr)
            before_data = json.loads(before.stdout)
            self.assertEqual(before_data["slug"], "alpha")
            self.assertTrue(before_data["active"])
            self.assertEqual(before_data["state"]["schema"], 1)

            after = run_cli("status", "--repo", str(repo), "--json")
            self.assertEqual(after.returncode, 0, after.stderr)
            after_data = json.loads(after.stdout)
            self.assertEqual(after_data["slug"], "alpha")
            self.assertEqual(after_data["state"]["goal"], "ship")

            slice_json = run_cli("slice", "add", "--name", "entry", "--files", "src/a.py, src/b.py", "--repo", str(repo), "--json")
            self.assertEqual(slice_json.returncode, 0, slice_json.stderr)
            self.assertEqual(json.loads(slice_json.stdout)["slice"]["files"], ["src/a.py", "src/b.py"])

            mid_json = run_cli("slice", "--json", "add", "--name", "second", "--repo", str(repo))
            self.assertEqual(mid_json.returncode, 0, mid_json.stderr)
            self.assertEqual(json.loads(mid_json.stdout)["slice"]["id"], 2)

    def test_init_active_status_and_check_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            res = run_cli("--repo", str(repo), "init", "demo", "--goal", "g", "--not-building", "x", "--metric", "m")
            self.assertEqual(res.returncode, 0, res.stderr)
            run_dir = repo / ".apiv" / "demo"
            self.assertTrue((run_dir / "plan.md").is_file())
            self.assertTrue((run_dir / "state.json").is_file())
            self.assertTrue((run_dir / "logs").is_dir())
            self.assertTrue((run_dir / "runs").is_dir())
            self.assertFalse((repo / ".apiv" / "active").exists())

            dup = run_cli("--repo", str(repo), "init", "demo")
            self.assertEqual(dup.returncode, 1)

            missing_set = run_cli("--repo", str(repo), "active", "nonexistent")
            self.assertEqual(missing_set.returncode, 1)

            set_active = run_cli("--repo", str(repo), "active", "demo")
            self.assertEqual(set_active.returncode, 0)
            self.assertEqual(run_cli("--repo", str(repo), "active").stdout.strip(), "demo")

            status = run_cli("--repo", str(repo), "status")
            self.assertEqual(status.returncode, 0)
            self.assertIn("run: demo", status.stdout)

            bad_conflict = run_cli("--repo", str(repo), "active", "demo", "--clear")
            self.assertEqual(bad_conflict.returncode, 2)

            obs_check = run_cli("--repo", str(repo), "check")
            self.assertEqual(obs_check.returncode, 0)
            self.assertIn("OBSERVE: would block", obs_check.stdout)

            enf_check = run_cli("--repo", str(repo), "check", "--enforce")
            self.assertEqual(enf_check.returncode, 1)

            clear = run_cli("--repo", str(repo), "active", "--clear")
            self.assertEqual(clear.returncode, 0)
            self.assertEqual(run_cli("--repo", str(repo), "active").returncode, 1)

    def test_phase_implement_blocks_bad_plan_and_force_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            run_cli("--repo", str(repo), "init", "demo", "--activate")

            blocked = run_cli("--repo", str(repo), "phase", "implement", "--json")
            self.assertEqual(blocked.returncode, 1)
            self.assertFalse(json.loads(blocked.stdout)["ok"])
            state = json.loads((repo / ".apiv" / "demo" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["phase"], "align")

            forced = run_cli("--repo", str(repo), "phase", "implement", "--force")
            self.assertEqual(forced.returncode, 0, forced.stderr)
            state = json.loads((repo / ".apiv" / "demo" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["phase"], "implement")

            run_cli("--repo", str(repo), "phase", "plan")
            (repo / ".apiv" / "demo" / "plan.md").write_text(GOOD_PLAN, encoding="utf-8")
            allowed = run_cli("--repo", str(repo), "phase", "implement")
            self.assertEqual(allowed.returncode, 0, allowed.stderr)

    def test_slice_repair_cap_and_done_updates_green_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            tree_sha = init_git_repo(repo)
            run_cli("--repo", str(repo), "init", "demo", "--activate")
            run_cli("--repo", str(repo), "slice", "add", "--id", "1", "--name", "real-entry", "--files", "app.py", "--bar", "exit 0")
            run_cli("--repo", str(repo), "slice", "start", "--id", "1")

            for round_num in (1, 2):
                fail = run_cli(
                    "--repo", str(repo), "slice", "fail", "--id", "1",
                    "--log", f".apiv/demo/logs/r{round_num}.log",
                    "--summary", f"boom {round_num}", "--json",
                )
                self.assertEqual(fail.returncode, 0)
                data = json.loads(fail.stdout)
                self.assertEqual(data["slice"]["rounds"], round_num)
                self.assertFalse(data["repairCapReached"])
                self.assertNotEqual(data["next"], "align")

            fail3 = run_cli(
                "--repo", str(repo), "slice", "fail", "--id", "1",
                "--log", ".apiv/demo/logs/r3.log",
                "--summary", "boom 3", "--json",
            )
            self.assertEqual(fail3.returncode, 0)
            data3 = json.loads(fail3.stdout)
            self.assertEqual(data3["slice"]["rounds"], 3)
            self.assertTrue(data3["repairCapReached"])
            self.assertTrue(data3["slice"]["repairCapReached"])
            self.assertEqual(data3["next"], "align")

            state = json.loads((repo / ".apiv" / "demo" / "state.json").read_text(encoding="utf-8"))
            self.assertTrue(state["repairCapReached"])
            self.assertEqual(state["next"], "align")
            self.assertEqual(len(state["openFailures"]), 1)

            done = run_cli("--repo", str(repo), "slice", "done", "--id", "1", "--log", ".apiv/demo/logs/pass.log", "--json")
            self.assertEqual(done.returncode, 0)
            done_data = json.loads(done.stdout)
            self.assertEqual(done_data["lastGreenTreeSha"], tree_sha)
            state_after = json.loads((repo / ".apiv" / "demo" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state_after["openFailures"], [])
            self.assertFalse(state_after["repairCapReached"])
            self.assertEqual(state_after["lastGreenTreeSha"], tree_sha)

    def test_pid_add_list_prune_and_permission_error_alive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            run_cli("--repo", str(repo), "init", "demo", "--activate")

            sleeper = subprocess.Popen([sys.executable, "-c", "pass"])
            sleeper.wait(timeout=5)
            dead_pid = sleeper.pid
            live_pid = os.getpid()

            self.assertEqual(
                run_cli("--repo", str(repo), "pid", "add", "--pid", str(live_pid), "--cmd", "live-proc", "--log", "live.log").returncode,
                0,
            )
            self.assertEqual(
                run_cli("--repo", str(repo), "pid", "add", "--pid", str(dead_pid), "--cmd", "dead-proc").returncode,
                0,
            )

            listed = run_cli("--repo", str(repo), "pid", "list", "--json")
            self.assertEqual(listed.returncode, 0)
            procs = {p["pid"]: p["alive"] for p in json.loads(listed.stdout)["processes"]}
            self.assertTrue(procs[live_pid])
            self.assertFalse(procs[dead_pid])

            pruned = run_cli("--repo", str(repo), "pid", "prune", "--json")
            self.assertEqual(pruned.returncode, 0)
            prune_data = json.loads(pruned.stdout)
            self.assertEqual(prune_data["removed"], [dead_pid])
            self.assertEqual(prune_data["remaining"], [live_pid])

        with mock.patch("os.kill", side_effect=PermissionError("EPERM")):
            self.assertTrue(apiv.is_pid_alive(99999))
        with mock.patch("os.kill", side_effect=ProcessLookupError("ESRCH")):
            self.assertFalse(apiv.is_pid_alive(99999))

    def test_project_caps_huge_state_and_includes_key_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            run_cli("--repo", str(repo), "init", "demo", "--activate")
            run_dir = repo / ".apiv" / "demo"
            state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
            state["phase"] = "verify"
            state["lastGreenTreeSha"] = "abc123def456"
            state["next"] = "apiv close"
            state["slices"] = [
                {"id": 1, "name": "s1", "files": [], "status": "done", "rounds": 0, "bar": "", "lastLog": None},
                {"id": 2, "name": "s2", "files": [], "status": "failed", "rounds": 3, "bar": "", "lastLog": "x.log"},
            ]
            state["repairCapReached"] = True
            state["openFailures"] = [
                {"check": f"check-{i}", "log": f".apiv/demo/logs/fail-{i}.log", "summary": "x" * 200}
                for i in range(40)
            ]
            state["processes"] = [
                {"pid": os.getpid(), "cmd": "server " + ("y" * 100), "log": "server.log", "startedAt": "2026-01-01T00:00:00Z"}
            ]
            (run_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")

            proj = run_cli("--repo", str(repo), "project", "--max-chars", "1600")
            self.assertEqual(proj.returncode, 0)
            self.assertLessEqual(len(proj.stdout), 1600)
            for token in ("run=demo", "phase=verify", "slices=1/2", "green=abc123def456", "next: apiv close", "fail-0.log"):
                self.assertIn(token, proj.stdout)
            self.assertIn("...[truncated]", proj.stdout)

            tiny = run_cli("--repo", str(repo), "project", "--max-chars", "40")
            self.assertEqual(tiny.returncode, 0)
            self.assertLessEqual(len(tiny.stdout), 40)

            micro = run_cli("--repo", str(repo), "project", "--max-chars", "3")
            self.assertEqual(micro.returncode, 0)
            self.assertLessEqual(len(micro.stdout), 3)

            det1 = run_cli("--repo", str(repo), "project").stdout
            det2 = run_cli("--repo", str(repo), "project").stdout
            self.assertEqual(det1, det2)

    def test_close_gate_in_real_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            head_tree = init_git_repo(repo)
            run_cli("--repo", str(repo), "init", "demo", "--activate")
            run_cli("--repo", str(repo), "pid", "add", "--pid", str(os.getpid()), "--cmd", "bg-worker")
            verify_path = repo / ".apiv" / "demo" / "verify.json"

            self.assertEqual(run_cli("--repo", str(repo), "close").returncode, 1)
            self.assertEqual(run_cli("--repo", str(repo), "phase", "close").returncode, 1)

            verify_path.write_text(
                json.dumps({"schema": 1, "verdict": "fail", "exit": 1, "treeSha": head_tree}),
                encoding="utf-8",
            )
            self.assertEqual(run_cli("--repo", str(repo), "close").returncode, 1)

            verify_path.write_text(
                json.dumps({"schema": 1, "verdict": "pass", "exit": 0, "treeSha": "0" * 40}),
                encoding="utf-8",
            )
            stale = run_cli("--repo", str(repo), "close")
            self.assertEqual(stale.returncode, 1)
            self.assertIn("stale verify.json treeSha", stale.stderr)

            verify_path.write_text(
                json.dumps({"schema": 1, "verdict": "pass", "exit": 0, "treeSha": head_tree}),
                encoding="utf-8",
            )
            (repo / "app.py").write_text("print('v2')\n", encoding="utf-8")
            dirty = run_cli("--repo", str(repo), "close")
            self.assertEqual(dirty.returncode, 1)
            self.assertIn("unstaged", dirty.stderr)

            git(repo, "add", "app.py")
            staged_mismatch = run_cli("--repo", str(repo), "close")
            self.assertEqual(staged_mismatch.returncode, 1)
            self.assertIn("stale verify.json treeSha", staged_mismatch.stderr)

            staged_tree = git(repo, "write-tree")
            verify_path.write_text(
                json.dumps({"schema": 1, "verdict": "pass", "exit": 0, "treeSha": staged_tree}),
                encoding="utf-8",
            )
            ok_staged = run_cli("--repo", str(repo), "phase", "close", "--json")
            self.assertEqual(ok_staged.returncode, 0, ok_staged.stderr)

            git(repo, "commit", "-m", "v2")
            committed_tree = git(repo, "rev-parse", "HEAD^{tree}")
            self.assertEqual(committed_tree, staged_tree)

            closed = run_cli("--repo", str(repo), "close", "--json")
            self.assertEqual(closed.returncode, 0, closed.stderr)
            cdata = json.loads(closed.stdout)
            self.assertEqual(cdata["phase"], "close")
            self.assertTrue(cdata["clearedActive"])
            self.assertEqual([p["pid"] for p in cdata["survivingPids"]], [os.getpid()])
            self.assertFalse((repo / ".apiv" / "active").exists())

    def test_close_non_git_requires_force_and_preserves_other_active_slug(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            run_cli("--repo", str(repo), "init", "one", "--activate")
            run_cli("--repo", str(repo), "init", "two")
            (repo / ".apiv" / "two" / "verify.json").write_text(
                json.dumps({"schema": 1, "verdict": "pass", "exit": 0, "treeSha": "abc"}),
                encoding="utf-8",
            )
            blocked = run_cli("--repo", str(repo), "close", "--slug", "two")
            self.assertEqual(blocked.returncode, 1)
            self.assertIn("not inside a git repository", blocked.stderr)

            forced = run_cli("--repo", str(repo), "close", "--slug", "two", "--force", "--json")
            self.assertEqual(forced.returncode, 0, forced.stderr)
            self.assertFalse(json.loads(forced.stdout)["clearedActive"])
            self.assertEqual(run_cli("--repo", str(repo), "active").stdout.strip(), "one")

    def test_bin_shim_works_through_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "apiv-link"
            link.symlink_to(APIV_BIN)
            res = subprocess.run([str(link), "--help"], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("usage: apiv", res.stdout)
            repo = Path(tmp) / "repo"
            repo.mkdir()
            missing_res = subprocess.run(
                [str(APIV_BIN), "active"],
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(missing_res.returncode, 1)
            init_res = subprocess.run(
                [str(link), "init", "smoke", "--activate", "--json"],
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(init_res.returncode, 0, init_res.stderr)
            self.assertEqual(json.loads(init_res.stdout)["slug"], "smoke")

    def test_slice_metadata_brief_project_board_and_strict_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            run_cli("--repo", str(repo), "init", "demo", "--goal", "ship fast", "--activate")

            bad_dep = run_cli("--repo", str(repo), "slice", "add", "--id", "1", "--name", "s1", "--depends-on", "1")
            self.assertEqual(bad_dep.returncode, 2)
            bad_owner = run_cli("--repo", str(repo), "slice", "add", "--id", "1", "--name", "s1", "--owner", "bad name")
            self.assertEqual(bad_owner.returncode, 2)

            s1 = run_cli(
                "--repo", str(repo), "slice", "add",
                "--id", "1", "--name", "auth", "--files", "src/auth.py", "--parallel", "yes", "--json",
            )
            self.assertEqual(s1.returncode, 0, s1.stderr)
            self.assertTrue(json.loads(s1.stdout)["slice"]["parallel"])

            missing_bar_brief = run_cli("--repo", str(repo), "brief", "--id", "1", "--json")
            self.assertEqual(missing_bar_brief.returncode, 1)
            self.assertEqual(json.loads(missing_bar_brief.stdout)["missing"], ["bar"])

            s2 = run_cli(
                "--repo", str(repo), "slice", "add",
                "--id", "2", "--name", "db",
                "--files", "src/db.py",
                "--bar", "python3 -m unittest tests/test_db.py",
                "--parallel", "yes",
                "--depends-on", "1",
                "--owner", "@S2-Db",
                "--worktree", "/tmp/wt-db",
                "--branch", "slice-2-db",
                "--json",
            )
            self.assertEqual(s2.returncode, 0, s2.stderr)
            s2_data = json.loads(s2.stdout)["slice"]
            self.assertEqual(s2_data["dependsOn"], [1])
            self.assertEqual(s2_data["owner"], "s2-db")

            brief = run_cli("--repo", str(repo), "brief", "--id", "2")
            self.assertEqual(brief.returncode, 0, brief.stderr)
            for token in ("@s2-db", "FILES: src/db.py", "BAR: python3 -m unittest tests/test_db.py", "no git", "DEPENDS_ON: 1", "@verifier [done] S2 green"):
                self.assertIn(token, brief.stdout)

            capped = run_cli("--repo", str(repo), "brief", "--id", "2", "--max-chars", "120")
            self.assertEqual(capped.returncode, 0, capped.stderr)
            self.assertLessEqual(len(capped.stdout), 121)
            self.assertIn("truncated", capped.stdout)

            proj_no_board = run_cli("--repo", str(repo), "project").stdout
            self.assertNotIn("board:", proj_no_board)

            run_cli("--repo", str(repo), "board", "init")
            run_cli("--repo", str(repo), "board", "post", "--from", "s2-db", "--text", "@verifier ready")
            proj_with_board = run_cli("--repo", str(repo), "project").stdout
            self.assertIn("board: head=1 agents=1 unanswered=1 (stalled)", proj_with_board)

            (repo / ".apiv" / "demo" / "plan.md").write_text(GOOD_PLAN, encoding="utf-8")
            self.assertEqual(run_cli("--repo", str(repo), "check", "--enforce").returncode, 0)
            self.assertEqual(run_cli("--repo", str(repo), "check", "--enforce", "--strict").returncode, 1)

    def test_flat_plan_reuse_and_verify_pass_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            head_tree = init_git_repo(repo)
            flat_plan = repo / ".apiv" / "demo.md"
            flat_plan.parent.mkdir(parents=True, exist_ok=True)
            flat_plan.write_text(GOOD_PLAN, encoding="utf-8")

            init_res = run_cli("--repo", str(repo), "init", "demo", "--activate", "--json")
            self.assertEqual(init_res.returncode, 0, init_res.stderr)
            self.assertFalse((repo / ".apiv" / "demo" / "plan.md").exists())
            self.assertIn(".apiv/demo.md", json.loads(init_res.stdout)["state"]["next"])

            self.assertEqual(run_cli("--repo", str(repo), "check", "--enforce").returncode, 0)
            self.assertEqual(run_cli("--repo", str(repo), "phase", "implement").returncode, 0)

            shared_verify = repo / ".verify" / "pass.json"
            shared_verify.parent.mkdir(parents=True, exist_ok=True)
            shared_verify.write_text(
                json.dumps({"schema": 1, "verdict": "pass", "exit": 0, "treeSha": "0" * 40}),
                encoding="utf-8",
            )
            stale = run_cli("--repo", str(repo), "close")
            self.assertEqual(stale.returncode, 1)
            self.assertIn("stale verify.json treeSha", stale.stderr)

            shared_verify.write_text(
                json.dumps({"schema": 1, "verdict": "pass", "exit": 0, "treeSha": head_tree}),
                encoding="utf-8",
            )
            ok = run_cli("--repo", str(repo), "close", "--json")
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertEqual(json.loads(ok.stdout)["verify"]["verifyPath"], str(shared_verify))


if __name__ == "__main__":
    unittest.main()
