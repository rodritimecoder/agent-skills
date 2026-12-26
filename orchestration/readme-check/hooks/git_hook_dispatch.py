#!/usr/bin/env python3
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

DRIFT_HOOKS = {"pre-commit", "pre-push"}
SECRET_HOOKS = {"pre-commit", "pre-push"}
TRUTHY = {"1", "true", "yes", "on"}
GUARD_SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "github-architect"
    / "scripts"
    / "publication_guard.py"
)


def _is_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def _hook_name() -> str:
    return os.environ.get("DRIFT_GUARD_HOOK_NAME") or Path(sys.argv[0]).name


def _git(root: Path | None, *args: str) -> subprocess.CompletedProcess[str]:
    cmd = ["git"]
    if root is not None:
        cmd += ["-C", str(root)]
    cmd += list(args)
    return subprocess.run(cmd, capture_output=True, text=True)


def _repo_root() -> Path | None:
    proc = _git(None, "rev-parse", "--show-toplevel")
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return Path(proc.stdout.strip())


def _local_hooks_dir(root: Path) -> Path | None:
    proc = _git(root, "rev-parse", "--git-common-dir")
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    common = Path(proc.stdout.strip())
    if not common.is_absolute():
        common = (root / common).resolve()
    return common / "hooks"


def _chain_local_hook(root: Path, hooks_dir: Path, hook: str) -> int:
    local = hooks_dir / hook
    if not _is_executable(local):
        return 0
    try:
        if os.path.realpath(local) == os.path.realpath(__file__):
            return 0
    except OSError:
        pass
    env = os.environ.copy()
    env["DRIFT_GUARD_CHAINED"] = "1"
    proc = subprocess.run([str(local), *sys.argv[1:]], cwd=root, env=env)
    return proc.returncode


def _adapter_for(root: Path) -> list[str] | None:
    for rel in ("scripts/drift-fix", "drift-fix", "drift-guard", "readme-check"):
        candidate = root / rel
        if _is_executable(candidate):
            return [str(candidate)]
    config = root / "readme-check.json"
    if config.is_file():
        for directory in os.environ.get("PATH", "").split(os.pathsep):
            if not directory:
                continue
            checker = Path(directory) / "readme-check"
            if _is_executable(checker):
                return [str(checker), "--config", str(config)]
    return None


def _run_drift_adapter(root: Path, hook: str) -> int:
    if os.environ.get("DRIFT_GUARD_SKIP", "").strip().lower() in TRUTHY:
        return 0
    adapter = _adapter_for(root)
    if adapter is None:
        return 0
    env = os.environ.copy()
    env["DRIFT_GUARD_HOOK"] = hook
    env["DRIFT_GUARD_REPO"] = str(root)
    if hook == "pre-push":
        env["DRIFT_GUARD_CHECK_ONLY"] = "1"
    proc = subprocess.run(adapter, cwd=root, env=env)
    if proc.returncode != 0:
        print(
            f"drift-guard: {root.name} drift guard blocked this {hook}; fix the findings above.",
            file=sys.stderr,
        )
    return proc.returncode


def _load_guard():
    import importlib.util

    spec = importlib.util.spec_from_file_location("publication_guard", GUARD_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _report_blocked(findings: list) -> int:
    blocked = [f for f in findings if f.get("severity") == "block"]
    if not blocked:
        return 0
    print("🛡️  [secret-guard] blocked files from this git operation:", file=sys.stderr)
    for finding in blocked:
        print(f"   ❌ {finding['path']} — {finding['detail']}", file=sys.stderr)
    return 2


def _read_push_refs() -> list:
    if sys.stdin is None or sys.stdin.isatty():
        return []
    refs = []
    for line in sys.stdin:
        parts = line.split()
        if len(parts) >= 4:
            refs.append((parts[1], parts[3]))
    return refs


def _secret_guard(root: Path, hook: str) -> int:
    if not GUARD_SCRIPT.is_file():
        print(f"secret-guard: missing {GUARD_SCRIPT}; failing closed.", file=sys.stderr)
        return 1
    try:
        guard = _load_guard()
        if hook == "pre-commit":
            return _report_blocked(guard.scan_git_index(root))
        refs = _read_push_refs()
        if refs:
            remote_name = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else None
            findings = []
            for local_sha, remote_sha in refs:
                findings.extend(guard.scan_git_push(root, local_sha, remote_sha, remote_name=remote_name))
            return _report_blocked(findings)
        base = None
        for candidate in ("@{upstream}", "origin/main", "origin/master"):
            if _git(root, "rev-parse", "--verify", "--quiet", candidate).returncode == 0:
                base = candidate
                break
        if base is None:
            return 0
        return _report_blocked(guard.scan_git_range(root, base, "HEAD"))
    except RuntimeError as exc:
        print(f"secret-guard: {exc}; failing closed.", file=sys.stderr)
        return 1


def main() -> int:
    hook = _hook_name()
    if hook.endswith(".py"):
        return 0
    root = _repo_root()
    if root is None:
        return 0
    hooks_dir = _local_hooks_dir(root)
    if hooks_dir is not None:
        rc = _chain_local_hook(root, hooks_dir, hook)
        if rc != 0:
            return rc
    rc = 0
    if hook in DRIFT_HOOKS:
        rc = _run_drift_adapter(root, hook)
        if rc != 0:
            return rc
    if hook in SECRET_HOOKS:
        return _secret_guard(root, hook)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
