#!/usr/bin/env python3
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

DRIFT_HOOKS = {"pre-commit", "pre-push"}
TRUTHY = {"1", "true", "yes", "on"}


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
            f"drift-guard: {root.name} drift guard blocked this {hook}; fix the findings above "
            "(explicit bypass only: DRIFT_GUARD_SKIP=1 with --no-verify).",
            file=sys.stderr,
        )
    return proc.returncode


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
    if hook not in DRIFT_HOOKS:
        return 0
    return _run_drift_adapter(root, hook)


if __name__ == "__main__":
    raise SystemExit(main())
