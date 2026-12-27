from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import tempfile
from pathlib import Path

from verify_common import (
    Dependency,
    EXIT_DEPENDENCY,
    EXIT_FAIL,
    EXIT_PASS,
    _rel,
)
from verify_forge import PROTECTED_PARTS, PROTECTED_SUFFIXES


def _get_default_gate(pass_path, artifacts):
    import verify
    return verify.run_pass(verify.load_pass(pass_path), out_dir=artifacts)


def _fresh_bytecode_env(pycache_dir: str) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPYCACHEPREFIX"] = pycache_dir
    return env


def _cmd_gate(cmd: str, root: Path, env: dict[str, str] | None = None):
    def _run():
        proc = subprocess.run(shlex.split(cmd), cwd=str(root), env=env, capture_output=True, text=True)
        if proc.returncode == 0:
            return {"verdict": "pass", "exit": EXIT_PASS, "failed": []}
        if proc.returncode == EXIT_DEPENDENCY:
            return {"verdict": "error", "exit": EXIT_DEPENDENCY, "failed": ["cmd"], "detail": proc.stderr[-300:]}
        return {"verdict": "fail", "exit": EXIT_FAIL, "failed": ["cmd"], "detail": (proc.stdout + proc.stderr)[-300:]}
    return _run


def _run_reload(reload_cmd: str | None, root: Path, env: dict[str, str] | None = None) -> None:
    if not reload_cmd:
        return
    proc = subprocess.run(shlex.split(reload_cmd), cwd=str(root), env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise Dependency(f"reload command failed ({proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _guard_target(root: Path, target: Path) -> Path:
    path = (root / target).resolve() if not target.is_absolute() else target.resolve()
    if path != root and root not in path.parents:
        raise Dependency(f"{path} is outside the repository at {root}")
    if PROTECTED_PARTS & set(path.parts):
        raise Dependency(f"{path} is a protected path; a control run does not edit it")
    if path.name.startswith(".env") or path.suffix in PROTECTED_SUFFIXES:
        raise Dependency(f"{path} looks like a credential file; refusing to mutate it")
    return path


def control(repo: Path, target: Path, find: str, replace: str,
            pass_file: Path = Path(".verify/pass.json"), out_dir: Path | None = None,
            runner=None, reload_cmd: str | None = None, cmd: str | None = None) -> dict:
    """Break target with find->replace, assert the gate fails red (not exit 3), restore bytes, and assert green."""
    root = Path(repo).resolve()
    path = _guard_target(root, target)
    if not path.is_file():
        raise Dependency(f"no file at {path}")
    original = path.read_bytes()
    before = hashlib.sha256(original).hexdigest()
    text = original.decode(errors="ignore")
    count = text.count(find)
    if count != 1:
        raise Dependency(f"the find string occurs {count} times in {path}; the control needs exactly one")
    if find == replace:
        raise Dependency("find and replace are identical; nothing would be broken")
    artifacts = out_dir or (root / ".verify" / "artifacts")
    pass_path = pass_file if pass_file.is_absolute() else root / pass_file

    red: dict = {}
    green: dict = {}
    with tempfile.TemporaryDirectory(prefix="verify-control-pycache-") as pycache_dir:
        fresh_env = _fresh_bytecode_env(pycache_dir)
        gate = runner or (_cmd_gate(cmd, root, env=fresh_env) if cmd else (lambda: _get_default_gate(pass_path, artifacts)))
        try:
            path.write_text(text.replace(find, replace, 1))
            _run_reload(reload_cmd, root, env=fresh_env)
            red = gate()
        finally:
            path.write_bytes(original)
            _run_reload(reload_cmd, root, env=fresh_env)

        restored = _sha256(path) == before
        if restored:
            green = gate()

    red_exit = red.get("exit")
    red_dep_error = red_exit == EXIT_DEPENDENCY or red.get("verdict") == "error"
    red_seen = (not red_dep_error) and (red_exit == EXIT_FAIL or red.get("verdict") == "fail")
    green_seen = green.get("verdict") == "pass" and green.get("exit") == EXIT_PASS
    if not restored or not red_seen or not green_seen:
        verdict, exit_code = "fail", EXIT_FAIL
    else:
        verdict, exit_code = "pass", EXIT_PASS

    if verdict == "pass":
        detail = "the gate was seen failing on the mutation and passing after the exact restore"
    elif red_dep_error:
        detail = "mutation caused a dependency or syntax error (exit 3), not a failing assertion"
    elif not red_seen:
        detail = "the gate stayed green on a broken feature"
    elif not restored:
        detail = "the file was not restored byte for byte"
    else:
        detail = "the gate did not pass after the restore"

    report = {
        "verdict": verdict,
        "exit": exit_code,
        "target": _rel(path, root),
        "find": find,
        "replace": replace,
        "sha256_before": before,
        "sha256_after": _sha256(path),
        "restored": restored,
        "red": {"verdict": red.get("verdict"), "exit": red.get("exit"), "failed": red.get("failed", [])},
        "green": {"verdict": green.get("verdict"), "exit": green.get("exit")},
        "detail": detail,
    }
    artifacts.mkdir(parents=True, exist_ok=True)
    (artifacts / "control.json").write_text(json.dumps(report, indent=2, sort_keys=True))
    return report
