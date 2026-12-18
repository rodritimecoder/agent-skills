"""Controls for hook_audit.py, installer refuse-clobber, and the kill-9 gate.

Run: python3 -m unittest discover -s glitch-cat/guard-hooks/tests -p 'test_*.py'
Installers are only ever run inside temp git repos created here — never
against this repo's real .git/hooks. Every guard subprocess inherits a
scratch GUARD_AUDIT_LOG, so no run appends to the machine ledger.
"""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
BIN = SKILL_DIR / "bin" / "guard-hooks"
PY_GUARD = SKILL_DIR / "scripts" / "guard.py"
HOOK_AUDIT = SKILL_DIR / "scripts" / "hook_audit.py"

os.environ["GUARD_AUDIT_LOG"] = "/tmp/opencode/gh-test-hook-audit-ledger.jsonl"


def run(argv, cwd=None, ledger=None):
    env = dict(os.environ)
    if ledger is not None:
        env["GUARD_AUDIT_LOG"] = str(ledger)
    return subprocess.run(argv, capture_output=True, text=True, cwd=cwd, env=env)


PREFIX_CONFIG = {
    "protected_files": ["KeepMD", "keep.md", "STATE.md", "*.pem", "*.key"],
    "forbidden_commands": [],
    "path_tiers": [
        {
            "name": "protected",
            "match": ["AGENTS.md", "CONTEXT.md", "STATE.md", "ports.json", "ports.py"],
            "decision": "deny",
        }
    ],
}

PREFIX_GUARD_PY = '''\
import argparse


def install_git_hook(repo_dir=None, stamp=False):
    pre_commit_file = hooks_dir / "pre-commit"
    pre_commit_file.write_text("python3 /run/media/rodri/AI/skills/guard-hooks/guard_hooks.py check-staged\\n")
    if stamp:
        commit_msg_file = hooks_dir / "commit-msg"
        commit_msg_file.write_text("guard-hooks check-stamp\\n")
    return 0


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd")
    inst = sub.add_parser("install-git-hook")
    inst.add_argument("--comments", action="store_true")
    inst.add_argument("--stamp", action="store_true")
    args = parser.parse_args()
    if args.cmd == "install-git-hook":
        install_git_hook(stamp=args.stamp)
'''

FIXED_GUARD_PY = '''\
import argparse


def install_git_hook(repo_dir=None, stamp=False, comments=False):
    pre_commit_file = hooks_dir / "pre-commit"
    hook_script = "guard-hooks check-staged\\n"
    if pre_commit_file.exists() and pre_commit_file.read_text() != hook_script:
        return 1
    pre_commit_file.write_text(hook_script)
    if stamp:
        commit_msg_file = hooks_dir / "commit-msg"
        msg_script = "guard-hooks check-stamp\\n"
        if commit_msg_file.exists() and commit_msg_file.read_text() != msg_script:
            return 1
        commit_msg_file.write_text(msg_script)
    return 0


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd")
    inst = sub.add_parser("install-git-hook")
    inst.add_argument("--comments", action="store_true")
    inst.add_argument("--stamp", action="store_true")
    args = parser.parse_args()
    if args.cmd == "install-git-hook":
        install_git_hook(comments=args.comments, stamp=args.stamp)
'''

PREFIX_MAIN_RS = """\
fn install_git_hook(comments: bool, stamp: bool) -> i32 {
    let pre_commit_file = hooks_dir.join("pre-commit");
    let _ = fs::write(&pre_commit_file, "guard-hooks check-staged");
    if stamp {
        let commit_msg_file = hooks_dir.join("commit-msg");
        let _ = fs::write(&commit_msg_file, "guard-hooks check-stamp");
    }
    0
}
"""

FIXED_MAIN_RS = """\
fn install_git_hook(comments: bool, stamp: bool) -> i32 {
    let pre_commit_file = hooks_dir.join("pre-commit");
    let hook_script = "guard-hooks check-staged";
    if pre_commit_file.exists() {
        match fs::read_to_string(&pre_commit_file) {
            Ok(existing) if existing != hook_script => return 1,
            _ => {}
        }
    }
    let _ = fs::write(&pre_commit_file, hook_script);
    if stamp {
        let commit_msg_file = hooks_dir.join("commit-msg");
        let msg_script = "guard-hooks check-stamp";
        if commit_msg_file.exists() {
            match fs::read_to_string(&commit_msg_file) {
                Ok(existing) if existing != msg_script => return 1,
                _ => {}
            }
        }
        let _ = fs::write(&commit_msg_file, msg_script);
    }
    0
}
"""

PREFIX_SKILL_MD = "\n".join([
    "---",
    "name: guard-hooks",
    'compatibility: "Requires git to install the pre-commit and pre-push hooks."',
    "---",
    "",
    "# Guard Hooks",
    "",
])

FIXED_SKILL_MD = "\n".join([
    "---",
    "name: guard-hooks",
    'compatibility: "Requires git to install the pre-commit hook and the optional commit-msg hook."',
    "---",
    "",
    "# Guard Hooks",
    "",
])


def build_temp_root(base: Path, *, fixed: bool) -> Path:
    root = base / ("fixed" if fixed else "prefix")
    (root / "scripts").mkdir(parents=True)
    (root / "guard-rs" / "src").mkdir(parents=True)
    (root / "hooks").mkdir(parents=True)

    config = json.loads(json.dumps(PREFIX_CONFIG))
    if fixed:
        config["protected_files"] += ["AGENTS.md", "CONTEXT.md", "ports.json", "ports.py"]
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    (root / "scripts" / "guard.py").write_text(FIXED_GUARD_PY if fixed else PREFIX_GUARD_PY, encoding="utf-8")
    (root / "guard-rs" / "src" / "main.rs").write_text(FIXED_MAIN_RS if fixed else PREFIX_MAIN_RS, encoding="utf-8")
    (root / "SKILL.md").write_text(FIXED_SKILL_MD if fixed else PREFIX_SKILL_MD, encoding="utf-8")
    (root / "hooks" / "pre-commit").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    (root / "hooks" / "commit-msg").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    return root


class HookAuditControl(unittest.TestCase):
    def test_real_skill_dir_passes(self):
        proc = run(["python3", str(HOOK_AUDIT), "--json"], cwd=str(SKILL_DIR))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"], payload.get("conflicts"))
        self.assertEqual(payload["conflicts"], [])
        writers = payload["inventory"]["hook_points"]
        for point in ("pre-commit", "commit-msg"):
            self.assertIn("guard.py install_git_hook", writers[point]["writers"], point)
            self.assertIn("main.rs install_git_hook", writers[point]["writers"], point)

    def test_prefix_shaped_temp_root_fails_with_named_conflicts(self):
        with tempfile.TemporaryDirectory(prefix="hook_audit_prefix_") as tmp:
            root = build_temp_root(Path(tmp), fixed=False)
            proc = run(["python3", str(HOOK_AUDIT), "--root", str(root), "--json"])
            self.assertEqual(proc.returncode, 1, proc.stdout)
            payload = json.loads(proc.stdout)
            ids = {c["id"] for c in payload["conflicts"]}
            for name in ("AGENTS.md", "CONTEXT.md", "ports.json", "ports.py"):
                self.assertIn(f"governance-critical-missing:{name}", ids)
            for expected in (
                "unconditional-overwrite:guard.py:pre-commit",
                "unconditional-overwrite:guard.py:commit-msg",
                "unconditional-overwrite:main.rs:pre-commit",
                "unconditional-overwrite:main.rs:commit-msg",
                "hardcoded-absolute-path:guard.py",
                "comments-parsed-not-passed:guard.py",
                "pre-push-claimed-not-written",
            ):
                self.assertIn(expected, ids, sorted(ids))

    def test_fixed_shaped_temp_root_passes(self):
        with tempfile.TemporaryDirectory(prefix="hook_audit_fixed_") as tmp:
            root = build_temp_root(Path(tmp), fixed=True)
            proc = run(["python3", str(HOOK_AUDIT), "--root", str(root), "--json"])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_usage_error_exit_2(self):
        proc = run(["python3", str(HOOK_AUDIT), "--root", "/nonexistent/hook-audit-root"])
        self.assertEqual(proc.returncode, 2)


SENTINEL = "#!/bin/sh\n# sentinel hook: installers must not clobber this\n"


def make_temp_repo(base: Path, name: str) -> Path:
    repo = base / name
    repo.mkdir(parents=True)
    proc = subprocess.run(["git", "init", "-q", "."], cwd=str(repo), capture_output=True, text=True)
    assert proc.returncode == 0, f"git init failed: {proc.stderr}"
    return repo


def write_hook(repo: Path, hook_name: str, content: str) -> Path:
    hook = repo / ".git" / "hooks" / hook_name
    hook.write_text(content, encoding="utf-8")
    hook.chmod(0o755)
    return hook


def install_via(impl: str, repo: Path, *extra: str) -> subprocess.CompletedProcess:
    if impl == "py":
        argv = ["python3", str(PY_GUARD), "install-git-hook", *extra]
    else:
        argv = [str(BIN), "install-git-hook", *extra]
    return run(argv, cwd=str(repo))


class InstallerRefuseClobberControl(unittest.TestCase):
    def test_differing_pre_commit_preserved_both_impls(self):
        for impl in ("py", "rust"):
            with self.subTest(impl=impl), tempfile.TemporaryDirectory(prefix="gh_install_") as tmp:
                repo = make_temp_repo(Path(tmp), "repo")
                hook = write_hook(repo, "pre-commit", SENTINEL)
                proc = install_via(impl, repo)
                self.assertNotEqual(proc.returncode, 0, f"{impl}: differing hook must refuse")
                self.assertIn("pre-commit", proc.stderr, f"{impl}: error must name the file: {proc.stderr}")
                self.assertEqual(hook.read_text(encoding="utf-8"), SENTINEL, f"{impl}: sentinel must be byte-identical")

    def test_differing_commit_msg_preserved_both_impls(self):
        for impl in ("py", "rust"):
            with self.subTest(impl=impl), tempfile.TemporaryDirectory(prefix="gh_install_") as tmp:
                repo = make_temp_repo(Path(tmp), "repo")
                hook = write_hook(repo, "commit-msg", SENTINEL)
                proc = install_via(impl, repo, "--stamp")
                self.assertNotEqual(proc.returncode, 0, f"{impl}: differing commit-msg must refuse")
                self.assertIn("commit-msg", proc.stderr, f"{impl}: error must name the file: {proc.stderr}")
                self.assertEqual(hook.read_text(encoding="utf-8"), SENTINEL)

    def test_identical_reinstall_is_success_noop_both_impls(self):
        for impl in ("py", "rust"):
            with self.subTest(impl=impl), tempfile.TemporaryDirectory(prefix="gh_install_") as tmp:
                repo = make_temp_repo(Path(tmp), "repo")
                first = install_via(impl, repo, "--stamp")
                self.assertEqual(first.returncode, 0, first.stderr)
                hook = repo / ".git" / "hooks" / "pre-commit"
                installed = hook.read_bytes()
                second = install_via(impl, repo, "--stamp")
                self.assertEqual(second.returncode, 0, f"{impl}: identical reinstall must succeed: {second.stderr}")
                self.assertEqual(hook.read_bytes(), installed, f"{impl}: identical reinstall must not change content")

    def test_empty_hooks_installs_and_comments_plumbing(self):
        for impl in ("py", "rust"):
            with self.subTest(impl=impl), tempfile.TemporaryDirectory(prefix="gh_install_") as tmp:
                repo = make_temp_repo(Path(tmp), "repo")
                proc = install_via(impl, repo, "--comments")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                body = (repo / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8")
                self.assertIn("guard-hooks check-comments", body, f"{impl}: --comments must reach the hook body")
                self.assertNotIn("guard-hooks check-staged", body)
                self.assertNotIn("/run/media/", body, f"{impl}: hook body must not pin an absolute path")


KILL_DENY = [
    "kill -9 123",
    "kill -SIGKILL 123",
    "kill -s 9 123",
    "kill --signal 9 123",
    "pkill -9 foo",
    "pkill -SIGKILL foo",
    "pkill -s 9 foo",
    "pkill --signal 9 foo",
]

KILL_ALLOW = [
    "kill -TERM 123",
    "kill %1",
]


class KillGateControl(unittest.TestCase):
    def check_both(self, command: str, ledger: Path) -> tuple[int, int]:
        rust = run([str(BIN), "check", "--", command], cwd=str(SKILL_DIR), ledger=ledger)
        py = run(["python3", str(PY_GUARD), "check", "--", command], cwd=str(SKILL_DIR), ledger=ledger)
        return rust.returncode, py.returncode

    def test_sigkill_forms_denied(self):
        with tempfile.TemporaryDirectory(prefix="gh_kill_") as tmp:
            ledger = Path(tmp) / "ledger.jsonl"
            for command in KILL_DENY:
                with self.subTest(command=command):
                    rc_rust, rc_py = self.check_both(command, ledger)
                    self.assertEqual(rc_rust, 1, f"rust gate must deny: {command}")
                    self.assertEqual(rc_py, 1, f"python gate must deny: {command}")

    def test_sigterm_and_job_control_allowed(self):
        with tempfile.TemporaryDirectory(prefix="gh_kill_") as tmp:
            ledger = Path(tmp) / "ledger.jsonl"
            for command in KILL_ALLOW:
                with self.subTest(command=command):
                    rc_rust, rc_py = self.check_both(command, ledger)
                    self.assertEqual(rc_rust, 0, f"rust gate must allow: {command}")
                    self.assertEqual(rc_py, 0, f"python gate must allow: {command}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
