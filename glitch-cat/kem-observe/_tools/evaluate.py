"""Explicit registry-check invocation for kem-observe scores.

record_score itself still never runs checks or assigns values: it only
records a caller-supplied value. This module is the explicit invoker: it
runs the registry check for a skill via an argv list (never a shell),
measures the outcome, and supplies the resulting value and comment to the
caller, which may then pass them to record_score. The commit in every
comment makes provenance honest, because a registry command runs today's
code rather than the code as it stood at episode time.
"""

from __future__ import annotations

import inspect
import json
import math
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

SCORE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

_SECRET_RE = re.compile(r"(?:pk|sk)(?:-lf|_live|_test)?[-_][A-Za-z0-9_-]+")

_DEFAULT_TIMEOUT_SECONDS = 300
_DEFAULT_SCORE_NAME = "verification"
_TAIL_LIMIT = 600
_COMMENT_LIMIT = 1000


class SkillNotRegisteredError(Exception):
    """Raised when the registry is missing, malformed, or lacks the skill."""

    exit_code = 3

    def __init__(self, message: str = "skill is not registered in eval-registry.json") -> None:
        super().__init__(message)
        self.exit_code = 3


def _registry_path() -> Path:
    """Return the eval-registry.json path beside this skill's _tools dir."""
    return Path(__file__).resolve().parent.parent / "eval-registry.json"


def _repo_root() -> Path:
    """Return the repository root, three parents above the skill dir."""
    return Path(__file__).resolve().parents[3]


def _as_text(value: Any) -> str:
    """Coerce subprocess output captured as str, bytes, or None to text."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _resolve_cwd(value: Any, repo_root: Path) -> str:
    """Resolve a registry cwd under the repo root, refusing escapes."""
    if not isinstance(value, str) or not value:
        raise SkillNotRegisteredError("registry entry cwd must be a non-empty string")
    candidate = Path(value)
    resolved = candidate.resolve() if candidate.is_absolute() else (repo_root / candidate).resolve()
    if not resolved.is_relative_to(repo_root):
        raise SkillNotRegisteredError(f"registry entry cwd escapes the repo root: {value}")
    return str(resolved)


def _normalise_entry(skill: Any, entry: Any, repo_root: Path) -> dict[str, Any]:
    """Validate one registry entry and return its effective form."""
    if not isinstance(skill, str) or not skill:
        raise SkillNotRegisteredError("registry skill names must be non-empty strings")
    if not isinstance(entry, dict):
        raise SkillNotRegisteredError(f"registry entry for {skill} must be an object")
    command = entry.get("command")
    if (
        not isinstance(command, list)
        or not command
        or any(not isinstance(part, str) or not part for part in command)
    ):
        raise SkillNotRegisteredError(
            f"registry entry for {skill} command must be a non-empty list of non-empty strings"
        )
    timeout = entry.get("timeoutSeconds", _DEFAULT_TIMEOUT_SECONDS)
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or not 1 <= timeout <= 900
    ):
        raise SkillNotRegisteredError(
            f"registry entry for {skill} timeoutSeconds must be a number in [1, 900]"
        )
    score_name = entry.get("scoreName", _DEFAULT_SCORE_NAME)
    if not isinstance(score_name, str) or not SCORE_ID_RE.match(score_name):
        raise SkillNotRegisteredError(
            f"registry entry for {skill} scoreName must be a plain id "
            "(letters, digits, '-', '_', '.')"
        )
    return {
        "command": list(command),
        "cwd": _resolve_cwd(entry.get("cwd", "."), repo_root),
        "timeoutSeconds": timeout,
        "scoreName": score_name,
    }


def _validate_registry(data: Any, repo_root: Path) -> dict[str, dict[str, Any]]:
    """Validate a parsed registry document and return normalised entries."""
    if not isinstance(data, dict):
        raise SkillNotRegisteredError("eval registry must be a JSON object keyed by skill")
    return {skill: _normalise_entry(skill, entry, repo_root) for skill, entry in data.items()}


def load_registry(path: Any = None) -> dict[str, dict[str, Any]]:
    """Load and validate eval-registry.json, returning effective entries.

    Resolution defaults to Path(__file__).parent.parent / "eval-registry.json".
    A missing, unreadable, malformed, or escaping registry raises
    SkillNotRegisteredError with exit_code 3.
    """
    registry_path = Path(path) if path is not None else _registry_path()
    try:
        text = registry_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SkillNotRegisteredError(f"eval registry is missing or unreadable: {registry_path}") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise SkillNotRegisteredError(f"eval registry is not valid JSON: {registry_path}") from exc
    return _validate_registry(data, _repo_root().resolve())


def _default_runner(argv: list[str], cwd: str, timeout: float) -> Any:
    """Run argv without a shell, converting a timeout to a timed-out result."""
    try:
        return subprocess.run(
            argv,
            cwd=cwd,
            timeout=timeout,
            capture_output=True,
            text=True,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        completed = subprocess.CompletedProcess(
            argv,
            returncode=None,
            stdout=_as_text(exc.stdout),
            stderr=_as_text(exc.stderr),
        )
        completed.timed_out = True
        return completed


def _default_git_sha(repo_root: Path) -> str:
    """Return "<short sha>" or "<short sha>+dirty", or "unknown" on failure."""
    root = str(repo_root)
    try:
        rev = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if rev.returncode != 0:
            return "unknown"
        lines = _as_text(rev.stdout).strip().splitlines()
        if not lines or not lines[0].strip():
            return "unknown"
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if status.returncode != 0:
            return "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    suffix = "+dirty" if _as_text(status.stdout).strip() else ""
    return lines[0].strip() + suffix


def _call_git_sha(git_sha: Callable[..., str] | None, repo_root: Path) -> str:
    """Call the injected git_sha, or the production default, else "unknown".

    Any exception from the callable or the default, a non-string result,
    or an empty or whitespace-only string yields "unknown".
    """
    try:
        if git_sha is None:
            result: Any = _default_git_sha(repo_root)
        else:
            try:
                parameters = list(inspect.signature(git_sha).parameters.values())
            except (TypeError, ValueError):
                result = git_sha()
            else:
                accepts_argument = any(
                    parameter.kind
                    in (
                        inspect.Parameter.POSITIONAL_ONLY,
                        inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    )
                    for parameter in parameters
                ) or any(
                    parameter.kind is inspect.Parameter.VAR_POSITIONAL for parameter in parameters
                )
                result = git_sha(repo_root) if accepts_argument else git_sha()
    except Exception:
        return "unknown"
    if not isinstance(result, str):
        return "unknown"
    text = result.strip()
    return text or "unknown"


def run_check(
    skill: str,
    registry: dict,
    *,
    runner: Callable[[list[str], str, float], Any] | None = None,
    git_sha: Callable[..., str] | None = None,
) -> dict[str, Any]:
    """Run the registry check for skill and return its caller-supplied score.

    Returns a dict with value (1.0 on exit 0, else 0.0; timeout is 0.0),
    comment, detail, and the effective registry entry used (command, cwd
    resolved under the repo root, timeoutSeconds, scoreName). An unknown
    skill or malformed entry raises SkillNotRegisteredError. A runner
    OSError yields 0.0 with a redacted runner-error detail and an exit
    rendering of "error"; a git_sha failure yields commit "unknown".
    """
    repo_root = _repo_root().resolve()
    if not isinstance(registry, dict) or skill not in registry:
        raise SkillNotRegisteredError(f"skill is not registered: {skill}")
    entry = _normalise_entry(skill, registry[skill], repo_root)
    argv = list(entry["command"])
    effective_runner = runner if runner is not None else _default_runner
    timed_out = False
    runner_error_detail: str | None = None
    stdout_text = ""
    stderr_text = ""
    returncode: Any = None
    started = time.monotonic()
    try:
        completed = effective_runner(argv, cwd=entry["cwd"], timeout=float(entry["timeoutSeconds"]))
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        stdout_text = _as_text(getattr(exc, "stdout", None) or getattr(exc, "output", None))
        stderr_text = _as_text(getattr(exc, "stderr", None))
    except OSError as exc:
        message = _SECRET_RE.sub("[REDACTED]", str(exc)).strip()
        runner_error_detail = (
            f"runner-error: {type(exc).__name__}: {message}"
            if message
            else f"runner-error: {type(exc).__name__}:"
        )[:_TAIL_LIMIT]
    else:
        duration = time.monotonic() - started
        raw_returncode = getattr(completed, "returncode", None)
        if getattr(completed, "timed_out", False) or raw_returncode is None:
            timed_out = True
        else:
            returncode = raw_returncode
        stdout_text = _as_text(getattr(completed, "stdout", None))
        stderr_text = _as_text(getattr(completed, "stderr", None))
    if timed_out:
        duration = time.monotonic() - started
        value = 0.0
        detail = "timeout"
        exit_render = "timeout"
    elif runner_error_detail is not None:
        duration = time.monotonic() - started
        value = 0.0
        detail = runner_error_detail
        exit_render = "error"
    else:
        value = 1.0 if returncode == 0 else 0.0
        detail = f"exit {returncode}"
        exit_render = str(returncode)
    sha = _call_git_sha(git_sha, repo_root)
    tail_source = stdout_text + stderr_text
    if runner_error_detail is not None:
        tail_source = f"{tail_source} {runner_error_detail}".strip()
    tail = _SECRET_RE.sub("[REDACTED]", tail_source).strip()[:_TAIL_LIMIT]
    prefix = f"check: {' '.join(argv)} (exit {exit_render}, {duration:.2f}s, commit {sha}) :: "
    if len(prefix) + len(tail) <= _COMMENT_LIMIT:
        comment = prefix + tail
    elif len(prefix) <= _COMMENT_LIMIT:
        comment = prefix + tail[: _COMMENT_LIMIT - len(prefix)]
    else:
        suffix = f" (exit {exit_render}, {duration:.2f}s, commit {sha}) :: "
        head = "check: "
        argv_budget = _COMMENT_LIMIT - len(head) - len(suffix)
        if argv_budget >= 0:
            comment = head + " ".join(argv)[:argv_budget] + suffix
        else:
            sha_budget = _COMMENT_LIMIT - len(head) - (len(suffix) - len(sha))
            truncated_sha = sha[: max(0, sha_budget)]
            suffix = f" (exit {exit_render}, {duration:.2f}s, commit {truncated_sha}) :: "
            comment = (head + suffix)[:_COMMENT_LIMIT]
    return {
        "value": value,
        "comment": comment,
        "detail": detail,
        "command": argv,
        "cwd": entry["cwd"],
        "timeoutSeconds": entry["timeoutSeconds"],
        "scoreName": entry["scoreName"],
    }
