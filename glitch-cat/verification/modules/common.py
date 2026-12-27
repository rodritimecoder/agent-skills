from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_DEPENDENCY = 3
EXIT_PARTIAL = 4

PROTECTED_DIRS = frozenset({".git", ".verify", "node_modules"})
PROTECTED_SUFFIXES = frozenset({".pem", ".key"})

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class UsageError(Exception):
    exit_code = EXIT_USAGE


class DependencyError(Exception):
    exit_code = EXIT_DEPENDENCY


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=".tmp-",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    atomic_write_text(path, json.dumps(payload, indent=2) + "\n")


def safe_name(value: str, max_len: int = 64) -> str:
    cleaned = _SAFE_NAME_RE.sub("-", value.strip()).strip(".-")
    if not cleaned:
        return "check"
    return cleaned[:max_len]


def rel_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)


def truncate_text(text: str, limit: int = 400) -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def json_lookup(data: Any, dotted_path: str) -> tuple[bool, Any]:
    if not dotted_path:
        return False, None
    current = data
    for part in dotted_path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list):
            if not part.isdigit():
                return False, None
            index = int(part)
            if index < 0 or index >= len(current):
                return False, None
            current = current[index]
        else:
            return False, None
    return True, current


def values_equal(actual: Any, expected: Any) -> bool:
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    return actual == expected


def _run_git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise DependencyError("git binary not found on PATH") from exc


def is_git_repo(repo: Path) -> bool:
    proc = _run_git(repo, ["rev-parse", "--is-inside-work-tree"])
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def git_has_head(repo: Path) -> bool:
    proc = _run_git(repo, ["rev-parse", "--verify", "HEAD"])
    return proc.returncode == 0


def git_has_staged_changes(repo: Path) -> bool:
    if not git_has_head(repo):
        proc = _run_git(repo, ["ls-files", "--cached"])
        return proc.returncode == 0 and bool(proc.stdout.strip())
    proc = _run_git(repo, ["diff", "--cached", "--quiet"])
    return proc.returncode == 1


def git_has_unstaged_changes(repo: Path) -> bool:
    proc = _run_git(repo, ["diff", "--quiet"])
    return proc.returncode == 1


def git_tree_sha(repo: Path, mode: str = "head") -> str | None:
    if not is_git_repo(repo):
        return None
    resolved_mode = mode
    if mode == "auto":
        if git_has_staged_changes(repo) or not git_has_head(repo):
            resolved_mode = "staged"
        else:
            resolved_mode = "head"
    if resolved_mode == "staged":
        proc = _run_git(repo, ["write-tree"])
    elif resolved_mode == "head":
        proc = _run_git(repo, ["rev-parse", "HEAD^{tree}"])
    else:
        raise UsageError(f"unsupported git tree mode: {mode}")
    if proc.returncode != 0:
        return None
    sha = proc.stdout.strip()
    return sha or None


def normalize_git_relpath(repo: Path, target: str | Path) -> str:
    raw = str(target)
    target_path = Path(raw)
    if target_path.is_absolute():
        root = repo.resolve()
        try:
            rel = target_path.resolve().relative_to(root).as_posix()
        except ValueError as exc:
            raise UsageError(f"path is outside repository {root}: {target}") from exc
    else:
        rel = raw.replace("\\", "/")
    normalized = posixpath.normpath(rel)
    if normalized in ("", ".") or normalized.startswith("../") or normalized == ".." or normalized.startswith("/"):
        raise UsageError(f"invalid repository-relative path: {target}")
    return normalized


def validate_git_ref(ref: str) -> str:
    cleaned = ref.strip()
    if not cleaned or cleaned.startswith("-") or "\x00" in cleaned:
        raise UsageError(f"invalid git ref: {ref!r}")
    return cleaned


def read_ref_file(repo: Path, ref: str, relpath: str | Path) -> str:
    if not is_git_repo(repo):
        raise DependencyError(f"not a git repository: {repo}")
    safe_ref = validate_git_ref(ref)
    posix_rel = normalize_git_relpath(repo, relpath)
    proc = _run_git(repo, ["show", f"{safe_ref}:{posix_rel}"])
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
        raise DependencyError(f"cannot read {safe_ref}:{posix_rel}: {detail}")
    return proc.stdout


def git_diff(repo: Path, base: str, stat_only: bool = False) -> str:
    safe_base = validate_git_ref(base)
    args = ["diff", "--stat", safe_base] if stat_only else ["diff", safe_base]
    proc = _run_git(repo, args)
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
        raise DependencyError(f"git diff failed for {safe_base}: {detail}")
    return proc.stdout
