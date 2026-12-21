from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[1] / "hooks"
DISPATCH = HOOKS / "git_hook_dispatch.py"
INSTALL = HOOKS / "install.py"


def run(
    cmd: list[str], cwd: Path, env: dict | None = None, input_text: str | None = None
) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    kwargs = {"input": input_text} if input_text is not None else {}
    return subprocess.run(
        cmd, cwd=cwd, env=merged, capture_output=True, text=True, **kwargs
    )


def write_exec(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    os.chmod(path, 0o755)


class HookDispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.assertTrue(run(["git", "init", "-q"], self.repo).returncode == 0)
        self.assertTrue(run(["git", "config", "user.email", "test@example.invalid"], self.repo).returncode == 0)
        self.assertTrue(run(["git", "config", "user.name", "Test"], self.repo).returncode == 0)
        os.chmod(DISPATCH, 0o755)
        self.hooks_dir = self.root / "global-hooks"
        self.hooks_dir.mkdir()
        self.hook = self.hooks_dir / "pre-commit"
        self.hook.symlink_to(DISPATCH)
        run(["git", "config", "core.hooksPath", str(self.hooks_dir)], self.repo)
        self.marker = self.root / "events.log"

    def append_marker(self, text: str) -> None:
        with self.marker.open("a", encoding="utf-8") as handle:
            handle.write(text + "\n")

    def stage_dummy(self) -> None:
        (self.repo / "dummy.txt").write_text("x\n", encoding="utf-8")
        run(["git", "add", "dummy.txt"], self.repo)

    def test_local_hook_runs_before_adapter_and_commit_succeeds(self) -> None:
        write_exec(
            self.repo / ".git" / "hooks" / "pre-commit",
            "#!/usr/bin/env bash\necho local >> \"$MARKER\"\n",
        )
        adapter = self.repo / "scripts" / "drift-fix"
        write_exec(
            adapter,
            "#!/usr/bin/env python3\n"
            "import os, pathlib, sys\n"
            "p = pathlib.Path(os.environ['MARKER'])\n"
            "with p.open('a') as fh:\n"
            "    fh.write('adapter:' + os.environ.get('DRIFT_GUARD_HOOK', '') + '\\n')\n",
        )
        self.stage_dummy()
        proc = run(["git", "commit", "-m", "test commit"], self.repo, {"MARKER": str(self.marker)})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.marker.read_text(encoding="utf-8").splitlines(), ["local", "adapter:pre-commit"])
        self.assertEqual(run(["git", "rev-list", "--count", "HEAD"], self.repo).stdout.strip(), "1")

    def test_local_hook_failure_blocks_before_adapter(self) -> None:
        write_exec(
            self.repo / ".git" / "hooks" / "pre-commit",
            "#!/usr/bin/env bash\necho local >> \"$MARKER\"\nexit 7\n",
        )
        adapter = self.repo / "scripts" / "drift-fix"
        write_exec(
            adapter,
            "#!/usr/bin/env bash\necho adapter >> \"$MARKER\"\n",
        )
        self.stage_dummy()
        proc = run(["git", "commit", "-m", "test commit"], self.repo, {"MARKER": str(self.marker)})
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(self.marker.read_text(encoding="utf-8").splitlines(), ["local"])
        self.assertEqual(run(["git", "rev-list", "--count", "HEAD"], self.repo).returncode, 128)

    def test_adapter_failure_blocks_commit(self) -> None:
        adapter = self.repo / "scripts" / "drift-fix"
        write_exec(
            adapter,
            "#!/usr/bin/env bash\necho 'drift remains' >&2\nexit 1\n",
        )
        self.stage_dummy()
        proc = run(["git", "commit", "-m", "test commit"], self.repo)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("drift remains", proc.stderr)
        self.assertIn("drift guard blocked this pre-commit", proc.stderr)
        self.assertEqual(run(["git", "rev-list", "--count", "HEAD"], self.repo).returncode, 128)

    def test_skip_env_keeps_local_hook_but_skips_adapter(self) -> None:
        write_exec(
            self.repo / ".git" / "hooks" / "pre-commit",
            "#!/usr/bin/env bash\necho local >> \"$MARKER\"\n",
        )
        adapter = self.repo / "scripts" / "drift-fix"
        write_exec(
            adapter,
            "#!/usr/bin/env bash\necho adapter >> \"$MARKER\"\nexit 1\n",
        )
        self.stage_dummy()
        proc = run(
            ["git", "commit", "-m", "test commit"],
            self.repo,
            {"MARKER": str(self.marker), "DRIFT_GUARD_SKIP": "1"},
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.marker.read_text(encoding="utf-8").splitlines(), ["local"])

    def test_pre_push_chains_args_and_uses_check_only(self) -> None:
        push_hook = self.hooks_dir / "pre-push"
        push_hook.symlink_to(DISPATCH)
        write_exec(
            self.repo / ".git" / "hooks" / "pre-push",
            "#!/usr/bin/env bash\nprintf 'local-pre-push %s\\n' \"$*\" >> \"$MARKER\"\n",
        )
        adapter = self.repo / "scripts" / "drift-fix"
        write_exec(
            adapter,
            "#!/usr/bin/env python3\n"
            "import os, pathlib\n"
            "p = pathlib.Path(os.environ['MARKER'])\n"
            "with p.open('a') as fh:\n"
            "    fh.write('adapter:' + os.environ.get('DRIFT_GUARD_HOOK', '') + ':' + os.environ.get('DRIFT_GUARD_CHECK_ONLY', '') + '\\n')\n",
        )
        proc = run(
            [str(push_hook), "origin", "https://example.invalid/repo.git"],
            self.repo,
            {"MARKER": str(self.marker)},
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(
            self.marker.read_text(encoding="utf-8").splitlines(),
            [
                "local-pre-push origin https://example.invalid/repo.git",
                "adapter:pre-push:1",
            ],
        )

    def test_readme_config_fallback_invokes_checker(self) -> None:
        checker = self.root / "readme-check"
        write_exec(
            checker,
            "#!/usr/bin/env python3\n"
            "import sys\n"
            "print('fallback:' + ' '.join(sys.argv[1:]))\n"
            "sys.exit(0)\n",
        )
        (self.repo / "readme-check.json").write_text("{}", encoding="utf-8")
        env = {"PATH": f"{self.root}{os.pathsep}{os.environ.get('PATH', '')}"}
        proc = run([str(self.hook)], self.repo, env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("fallback:--config", proc.stdout)

    def test_no_adapter_is_noop(self) -> None:
        proc = run([str(self.hook)], self.repo)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_secret_guard_blocks_staged_token(self) -> None:
        (self.repo / "leak.txt").write_text(
            "token ghp_" + "A" * 36 + "\n", encoding="utf-8"
        )
        run(["git", "add", "leak.txt"], self.repo)
        proc = run(["git", "commit", "-m", "test commit"], self.repo)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("secret-guard", proc.stderr)
        self.assertIn("leak.txt", proc.stderr)
        self.assertEqual(run(["git", "rev-list", "--count", "HEAD"], self.repo).returncode, 128)

    def test_pre_push_secret_guard_blocks_scrubbed_history(self) -> None:
        (self.repo / "leak.txt").write_text(
            "token ghp_" + "A" * 36 + "\n", encoding="utf-8"
        )
        run(["git", "add", "leak.txt"], self.repo)
        run(["git", "-c", "core.hooksPath=/dev/null", "commit", "-m", "add secret"], self.repo)
        run(["git", "rm", "-q", "leak.txt"], self.repo)
        run(["git", "-c", "core.hooksPath=/dev/null", "commit", "-m", "remove secret"], self.repo)
        local_sha = run(["git", "rev-parse", "HEAD"], self.repo).stdout.strip()
        push_hook = self.hooks_dir / "pre-push"
        push_hook.symlink_to(DISPATCH)
        proc = run(
            [str(push_hook), "origin", "https://example.invalid/repo.git"],
            self.repo,
            input_text=(
                f"refs/heads/main {local_sha} refs/heads/main {'0' * 40}\n"
            ),
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("secret-guard", proc.stderr)
        self.assertIn("leak.txt", proc.stderr)

    def test_secret_guard_reports_nested_secret_path(self) -> None:
        nested = self.repo / "sub"
        nested.mkdir()
        (nested / "nested.env").write_text("A=1\n", encoding="utf-8")
        run(["git", "add", "sub/nested.env"], self.repo)
        proc = run(["git", "commit", "-m", "test commit"], self.repo)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("sub/nested.env", proc.stderr)

    def test_secret_guard_allows_clean_staged_file(self) -> None:
        self.stage_dummy()
        proc = run(["git", "commit", "-m", "test commit"], self.repo)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(run(["git", "rev-list", "--count", "HEAD"], self.repo).stdout.strip(), "1")

    def test_installer_creates_symlinks_and_refuses_foreign_hook(self) -> None:
        hooks_dir = self.root / "installed-hooks"
        proc = run(
            [sys.executable, str(INSTALL), "--hooks-dir", str(hooks_dir), "--no-config"],
            self.root,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for name in ("pre-commit", "pre-push", "commit-msg"):
            link = hooks_dir / name
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.resolve(), DISPATCH.resolve())
        foreign = hooks_dir / "pre-commit"
        foreign.unlink()
        foreign.write_text("#!/bin/sh\necho custom\n", encoding="utf-8")
        proc = run(
            [sys.executable, str(INSTALL), "--hooks-dir", str(hooks_dir), "--no-config"],
            self.root,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("refusing to overwrite foreign hook", proc.stderr)


if __name__ == "__main__":
    unittest.main()
