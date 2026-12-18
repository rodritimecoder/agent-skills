"""Safe OpenCode V2 integration for the official Langfuse plugin.

Config mutation belongs exclusively to ``opencode plugin add/remove``. This
module never parses or rewrites OpenCode's JSONC config; byte scans are only
used for conservative conflict checks and diagnostics.

Public failures raise :class:`OpenCodeError`, whose ``exit_code`` follows the
kem-observe CLI contract (1 runtime, 2 usage, 3 missing dependency/unconfigured).
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

PLUGIN_PACKAGE = "@langfuse/opencode-observability-plugin"
PLUGIN_VERSION = "0.7.0"
PLUGIN_SPEC = f"{PLUGIN_PACKAGE}@{PLUGIN_VERSION}"
TRACE_TAGS = ["app:opencode", "harness:opencode"]
BASE_URL = "http://127.0.0.1:3000"
ENVIRONMENT = "development"
USER_ID = "rodri"

CREDENTIALS_NAME = "opencode-langfuse.json"
SIDECAR_SUFFIX = ".sha256"
CLI_TIMEOUT = 60.0
READINESS_ATTEMPTS = 40
READINESS_INTERVAL = 0.5
READINESS_TIMEOUT = 20.0
RELOAD_ATTEMPTS = 3
RELOAD_INTERVAL = 0.5
OPENCODE_BIN = os.environ.get("OPENCODE_BIN", "opencode")

_ENV_KEY_NAMES = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")
_PACKAGE_TOKEN = re.compile(
    r"@langfuse/opencode-observability-plugin"
    r"(?:@[^\s\"'\\,}\]]+)?(?![A-Za-z0-9._/-])"
)
_SECRET_PATTERNS = (
    re.compile(r"pk-lf-[A-Za-z0-9_-]+"),
    re.compile(r"sk-lf-[A-Za-z0-9_-]+"),
    re.compile(r"(?i)(LANGFUSE_(?:PUBLIC_KEY|SECRET_KEY)\s*[=:]\s*)[^\s,}]+"),
)


class OpenCodeError(RuntimeError):
    """A redacted, CLI-ready integration failure."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        exit_code: int = 1,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error": {
                "code": self.code,
                "message": self.message,
                "exit_code": self.exit_code,
                "details": _redact(self.details),
            },
        }


def _home() -> Path:
    override = os.environ.get("OPENCODE_TEST_HOME")
    return Path(override).expanduser() if override else Path.home()


def _config_dir() -> Path:
    override = os.environ.get("OPENCODE_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg).expanduser() if xdg else _home() / ".config") / "opencode"


def _state_dir() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME")
    return (Path(xdg).expanduser() if xdg else _home() / ".local" / "state") / "opencode"


def credentials_path() -> Path:
    """The plugin v0.7.0 credentials path is fixed relative to HOME."""

    return _home() / ".config" / "opencode" / CREDENTIALS_NAME


def sidecar_path() -> Path:
    return credentials_path().with_name(credentials_path().name + SIDECAR_SUFFIX)


def _config_path() -> Path:
    root = _config_dir()
    candidates = [
        root / "opencode.json",
        root / "opencode.jsonc",
        root / ".opencode" / "opencode.json",
        root / ".opencode" / "opencode.jsonc",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def _run_cli(
    args: list[str],
    *,
    timeout: float = CLI_TIMEOUT,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            [OPENCODE_BIN, *args],
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise OpenCodeError(
            "dependency_missing",
            "OpenCode CLI is not installed or is not on PATH",
            exit_code=3,
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise OpenCodeError(
            "cli_timeout",
            f"opencode {' '.join(args[:2])} timed out",
            details={"timeout_seconds": timeout},
        ) from exc
    except OSError as exc:
        raise OpenCodeError(
            "cli_unavailable",
            "Could not execute the OpenCode CLI",
            details={"errno": exc.errno},
        ) from exc


def _require_opencode() -> None:
    candidate = Path(OPENCODE_BIN).expanduser()
    if os.sep in OPENCODE_BIN:
        available = candidate.is_file() and os.access(candidate, os.X_OK)
    else:
        available = shutil.which(OPENCODE_BIN) is not None
    if not available:
        raise OpenCodeError(
            "dependency_missing",
            "OpenCode CLI is not installed or is not executable",
            exit_code=3,
        )


def _redact(value: Any, extra: Iterable[str] = ()) -> Any:
    materials = [item for item in extra if item]
    materials.extend(os.environ.get(name, "") for name in _ENV_KEY_NAMES)
    materials = [item for item in materials if item]

    def clean(text: str) -> str:
        for material in sorted(set(materials), key=len, reverse=True):
            text = text.replace(material, "[REDACTED]")
        for pattern in _SECRET_PATTERNS:
            text = pattern.sub(lambda match: (match.group(1) + "[REDACTED]") if match.lastindex else "[REDACTED]", text)
        return text

    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return {key: clean(item) if isinstance(item, str) else _redact(item, extra) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact(item, extra) for item in value]
    return value


def _neutral_cli(args: list[str], *, timeout: float = CLI_TIMEOUT) -> subprocess.CompletedProcess[str]:
    base = Path("/tmp/opencode")
    if not base.is_dir():
        base = None
    with tempfile.TemporaryDirectory(prefix="kem-observe-cli-", dir=str(base) if base else None) as directory:
        return _run_cli(args, timeout=timeout, cwd=Path(directory))


def _env_conflicts() -> list[str]:
    return [name for name in _ENV_KEY_NAMES if os.environ.get(name)]


def _file_mode(path: Path) -> int | None:
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return None


def _regular_file(path: Path) -> bool:
    try:
        return path.is_file() and not path.is_symlink()
    except OSError:
        return False


def _atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    if path.is_symlink():
        raise OpenCodeError("unsafe_path", f"Refusing to write through symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    temp_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_path, mode)
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _backup_file(path: Path, kind: str) -> str | None:
    if not path.exists() and not path.is_symlink():
        return None
    if not _regular_file(path):
        raise OpenCodeError("unsafe_path", f"Refusing to back up non-regular file: {path}")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise OpenCodeError("file_unreadable", f"Could not read file for backup: {path}") from exc
    original_mode = _file_mode(path)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = path.with_name(f"{path.name}.kem-observe-{stamp}-{secrets.token_hex(3)}.bak")
    metadata = backup.with_name(backup.name + ".meta.json")
    _atomic_write(backup, data)
    _atomic_write(
        metadata,
        (json.dumps({"kind": kind, "path": str(path), "mode": f"{original_mode:04o}", "sha256": _sha256(data)}, indent=2) + "\n").encode(),
    )
    return str(backup)


def _credentials_owned() -> bool:
    path = credentials_path()
    sidecar = sidecar_path()
    if not _regular_file(path) or not _regular_file(sidecar):
        return False
    try:
        expected = sidecar.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return False
    try:
        return bool(re.fullmatch(r"[0-9a-f]{64}", expected)) and _sha256(path.read_bytes()) == expected
    except OSError:
        return False


def _credential_state() -> dict[str, Any]:
    path = credentials_path()
    return {
        "exists": path.exists(),
        "owned": _credentials_owned(),
        "mode": _file_mode(path),
        "sidecar_exists": sidecar_path().exists(),
    }


def _load_credentials() -> dict[str, Any]:
    path = credentials_path()
    if not _regular_file(path):
        raise OpenCodeError(
            "credentials_missing",
            "Langfuse credentials are missing; run kem-observe setup first",
            exit_code=3,
        )
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise OpenCodeError("credentials_invalid", "Langfuse credentials are not valid JSON") from exc
    if not isinstance(value, dict):
        raise OpenCodeError("credentials_invalid", "Langfuse credentials must be a JSON object")
    return value


def _desired_credentials(credentials: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(credentials, dict):
        raise OpenCodeError("invalid_credentials", "Credentials must be a mapping", exit_code=2)
    public_key = credentials.get("publicKey")
    secret_key = credentials.get("secretKey")
    if not isinstance(public_key, str) or not public_key.strip():
        raise OpenCodeError("invalid_credentials", "Credentials require a non-empty publicKey", exit_code=2)
    if not isinstance(secret_key, str) or not secret_key.strip():
        raise OpenCodeError("invalid_credentials", "Credentials require a non-empty secretKey", exit_code=2)
    return {
        "publicKey": public_key,
        "secretKey": secret_key,
        "baseUrl": BASE_URL,
        "environment": ENVIRONMENT,
        "userId": USER_ID,
        "tags": list(TRACE_TAGS),
    }


def _write_credentials(desired: dict[str, Any], *, force: bool) -> tuple[bool, str | None]:
    path = credentials_path()
    data = (json.dumps(desired, indent=2, sort_keys=True) + "\n").encode("utf-8")
    exists = path.exists() or path.is_symlink()
    owned = _credentials_owned()
    if exists and not owned and not force:
        raise OpenCodeError(
            "credentials_unowned",
            "Refusing to replace unowned Langfuse credentials; back them up or pass force",
            details={"path": str(path), "backup_instruction": "Move the file to a private backup before retrying"},
        )
    if exists and not _regular_file(path):
        raise OpenCodeError("unsafe_path", f"Refusing to replace non-regular credentials file: {path}")
    backup = _backup_file(path, "langfuse-credentials") if exists and path.read_bytes() != data else None
    changed = not exists or path.read_bytes() != data
    if changed:
        _atomic_write(path, data)
    elif _file_mode(path) != 0o600:
        os.chmod(path, 0o600)
    _atomic_write(sidecar_path(), (_sha256(path.read_bytes()) + "\n").encode("ascii"))
    return changed, backup


def _config_bytes() -> bytes | None:
    path = _config_path()
    if not path.exists() and not path.is_symlink():
        return None
    if not _regular_file(path):
        raise OpenCodeError("unsafe_path", f"Refusing to inspect non-regular OpenCode config: {path}")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise OpenCodeError("config_unreadable", f"Could not read OpenCode config: {path}") from exc


def _plugin_tokens(data: bytes | None) -> list[str]:
    if data is None:
        return []
    return _PACKAGE_TOKEN.findall(data.decode("utf-8", errors="replace"))


def _assert_plugin_targets(tokens: list[str], *, after_add: bool = False) -> None:
    exact = tokens.count(PLUGIN_SPEC)
    other = sorted({token for token in tokens if token != PLUGIN_SPEC})
    if other:
        raise OpenCodeError(
            "plugin_conflict",
            "A different Langfuse OpenCode plugin target is configured; remove it manually before continuing",
            details={"configured_targets": other},
        )
    if exact > 1 or (after_add and exact != 1):
        raise OpenCodeError(
            "plugin_state_invalid",
            "Expected exactly one pinned Langfuse OpenCode plugin entry",
            details={"pinned_entries": exact},
        )


def _cli_failure(action: str, result: subprocess.CompletedProcess[str], secret_values: Iterable[str] = ()) -> OpenCodeError:
    detail = _redact((result.stderr or result.stdout or "").strip(), secret_values)
    if len(detail) > 500:
        detail = detail[:497] + "..."
    return OpenCodeError(
        f"plugin_{action}_failed",
        f"opencode plugin {action} failed",
        details={"exit_code": result.returncode, "detail": detail},
    )


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError as exc:
        return exc.errno != errno.ESRCH
    return True


def _server_running() -> bool:
    """Inspect OpenCode's official state registration without starting a server."""

    state = _state_dir()
    if not state.is_dir():
        return False
    for registration in sorted(state.glob("service*.json")):
        if not _regular_file(registration):
            continue
        try:
            value = json.loads(registration.read_text(encoding="utf-8"))
            pid = value.get("pid") if isinstance(value, dict) else None
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if isinstance(pid, int) and _pid_alive(pid):
            return True
    return False


def _list_targets(output: str) -> list[str]:
    targets: list[str] = []
    for line in output.splitlines():
        columns = re.split(r"\s{2,}", line.strip(), maxsplit=2)
        if len(columns) == 3 and columns[0] != "ID":
            targets.append(columns[2])
    return targets


def _expected_plugin_state(targets: list[str], enabled: bool) -> bool:
    langfuse = [target for target in targets if _PACKAGE_TOKEN.fullmatch(target)]
    if enabled:
        return langfuse.count(PLUGIN_SPEC) == 1 and len(langfuse) == 1
    return not langfuse


def _wait_for_plugin(enabled: bool) -> dict[str, Any]:
    deadline = time.monotonic() + READINESS_TIMEOUT
    last_exit_code: int | None = None
    attempts = 0
    for attempts in range(1, READINESS_ATTEMPTS + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            result = _run_cli(["plugin", "list"], timeout=min(10.0, remaining), cwd=_home())
        except OpenCodeError:
            last_exit_code = None
        else:
            last_exit_code = result.returncode
            if result.returncode == 0 and _expected_plugin_state(_list_targets(result.stdout), enabled):
                return {"status": "ready", "attempts": attempts}
        if attempts < READINESS_ATTEMPTS:
            time.sleep(min(READINESS_INTERVAL, max(0.0, deadline - time.monotonic())))
    raise OpenCodeError(
        "plugin_readiness_timeout",
        f"OpenCode plugin did not reach the {'enabled' if enabled else 'disabled'} state before the timeout",
        details={"attempts": attempts, "last_exit_code": last_exit_code},
    )


def _reload_and_wait(enabled: bool) -> dict[str, Any]:
    if not _server_running():
        return {"status": "next_start", "attempts": 0, "applies_on_next_start": True}
    attempts = max(1, RELOAD_ATTEMPTS)
    for attempt in range(1, attempts + 1):
        try:
            result = _run_cli(["reload"], timeout=CLI_TIMEOUT)
        except OpenCodeError:
            result = None
        if result is not None and result.returncode == 0:
            readiness = _wait_for_plugin(enabled)
            return {
                **readiness,
                "status": "reloaded",
                "reload_attempts": attempt,
                "applies_on_next_start": False,
            }
        if attempt < attempts:
            time.sleep(RELOAD_INTERVAL)
    readiness = _wait_for_plugin(enabled)
    return {
        **readiness,
        "status": "already_active",
        "reload_attempts": attempts,
        "applies_on_next_start": False,
    }


def _project_plugin_warnings() -> list[dict[str, str]]:
    global_configs = {
        (_config_dir() / "opencode.json").resolve(),
        (_config_dir() / "opencode.jsonc").resolve(),
        (_config_dir() / ".opencode" / "opencode.json").resolve(),
        (_config_dir() / ".opencode" / "opencode.jsonc").resolve(),
    }
    warnings: list[dict[str, str]] = []
    cwd = Path.cwd().resolve()
    for directory in (cwd, *cwd.parents):
        for candidate in (
            directory / "opencode.json",
            directory / "opencode.jsonc",
            directory / ".opencode" / "opencode.json",
            directory / ".opencode" / "opencode.jsonc",
        ):
            if candidate.resolve() in global_configs or not _regular_file(candidate):
                continue
            try:
                data = candidate.read_bytes()
            except OSError:
                continue
            if PLUGIN_PACKAGE.encode("utf-8") in data:
                warnings.append(
                    {
                        "code": "project_plugin_entry",
                        "message": "Project config mentions the Langfuse OpenCode plugin; it may override or duplicate global tracing",
                        "path": str(candidate),
                    }
                )
    return warnings


def _warning(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"code": code, "message": message, **details}


def configure(
    credentials: dict[str, Any],
    force: bool = False,
    allow_env_override: bool = False,
) -> dict[str, Any]:
    """Write owned credentials and install the pinned plugin through OpenCode."""

    _require_opencode()
    desired = _desired_credentials(credentials)
    secret_values = [desired["publicKey"], desired["secretKey"]]
    conflicts = _env_conflicts()
    if conflicts and not allow_env_override:
        raise OpenCodeError(
            "env_conflict",
            "Langfuse key environment variables conflict with managed credentials",
            details={"variables": conflicts, "override_flag": "--allow-env-override"},
        )

    before = _config_bytes()
    before_tokens = _plugin_tokens(before)
    _assert_plugin_targets(before_tokens)
    config_path = _config_path()
    config_backup = _backup_file(config_path, "opencode-config") if before is not None else None
    credentials_written, credentials_backup = _write_credentials(desired, force=force)

    try:
        result = _neutral_cli(["plugin", "add", PLUGIN_SPEC])
        if result.returncode != 0:
            raise _cli_failure("add", result, secret_values)
        after_tokens = _plugin_tokens(_config_bytes())
        _assert_plugin_targets(after_tokens, after_add=True)
        reload_result = _reload_and_wait(True)
    except OpenCodeError as exc:
        exc.details = _redact(exc.details, secret_values)
        raise

    warnings = _project_plugin_warnings()
    if conflicts:
        warnings.extend(
            [
                _warning(
                    "env_override_active",
                    "Langfuse environment credentials override the managed credentials file",
                    variables=conflicts,
                ),
                _warning(
                    "tags_ignored_with_env_credentials",
                    "The official plugin ignores credentials-file tags when both Langfuse key environment variables are set",
                ),
            ]
        )
    return _redact(
        {
            "ok": True,
            "plugin": PLUGIN_SPEC,
            "plugin_changed": PLUGIN_SPEC not in before_tokens,
            "tags": list(TRACE_TAGS),
            "tags_mechanism": "credentials-file",
            "config_path": str(config_path),
            "config_backup": config_backup,
            "credentials_path": str(credentials_path()),
            "credentials_written": credentials_written,
            "credentials_backup": credentials_backup,
            "reload": reload_result,
            "warnings": warnings,
        },
        secret_values,
    )


def enable(force: bool = False) -> dict[str, Any]:
    """Enable tracing using the existing owned credentials file."""

    credentials = _load_credentials()
    return configure(credentials, force=force)


def disable() -> dict[str, Any]:
    """Remove only the pinned plugin and credentials whose ownership hash matches."""

    _require_opencode()
    before = _config_bytes()
    config_path = _config_path()
    config_backup = _backup_file(config_path, "opencode-config") if before is not None else None
    try:
        result = _neutral_cli(["plugin", "remove", PLUGIN_SPEC])
        if result.returncode != 0:
            raise _cli_failure("remove", result)
        reload_result = _reload_and_wait(False)
    except OpenCodeError as exc:
        exc.details = _redact(exc.details)
        raise

    warnings = _project_plugin_warnings()
    remaining_tokens = _plugin_tokens(_config_bytes())
    if remaining_tokens:
        warnings.append(
            _warning(
                "langfuse_plugin_entries_remain",
                "Other Langfuse OpenCode plugin entries remain in global config",
                configured_targets=sorted(set(remaining_tokens)),
            )
        )

    credentials_removed = False
    path = credentials_path()
    sidecar = sidecar_path()
    if path.exists() or path.is_symlink():
        if _credentials_owned():
            path.unlink()
            if sidecar.exists() or sidecar.is_symlink():
                sidecar.unlink()
            credentials_removed = True
        else:
            warnings.append(
                _warning(
                    "credentials_ownership_mismatch",
                    "Left Langfuse credentials in place because their ownership hash is missing or does not match",
                    path=str(path),
                )
            )
    elif sidecar.exists() or sidecar.is_symlink():
        sidecar.unlink()

    return _redact(
        {
            "ok": True,
            "plugin": PLUGIN_SPEC,
            "config_path": str(config_path),
            "config_backup": config_backup,
            "credentials_removed": credentials_removed,
            "reload": reload_result,
            "warnings": warnings,
        }
    )


def status() -> dict[str, Any]:
    """Return read-only, secret-free status suitable for ``doctor``."""

    warnings = _project_plugin_warnings()
    conflicts = _env_conflicts()
    if conflicts:
        warnings.append(
            _warning(
                "env_conflict",
                "Langfuse key environment variables override managed credentials",
                variables=conflicts,
            )
        )

    available = False
    version: str | None = None
    version_error: str | None = None
    try:
        _require_opencode()
        result = _run_cli(["--version"], timeout=10)
        available = result.returncode == 0
        if available:
            match = re.search(r"\bv?(\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?)\b", result.stdout)
            version = match.group(1) if match else None
        else:
            version_error = "opencode --version failed"
    except OpenCodeError as exc:
        version_error = exc.message

    try:
        data = _config_bytes()
    except OpenCodeError as exc:
        data = None
        warnings.append(_warning(exc.code, exc.message))
    tokens = _plugin_tokens(data)
    exact = tokens.count(PLUGIN_SPEC)
    other = sorted({token for token in tokens if token != PLUGIN_SPEC})
    if other:
        warnings.append(
            _warning(
                "plugin_conflict",
                "A different Langfuse OpenCode plugin target is configured",
                configured_targets=other,
            )
        )
    if exact > 1:
        warnings.append(_warning("duplicate_plugin", "Multiple pinned Langfuse plugin entries were found", count=exact))

    credential_state = _credential_state()
    credentials_valid = False
    tags: list[str] = []
    secret_values: list[str] = []
    if credential_state["exists"]:
        if not credential_state["owned"]:
            warnings.append(
                _warning(
                    "credentials_unowned",
                    "Langfuse credentials are not owned by kem-observe or have been modified",
                    path=str(credentials_path()),
                )
            )
        if credential_state["mode"] != 0o600:
            warnings.append(
                _warning(
                    "credentials_mode",
                    "Langfuse credentials are not mode 0600",
                    mode=credential_state["mode"],
                )
            )
        try:
            loaded = _load_credentials()
            for name in ("publicKey", "secretKey"):
                if isinstance(loaded.get(name), str):
                    secret_values.append(loaded[name])
            desired = _desired_credentials(loaded)
            credentials_valid = loaded == desired
            raw_tags = loaded.get("tags")
            if isinstance(raw_tags, list) and all(isinstance(tag, str) and tag for tag in raw_tags):
                tags = raw_tags
        except OpenCodeError:
            warnings.append(_warning("credentials_invalid", "Langfuse credentials are missing required fields or are invalid"))
    else:
        warnings.append(_warning("credentials_missing", "Managed Langfuse credentials are absent"))

    env_credentials_ready = all(os.environ.get(name) for name in _ENV_KEY_NAMES)
    if env_credentials_ready and tags:
        warnings.append(
            _warning(
                "tags_ignored_with_env_credentials",
                "The official plugin ignores credentials-file tags when both Langfuse key environment variables are set",
            )
        )

    enabled = exact == 1 and not other and (credential_state["owned"] and credentials_valid or env_credentials_ready)
    return _redact(
        {
            "ok": available,
            "opencode": {"available": available, "version": version, "error": version_error},
            "plugin": {
                "target": PLUGIN_SPEC,
                "configured": exact == 1 and not other,
                "pinned_entries": exact,
                "other_targets": other,
            },
            "credentials": {
                "path": str(credentials_path()),
                "exists": credential_state["exists"],
                "owned": credential_state["owned"],
                "mode": credential_state["mode"],
                "valid": credentials_valid,
            },
            "tags": tags,
            "tags_mechanism": "credentials-file",
            "env_conflicts": conflicts,
            "server_running": _server_running(),
            "enabled": enabled,
            "warnings": warnings,
        },
        secret_values,
    )
