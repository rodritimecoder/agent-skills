from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse

EXIT_PASS, EXIT_FAIL, EXIT_USAGE, EXIT_DEPENDENCY, EXIT_UNCONFIGURED = 0, 1, 2, 3, 4
QUESTIONS = [
    "Which journey does a person actually perform, and on which viewport?",
    "What must be on screen at the end, in the exact words that prove it?",
    "What must be true behind the screen — which request, status, or record?",
    "What did it look like before, and which pixels must not move?",
    "Which real-user error already happened, and how do we see the next one first?",
]

PROTECTED_PARTS = {".git", "node_modules", ".venv", "venv", "__pycache__"}
PROTECTED_SUFFIXES = {".pem", ".key", ".p12", ".keystore"}


class Dependency(RuntimeError):
    """Raised when an external dependency, target, or precondition is unavailable."""


def _json_line(value) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "app"


def _title(value: str) -> str:
    return " ".join(part.capitalize() for part in re.split(r"[-_/]+", value) if part) or "Feature"


def _rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _json_or(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def is_loopback_url(url: str) -> bool:
    """Return True when url targets loopback or an offline scheme."""
    stripped = (url or "").strip()
    if not stripped:
        return True
    parsed = urlparse(stripped)
    scheme = parsed.scheme.lower()
    if scheme in ("file", "about", "data"):
        return True
    if scheme in ("http", "https", "ws", "wss"):
        host = (parsed.hostname or "").lower()
        return host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost")
    return False


def guard_target_url(url: str, allow_remote: bool = False) -> None:
    """Refuse non-loopback target URLs unless allow_remote is explicitly set."""
    if allow_remote:
        return
    if not is_loopback_url(url):
        raise Dependency(
            f"refusing non-loopback target {url!r} without --allow-remote (live-target guard)"
        )


def git_head_info(repo: Path | None = None) -> dict:
    """Return short HEAD SHA and dirty status for repo, or empty metadata outside git."""
    cwd = str(repo or Path.cwd())
    try:
        head = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
        if head.returncode != 0:
            return {"head_sha": None, "dirty": False}
        status = subprocess.run(
            ["git", "-C", cwd, "status", "--porcelain"],
            capture_output=True, text=True, timeout=5,
        )
        return {
            "head_sha": head.stdout.strip() or None,
            "dirty": bool(status.stdout.strip()),
        }
    except (OSError, subprocess.SubprocessError):
        return {"head_sha": None, "dirty": False}


def build_attestation(verdict: str, pass_spec: dict, pass_label: str,
                      repo: Path | None = None) -> dict:
    """Build commit-bound verification attestation and Verified-by trailer."""
    canonical = json.dumps(pass_spec, sort_keys=True, separators=(",", ":")).encode("utf-8")
    pass_sha256 = hashlib.sha256(canonical).hexdigest()
    info = git_head_info(repo)
    sha = info["head_sha"]
    trailer = None
    if verdict == "pass":
        rev = f" @{sha}" if sha else ""
        trailer = f"Verified-by: verify-app run --pass {pass_label}{rev}"
    return {
        "head_sha": sha,
        "dirty": info["dirty"],
        "pass_sha256": pass_sha256,
        "trailer": trailer,
    }


def init_config(out_dir: Path, surface: str = "web") -> Path:
    """Write an initial pass.json skeleton tailored to surface if absent."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "pass.json"
    app_name = out_dir.parent.name or "app"
    if surface == "cli":
        skeleton = {
            "name": app_name,
            "cli": {"command": "", "expect_exit": 0, "expect_stdout": ""},
            "artifacts": str(out_dir / "artifacts"),
        }
    elif surface in ("http", "api"):
        skeleton = {
            "name": app_name,
            "http": {"method": "GET", "url": "", "expect_status": 200},
            "artifacts": str(out_dir / "artifacts"),
        }
    else:
        skeleton = {
            "name": app_name,
            "api": {"url": "", "viewport": "390x844", "settle_ms": 800},
            "journey": [],
            "expect": {"text": "", "requests": [], "no_failed_requests": True},
            "pixels": {"baseline": "", "tolerance": 8, "max_changed": 0.0},
            "states": {"storybook": "", "filter": "", "max_stories": 30},
            "errors": {"sentry": {"org": "", "project": "", "stats_period": "24h", "max_issues": 0}},
            "artifacts": str(out_dir / "artifacts"),
        }
    if not path.exists():
        path.write_text(json.dumps(skeleton, indent=2))
    return path
