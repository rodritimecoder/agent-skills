#!/usr/bin/env python3
"""Local Langfuse v4 deployment and observation proof for kem-observe."""

from __future__ import annotations

import base64
import datetime as dt
import fcntl
import json
import math
import os
import re
import secrets
import shutil
import statistics
import socket
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen

PROJECT_NAME = "kem-observe-langfuse"
BASE_URL = "http://127.0.0.1:3000"
ENVIRONMENT = "development"
USER_ID = "rodri"
OBSERVATION_FIELDS = "core,basic,io,trace_context,usage"
LATEST_FIELDS = "core,basic,io,time,usage,trace_context"
OBSERVATIONS_PATH = "/api/public/v2/observations"
TURN_NAME = "opencode.turn"
PI_TURN_NAMES = ("Conversational Turn", "Subagent Turn")
AGY_TURN_NAMES = ("agy.turn",)
HARNESS_TURN_NAMES: dict[str, tuple[str, ...]] = {
    "opencode": (TURN_NAME,),
    "pi": PI_TURN_NAMES,
    "agy": AGY_TURN_NAMES,
}
ALL_TURN_NAMES = tuple(
    dict.fromkeys(name for names in HARNESS_TURN_NAMES.values() for name in names)
)
TURN_NAME_TO_HARNESS: dict[str, str] = {
    name: harness for harness, names in HARNESS_TURN_NAMES.items() for name in names
}


def _resolve_turn_names(harness: str | None) -> tuple[str, ...]:
    key = "opencode" if harness is None else str(harness).strip().lower()
    if key == "all":
        return ALL_TURN_NAMES
    if key in HARNESS_TURN_NAMES:
        return HARNESS_TURN_NAMES[key]
    allowed = ", ".join((*HARNESS_TURN_NAMES.keys(), "all"))
    raise DeploymentError(f"unknown harness '{harness}'; expected one of: {allowed}")


def _harness_for_turn_name(name: object) -> str | None:
    if isinstance(name, str):
        return TURN_NAME_TO_HARNESS.get(name)
    return None


def _turn_missing_label(harness: str | None, turn_names: tuple[str, ...]) -> str:
    if harness is None or str(harness).strip().lower() == "opencode":
        return TURN_NAME
    if str(harness).strip().lower() == "all":
        return "turn"
    return f"{str(harness).strip().lower()} ({'/'.join(turn_names)})"
LATEST_LOOKBACK_DAYS = 7
EPISODE_TRACE_LIMIT = 20
EPISODE_SKILL_SCAN_LIMIT = 200
INJECTED_SKILL_RE = re.compile(r"\[kem mode:skill:([a-z0-9][a-z0-9\-_]*)\]")
TIMELINE_VIEW = "timeline"
PAGE_SIZE = 100
MAX_PAGES = 20
READY_TIMEOUT_SECONDS = 180
READY_INTERVAL_SECONDS = 2
HTTP_TIMEOUT_SECONDS = 5

TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "langfuse-compose.yml"
VOLUME_NAMES = (
    "langfuse_postgres_data",
    "langfuse_clickhouse_data",
    "langfuse_clickhouse_logs",
    "langfuse_minio_data",
    "langfuse_redis_data",
)
EXPECTED_SERVICES = {
    "langfuse-web",
    "langfuse-worker",
    "postgres",
    "redis",
    "clickhouse",
    "minio",
}
URLSAFE_RE = re.compile(r"^[A-Za-z0-9_-]+$")

REQUIRED_ENV_KEYS = {
    "NEXTAUTH_URL",
    "NEXTAUTH_SECRET",
    "DATABASE_URL",
    "SALT",
    "ENCRYPTION_KEY",
    "TELEMETRY_ENABLED",
    "CLICKHOUSE_MIGRATION_URL",
    "CLICKHOUSE_URL",
    "CLICKHOUSE_USER",
    "CLICKHOUSE_PASSWORD",
    "REDIS_HOST",
    "REDIS_PORT",
    "REDIS_AUTH",
    "MINIO_ROOT_USER",
    "MINIO_ROOT_PASSWORD",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DB",
    "LANGFUSE_S3_EVENT_UPLOAD_ACCESS_KEY_ID",
    "LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY",
    "LANGFUSE_S3_MEDIA_UPLOAD_ACCESS_KEY_ID",
    "LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY",
    "LANGFUSE_INIT_ORG_ID",
    "LANGFUSE_INIT_ORG_NAME",
    "LANGFUSE_INIT_PROJECT_ID",
    "LANGFUSE_INIT_PROJECT_NAME",
    "LANGFUSE_INIT_PROJECT_PUBLIC_KEY",
    "LANGFUSE_INIT_PROJECT_SECRET_KEY",
    "LANGFUSE_DEFAULT_ORG_ID",
    "LANGFUSE_DEFAULT_ORG_ROLE",
    "LANGFUSE_DEFAULT_PROJECT_ID",
    "LANGFUSE_DEFAULT_PROJECT_ROLE",
}
SECRET_ENV_KEYS = (
    "NEXTAUTH_SECRET",
    "SALT",
    "POSTGRES_PASSWORD",
    "CLICKHOUSE_PASSWORD",
    "MINIO_ROOT_PASSWORD",
    "REDIS_AUTH",
)
FORBIDDEN_DEFAULT_VALUES = {
    "postgres",
    "clickhouse",
    "miniosecret",
    "myredissecret",
    "mysecret",
    "mysalt",
    "password",
    "changeme",
}


class DeploymentError(RuntimeError):
    """A safe, operator-facing deployment failure."""


class StaleDeploymentError(DeploymentError):
    """A container reported running while its process is gone."""

    def __init__(self, services: list[str]):
        self.services = list(services)
        super().__init__("Langfuse containers have no live process: " + ", ".join(self.services))


def deployment_root() -> Path:
    return Path.home() / ".local" / "share" / "kem-observe" / "langfuse"


def _compose_path() -> Path:
    return deployment_root() / "docker-compose.yml"


def _env_path() -> Path:
    return deployment_root() / ".env"


def _podman(args: list[str], *, check: bool = True, timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(
            ["podman", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DeploymentError(f"podman {' '.join(args[:2])} could not run") from exc
    if check and result.returncode != 0:
        raise DeploymentError(f"podman {' '.join(args[:2])} failed with exit {result.returncode}")
    return result


def _compose_args(*, include_env: bool = True) -> list[str]:
    args = ["compose", "--project-name", PROJECT_NAME]
    if include_env and _env_path().is_file():
        args.extend(["--env-file", str(_env_path())])
    args.extend(["-f", str(_compose_path())])
    return args


def _existing_volumes() -> list[str]:
    result = _podman(["volume", "ls", "--format", "json"], check=False)
    if result.returncode != 0:
        raise DeploymentError("cannot inspect Langfuse volumes; refusing to generate secrets")
    raw = result.stdout.strip()
    if not raw:
        return []
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = []
        parsed_any = False
        for line in raw.splitlines():
            try:
                payload.append(json.loads(line))
                parsed_any = True
            except json.JSONDecodeError:
                continue
        if not parsed_any:
            raise DeploymentError("cannot parse the Podman volume inventory; refusing to generate secrets")
    if isinstance(payload, dict):
        if "volumes" in payload:
            payload = payload["volumes"]
        elif "data" in payload:
            payload = payload["data"]
        else:
            raise DeploymentError("cannot parse the Podman volume inventory; refusing to generate secrets")
    if not isinstance(payload, list):
        raise DeploymentError("cannot parse the Podman volume inventory; refusing to generate secrets")
    expected = {f"{PROJECT_NAME}_{name}" for name in VOLUME_NAMES}
    found: list[str] = []
    for item in payload:
        name = item.get("Name") or item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str) and name in expected:
            found.append(name)
    return sorted(found)


def _parse_environment(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for number, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise DeploymentError(f"deployment env line {number} is malformed")
        key, value = line.split("=", 1)
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            raise DeploymentError(f"deployment env line {number} has an invalid key")
        if key in values:
            raise DeploymentError(f"deployment env repeats key {key}")
        values[key] = value
    return values


def _environment_errors(values: dict[str, str]) -> list[str]:
    errors: list[str] = []
    missing = sorted(REQUIRED_ENV_KEYS - values.keys())
    if missing:
        errors.append("deployment env is missing required keys: " + ", ".join(missing))
    forbidden_user_keys = sorted(key for key in values if key.startswith("LANGFUSE_INIT_USER_"))
    if forbidden_user_keys:
        errors.append("deployment env must not provision a default user or password")
    if any("CHANGEME" in value.upper() for value in values.values()):
        errors.append("deployment env contains a CHANGEME placeholder")
    for key in SECRET_ENV_KEYS:
        value = values.get(key, "")
        if value and (len(value) < 32 or not URLSAFE_RE.fullmatch(value)):
            errors.append(f"deployment env key {key} is not a URL-safe generated secret")
        if value.lower() in FORBIDDEN_DEFAULT_VALUES:
            errors.append(f"deployment env key {key} still has a default value")
    expected_literals = {
        "NEXTAUTH_URL": BASE_URL,
        "TELEMETRY_ENABLED": "false",
        "CLICKHOUSE_MIGRATION_URL": "clickhouse://clickhouse:9000",
        "CLICKHOUSE_URL": "http://clickhouse:8123",
        "CLICKHOUSE_USER": "clickhouse",
        "REDIS_HOST": "redis",
        "REDIS_PORT": "6379",
        "POSTGRES_USER": "postgres",
        "POSTGRES_DB": "postgres",
        "LANGFUSE_INIT_ORG_ID": "kem-observe",
        "LANGFUSE_INIT_PROJECT_ID": "local",
        "LANGFUSE_DEFAULT_ORG_ID": "kem-observe",
        "LANGFUSE_DEFAULT_ORG_ROLE": "VIEWER",
        "LANGFUSE_DEFAULT_PROJECT_ID": "local",
        "LANGFUSE_DEFAULT_PROJECT_ROLE": "VIEWER",
    }
    for key, expected in expected_literals.items():
        if values.get(key) != expected:
            errors.append(f"deployment env key {key} does not match the managed contract")
    for key in ("LANGFUSE_INIT_ORG_NAME", "LANGFUSE_INIT_PROJECT_NAME"):
        if not values.get(key):
            errors.append(f"deployment env key {key} is empty")
    public_key = values.get("LANGFUSE_INIT_PROJECT_PUBLIC_KEY", "")
    secret_key = values.get("LANGFUSE_INIT_PROJECT_SECRET_KEY", "")
    if not re.fullmatch(r"pk-lf-[A-Za-z0-9_-]{16,}", public_key):
        errors.append("deployment env public API key is invalid")
    if not re.fullmatch(r"sk-lf-[A-Za-z0-9_-]{24,}", secret_key):
        errors.append("deployment env secret API key is invalid")
    if not re.fullmatch(r"[0-9a-f]{64}", values.get("ENCRYPTION_KEY", "")):
        errors.append("deployment env ENCRYPTION_KEY must be 64 hexadecimal characters")
    for key, value in values.items():
        if key.startswith("LANGFUSE_INIT_") and value.startswith(("'", '"')):
            errors.append(f"deployment env key {key} must remain unquoted")
    database_url = values.get("DATABASE_URL", "")
    try:
        parsed = urlsplit(database_url)
        password = unquote(parsed.password or "")
        user = unquote(parsed.username or "")
    except (ValueError, Attribute):
        parsed = None
        password = user = ""
    if (
        parsed is None
        or parsed.scheme != "postgresql"
        or parsed.hostname != "postgres"
        or parsed.port != 5432
        or parsed.path != "/postgres"
        or user != values.get("POSTGRES_USER")
        or password != values.get("POSTGRES_PASSWORD")
    ):
        errors.append("deployment env DATABASE_URL does not match the URL-encoded Postgres credentials")
    minio_user = values.get("MINIO_ROOT_USER", "")
    minio_password = values.get("MINIO_ROOT_PASSWORD", "")
    for prefix in ("LANGFUSE_S3_EVENT_UPLOAD", "LANGFUSE_S3_MEDIA_UPLOAD"):
        if values.get(f"{prefix}_ACCESS_KEY_ID") != minio_user:
            errors.append(f"deployment env {prefix}_ACCESS_KEY_ID does not match MinIO")
        if values.get(f"{prefix}_SECRET_ACCESS_KEY") != minio_password:
            errors.append(f"deployment env {prefix}_SECRET_ACCESS_KEY does not match MinIO")
    return errors


def _load_environment() -> dict[str, str]:
    path = _env_path()
    if path.is_symlink() or not path.is_file():
        raise DeploymentError("deployment env is missing; restore it before using surviving volumes")
    try:
        values = _parse_environment(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise DeploymentError("deployment env cannot be read") from exc
    errors = _environment_errors(values)
    if errors:
        raise DeploymentError("deployment env is invalid: " + "; ".join(errors))
    return values


def _postgres_url(user: str, password: str) -> str:
    return f"postgresql://{quote(user, safe='')}:{quote(password, safe='')}@postgres:5432/postgres"


def _new_environment() -> dict[str, str]:
    postgres_password = secrets.token_urlsafe(32)
    minio_user = "kem-observe"
    minio_password = secrets.token_urlsafe(32)
    return {
        "NEXTAUTH_URL": BASE_URL,
        "NEXTAUTH_SECRET": secrets.token_urlsafe(32),
        "DATABASE_URL": _postgres_url("postgres", postgres_password),
        "SALT": secrets.token_urlsafe(32),
        "ENCRYPTION_KEY": secrets.token_hex(32),
        "TELEMETRY_ENABLED": "false",
        "CLICKHOUSE_MIGRATION_URL": "clickhouse://clickhouse:9000",
        "CLICKHOUSE_URL": "http://clickhouse:8123",
        "CLICKHOUSE_USER": "clickhouse",
        "CLICKHOUSE_PASSWORD": secrets.token_urlsafe(32),
        "REDIS_HOST": "redis",
        "REDIS_PORT": "6379",
        "REDIS_AUTH": secrets.token_urlsafe(32),
        "MINIO_ROOT_USER": minio_user,
        "MINIO_ROOT_PASSWORD": minio_password,
        "POSTGRES_USER": "postgres",
        "POSTGRES_PASSWORD": postgres_password,
        "POSTGRES_DB": "postgres",
        "LANGFUSE_S3_EVENT_UPLOAD_ACCESS_KEY_ID": minio_user,
        "LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY": minio_password,
        "LANGFUSE_S3_MEDIA_UPLOAD_ACCESS_KEY_ID": minio_user,
        "LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY": minio_password,
        "LANGFUSE_INIT_ORG_ID": "kem-observe",
        "LANGFUSE_INIT_ORG_NAME": "Kem-Observe",
        "LANGFUSE_INIT_PROJECT_ID": "local",
        "LANGFUSE_INIT_PROJECT_NAME": "Local",
        "LANGFUSE_INIT_PROJECT_PUBLIC_KEY": "pk-lf-" + secrets.token_urlsafe(24),
        "LANGFUSE_INIT_PROJECT_SECRET_KEY": "sk-lf-" + secrets.token_urlsafe(32),
        "LANGFUSE_DEFAULT_ORG_ID": "kem-observe",
        "LANGFUSE_DEFAULT_ORG_ROLE": "VIEWER",
        "LANGFUSE_DEFAULT_PROJECT_ID": "local",
        "LANGFUSE_DEFAULT_PROJECT_ROLE": "VIEWER",
    }


def _write_private(path: Path, content: str | bytes) -> None:
    if path.is_symlink():
        raise DeploymentError(f"refusing to replace symlink at {path}")
    data = content.encode("utf-8") if isinstance(content, str) else content
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        path.chmod(0o600)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def ensure_deployment() -> dict:
    root = deployment_root()
    if root.is_symlink():
        raise DeploymentError("deployment root must not be a symlink")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    lock_path = root / ".kem-observe.lock"
    if lock_path.is_symlink():
        raise DeploymentError("deployment lock must not be a symlink")
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "r+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            created = not _env_path().exists()
            if created:
                surviving = _existing_volumes()
                if surviving:
                    raise DeploymentError(
                        "deployment env is missing while fixed-name Langfuse volumes exist; "
                        "restore the env before startup to avoid silent secret rotation"
                    )
                values = _new_environment()
                _write_private(_env_path(), "\n".join(f"{key}={value}" for key, value in values.items()) + "\n")
            else:
                _load_environment()
                _env_path().chmod(0o600)
            try:
                template = TEMPLATE_PATH.read_bytes()
            except OSError as exc:
                raise DeploymentError("Langfuse Compose template is unavailable") from exc
            _write_private(_compose_path(), template)
            root.chmod(0o700)
            return {
                "ok": True,
                "project": PROJECT_NAME,
                "root": str(root),
                "initialized": created,
                "compose": str(_compose_path()),
            }
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def credentials() -> dict:
    values = _load_environment()
    return {
        "publicKey": values["LANGFUSE_INIT_PROJECT_PUBLIC_KEY"],
        "secretKey": values["LANGFUSE_INIT_PROJECT_SECRET_KEY"],
        "baseUrl": BASE_URL,
        "environment": ENVIRONMENT,
        "userId": USER_ID,
    }


def _version_tuple(value: str) -> tuple[int, ...]:
    match = re.search(r"\d+(?:\.\d+){1,3}", value)
    return tuple(int(part) for part in match.group(0).split(".")) if match else ()


def _command_version(command: list[str]) -> tuple[bool, str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False, ""
    if result.returncode != 0:
        return False, ""
    return True, (result.stdout or result.stderr).strip().splitlines()[0] if (result.stdout or result.stderr).strip() else ""


def _dependency_checks() -> dict:
    python_version = tuple(sys.version_info[:3])
    podman_available = shutil.which("podman") is not None
    compose_ok = False
    compose_version = ""
    if podman_available:
        try:
            result = _podman(["compose", "version"], check=False, timeout=15)
            compose_ok = result.returncode == 0
            compose_version = (result.stdout or result.stderr).strip().splitlines()[0] if compose_ok else ""
        except DeploymentError:
            compose_ok = False
    node_ok, node_version = _command_version(["node", "--version"])
    opencode_ok, opencode_version = _command_version(["opencode", "--version"])
    return {
        "python": {"ok": python_version >= (3, 10), "version": ".".join(map(str, python_version))},
        "podman": {"ok": podman_available and compose_ok, "version": compose_version},
        "node": {"ok": node_ok and _version_tuple(node_version) >= (22,), "version": node_version},
        "opencode": {"ok": opencode_ok and _version_tuple(opencode_version) >= (2, 0, 4), "version": opencode_version},
    }


def _port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _env_conflicts() -> list[str]:
    present = [name for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY") if os.environ.get(name)]
    if len(present) == 2:
        return ["LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY override managed Langfuse credentials"]
    if present:
        return [f"{present[0]} is set without its matching Langfuse credential"]
    return []


def preflight() -> dict:
    checks = _dependency_checks()
    errors: list[str] = []
    for name, result in checks.items():
        if not result["ok"]:
            errors.append(f"{name} prerequisite is missing or unsupported")
    for port in (3000, 9090):
        available = _port_available(port)
        checks[f"port_{port}"] = {"ok": available, "port": port}
        if not available:
            errors.append(f"required loopback port {port} is already in use")
    warnings = _env_conflicts()
    if warnings and warnings[0].startswith("LANGFUSE_PUBLIC_KEY and "):
        errors.append(warnings.pop(0))
    return {"ok": not errors, "checks": checks, "warnings": warnings, "errors": errors}


def _http_request(url: str, *, headers: dict[str, str] | None = None, parse_json: bool) -> object:
    request = Request(url, headers=headers or {}, method="GET")
    try:
        with urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            status = response.getcode()
            body = response.read()
    except HTTPError as exc:
        raise DeploymentError(f"HTTP GET {urlsplit(url).path} returned {exc.code}") from exc
    except (URLError, OSError, TimeoutError) as exc:
        raise DeploymentError(f"HTTP GET {urlsplit(url).path} failed") from exc
    if status is not None and not 200 <= status < 300:
        raise DeploymentError(f"HTTP GET {urlsplit(url).path} returned {status}")
    if not parse_json:
        return True
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DeploymentError(f"HTTP GET {urlsplit(url).path} returned invalid JSON") from exc


def _http_post_json(
    url: str,
    payload: dict,
    *,
    headers: dict[str, str] | None = None,
) -> object:
    merged = {"Content-Type": "application/json", **(headers or {})}
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=merged,
        method="POST",
    )
    try:
        with urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            status = response.getcode()
            body = response.read()
    except HTTPError as exc:
        raise DeploymentError(f"HTTP POST {urlsplit(url).path} returned {exc.code}") from exc
    except (URLError, OSError, TimeoutError) as exc:
        raise DeploymentError(f"HTTP POST {urlsplit(url).path} failed") from exc
    if status is not None and not 200 <= status < 300:
        raise DeploymentError(f"HTTP POST {urlsplit(url).path} returned {status}")
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DeploymentError(f"HTTP POST {urlsplit(url).path} returned invalid JSON") from exc


def _http_ok(path: str) -> bool:
    try:
        _http_request(BASE_URL + path, parse_json=False)
        return True
    except DeploymentError:
        return False


def _parse_compose_ps(raw: str) -> list[dict]:
    if not raw.strip():
        return []
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = []
        for line in raw.splitlines():
            try:
                payload.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    if isinstance(payload, dict):
        payload = payload.get("services", payload.get("data", [payload]))
    if not isinstance(payload, list):
        raise DeploymentError("Podman Compose status returned an invalid format")
    return [item for item in payload if isinstance(item, dict)]


def _status_rows() -> list[dict]:
    result = _podman(_compose_args() + ["ps", "--format", "json"], check=False, timeout=30)
    if result.returncode != 0:
        raise DeploymentError("Podman Compose status failed")
    rows: list[dict] = []
    for item in _parse_compose_ps(result.stdout):
        labels = item.get("Labels") or item.get("labels") or {}
        if isinstance(labels, str):
            try:
                labels = json.loads(labels)
            except json.JSONDecodeError:
                labels = {}
        service = labels.get("com.docker.compose.service") if isinstance(labels, dict) else None
        service = service or item.get("Service") or item.get("service") or item.get("Name") or "unknown"
        if isinstance(service, (list, tuple)):
            service = service[0] if service else "unknown"
        raw_state = item.get("State") or item.get("state") or item.get("Status") or item.get("status") or "unknown"
        if isinstance(raw_state, dict):
            raw_state = raw_state.get("Status") or raw_state.get("State") or "unknown"
        state = str(raw_state).lower()
        raw_health = item.get("Health") or item.get("health") or ""
        health = str(raw_health).lower() if raw_health else ""
        if not health:
            status_text = str(item.get("Status") or item.get("status") or "")
            match = re.search(r"\(([^()]*)\)\s*$", status_text)
            if match:
                candidate = re.sub(r"^health:\s*", "", match.group(1), flags=re.I).strip().lower()
                if candidate in {"healthy", "unhealthy", "starting", "degraded"}:
                    health = candidate
        raw_pid = item.get("Pid", item.get("pid"))
        if isinstance(raw_pid, str) and raw_pid.strip().isdigit():
            pid = int(raw_pid.strip())
        elif isinstance(raw_pid, int):
            pid = raw_pid
        else:
            pid = None
        rows.append({"service": str(service), "state": state, "health": health, "pid": pid})
    return sorted(rows, key=lambda row: row["service"])


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return True


def _is_stale(row: dict) -> bool:
    if row["state"] != "running":
        return False
    pid = row.get("pid")
    if pid == 0:
        return True
    return isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 and not _pid_alive(pid)


def status() -> dict:
    root = deployment_root()
    initialized = _env_path().is_file() and _compose_path().is_file()
    result: dict = {
        "ok": True,
        "initialized": initialized,
        "project": PROJECT_NAME,
        "root": str(root),
        "url": BASE_URL,
        "services": [],
        "stale": [],
        "web": {"health": False, "ready": False},
        "healthy": False,
    }
    if not initialized:
        return result
    try:
        services = _status_rows()
    except DeploymentError as exc:
        result.update({"ok": False, "error": str(exc)})
        return result
    result["services"] = services
    result["stale"] = sorted(row["service"] for row in services if _is_stale(row))
    result["web"] = {
        "health": _http_ok("/api/public/health?failIfDatabaseUnavailable=true"),
        "ready": _http_ok("/api/public/ready"),
    }
    running = {
        row["service"]
        for row in services
        if row["state"] == "running" and row["health"] in ("", "healthy") and not _is_stale(row)
    }
    result["healthy"] = EXPECTED_SERVICES <= running and all(result["web"].values())
    return result


def _wait_for_ready(
    timeout: float = READY_TIMEOUT_SECONDS,
    interval: float = READY_INTERVAL_SECONDS,
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        latest = status()
        if latest["healthy"]:
            return latest
        if latest["stale"]:
            raise StaleDeploymentError(latest["stale"])
        time.sleep(interval)
    raise DeploymentError("Langfuse did not become healthy before the readiness timeout")


def _recover_stale(services: list[str]) -> dict:
    removed: list[str] = []
    for service in services:
        listing = _podman(
            [
                "ps",
                "-a",
                "--filter",
                f"label=com.docker.compose.project={PROJECT_NAME}",
                "--filter",
                f"label=com.docker.compose.service={service}",
                "--format",
                "{{.ID}}",
            ],
            check=False,
            timeout=30,
        )
        if listing.returncode != 0:
            raise DeploymentError(f"cannot inspect the stale {service} container")
        ids = [line.strip() for line in listing.stdout.splitlines() if line.strip()]
        if ids:
            _podman(["rm", "-f", *ids], check=False, timeout=120)
            removed.extend(ids)
    _podman(_compose_args() + ["up", "-d", "--no-deps", *services], timeout=300)
    return {"services": list(services), "removed": removed}


def up() -> dict:
    if not _env_path().is_file() or not _compose_path().is_file():
        raise DeploymentError("deployment is not initialized; run setup first")
    _load_environment()
    try:
        managed = _compose_path().read_bytes() == TEMPLATE_PATH.read_bytes()
    except OSError as exc:
        raise DeploymentError("deployment Compose file cannot be verified") from exc
    if not managed:
        raise DeploymentError("deployment Compose file differs from the managed template; run setup first")
    _podman(_compose_args() + ["up", "-d", "--remove-orphans"], timeout=300)
    recovered: list[str] = []
    for attempt in (1, 2):
        try:
            result = _wait_for_ready()
        except StaleDeploymentError as exc:
            if attempt == 2:
                raise
            _recover_stale(exc.services)
            recovered = exc.services
            continue
        return {**result, "ok": result["healthy"], "recovered": recovered}
    raise DeploymentError("Langfuse readiness failed after recreating stale containers")


def down() -> dict:
    if not _compose_path().is_file():
        return {"ok": True, "project": PROJECT_NAME, "stopped": False}
    _podman(_compose_args(include_env=_env_path().is_file()) + ["down", "--remove-orphans"], timeout=180)
    return {"ok": True, "project": PROJECT_NAME, "stopped": True}


def _permission_checks() -> dict:
    root = deployment_root()
    paths = {"root": root, "compose": _compose_path(), "env": _env_path()}
    modes: dict[str, int | None] = {}
    owners: dict[str, int | None] = {}
    errors: list[str] = []
    for name, path in paths.items():
        if path.is_symlink():
            modes[name] = None
            owners[name] = None
            errors.append(f"{name} path must not be a symlink")
        elif not path.exists():
            modes[name] = None
            owners[name] = None
            errors.append(f"{name} path is missing")
        else:
            metadata = path.stat()
            mode = stat.S_IMODE(metadata.st_mode)
            modes[name] = mode
            owners[name] = metadata.st_uid
            expected = 0o700 if name == "root" else 0o600
            if mode != expected:
                errors.append(f"{name} mode must be {expected:04o}")
            if metadata.st_uid != os.getuid():
                errors.append(f"{name} must be owned by the current user")
    return {"ok": not errors, "modes": modes, "owners": owners, "errors": errors}


def _compose_contract_errors() -> list[str]:
    try:
        text = TEMPLATE_PATH.read_text(encoding="utf-8")
    except OSError:
        return ["Langfuse Compose template is missing"]
    errors: list[str] = []
    if not re.search(r"^name: kem-observe-langfuse$", text, re.M):
        errors.append("Compose project name is not fixed")
    for image in (
        "docker.langfuse.com/langfuse/langfuse-worker:4.85.0",
        "docker.langfuse.com/langfuse/langfuse:4.85.0",
    ):
        if image not in text:
            errors.append(f"Compose image is not pinned: {image}")
    if "langfuse-ai-gateway" in text or "ai-gateway:" in text:
        errors.append("Compose must not include the AI Gateway")
    published = set(re.findall(r'^\s*-\s*"((?:\d+\.\d+\.\d+\.\d+):\d+:\d+)"\s*$', text, re.M))
    if published != {"127.0.0.1:3000:3000", "127.0.0.1:9090:9000"}:
        errors.append("Compose publishes ports other than the two loopback contract ports")
    if len(re.findall(r"^    ports:$", text, re.M)) != 2:
        errors.append("Compose must publish only web and MinIO")
    if 'TELEMETRY_ENABLED: "false"' not in text:
        errors.append("Langfuse telemetry is not disabled")
    for probe in ("http://langfuse-web:3000/api/public/health", "http://langfuse-worker:3030/api/health"):
        if probe not in text:
            errors.append(f"Compose healthcheck is missing: {probe}")
    for volume in VOLUME_NAMES:
        if f"  {volume}:" not in text:
            errors.append(f"Compose persistent volume is missing: {volume}")
    if "CHANGEME" in text.upper():
        errors.append("Compose contains a CHANGEME placeholder")
    return errors


def doctor() -> dict:
    errors: list[str] = []
    warnings = _env_conflicts()
    dependencies = _dependency_checks()
    for name, result in dependencies.items():
        if not result["ok"]:
            errors.append(f"{name} prerequisite is missing or unsupported")
    permissions = _permission_checks()
    errors.extend(permissions["errors"])
    compose_errors = _compose_contract_errors()
    errors.extend(compose_errors)
    deployed_compose_errors: list[str] = []
    if _compose_path().is_file():
        try:
            if _compose_path().read_bytes() != TEMPLATE_PATH.read_bytes():
                deployed_compose_errors.append("deployed Compose file differs from the managed template")
        except OSError:
            deployed_compose_errors.append("deployed Compose file cannot be compared with the managed template")
    errors.extend(deployed_compose_errors)
    env_errors: list[str] = []
    if _env_path().is_file():
        try:
            env_errors = _environment_errors(_parse_environment(_env_path().read_text(encoding="utf-8")))
        except (OSError, DeploymentError) as exc:
            env_errors = [str(exc)]
    else:
        env_errors = ["deployment env is missing"]
    errors.extend(env_errors)
    service_status = status()
    if service_status["stale"]:
        errors.append(
            "Langfuse containers are running without a live process ("
            + ", ".join(service_status["stale"])
            + "); run kem-observe up to recreate them"
        )
    elif not service_status["healthy"]:
        errors.append("Langfuse services are not healthy")
    ports = {str(port): _port_available(port) for port in (3000, 9090)}
    for port, available in ports.items():
        if not available and not service_status["web"]["ready"]:
            errors.append(f"loopback port {port} is occupied by an unrecognized service")
    return {
        "ok": not errors,
        "checks": {
            "dependencies": dependencies,
            "permissions": permissions,
            "compose": {"ok": not compose_errors, "errors": compose_errors},
            "deployed_compose": {"ok": not deployed_compose_errors, "errors": deployed_compose_errors},
            "environment": {"ok": not env_errors, "errors": env_errors},
            "services": service_status,
            "ports": ports,
        },
        "warnings": warnings,
        "errors": errors,
    }


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _parse_since(value: str) -> dt.datetime:
    if not isinstance(value, str) or not value.strip():
        raise DeploymentError("since must be an ISO 8601 timestamp")
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise DeploymentError("since must be an ISO 8601 timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _format_timestamp(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _contains_nonce(value: object, nonce: str) -> bool:
    if isinstance(value, str):
        return nonce in value
    try:
        rendered = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        rendered = str(value)
    return nonce in rendered


def _is_root(row: dict) -> bool:
    if "isRootObservation" in row:
        return row.get("isRootObservation") is True
    return not row.get("parentObservationId")


def _is_descendant(row: dict, root_id: str, by_id: dict[str, dict]) -> bool:
    current = row.get("parentObservationId")
    seen: set[str] = set()
    while current:
        if current == root_id:
            return True
        if current in seen:
            return False
        seen.add(current)
        parent = by_id.get(current)
        if not parent:
            return False
        current = parent.get("parentObservationId")
    return False


def _matching_traces(observations: list[dict], nonce: str) -> list[dict]:
    grouped: dict[str, list[dict]] = {}
    by_id: dict[str, dict] = {}
    for row in observations:
        if not isinstance(row, dict):
            continue
        trace_id = row.get("traceId")
        observation_id = row.get("id")
        if isinstance(trace_id, str):
            grouped.setdefault(trace_id, []).append(row)
        if isinstance(observation_id, str):
            by_id[observation_id] = row
    matches: list[dict] = []
    for trace_id, rows in sorted(grouped.items()):
        for root in rows:
            root_id = root.get("id")
            if (
                root.get("name") != "opencode.turn"
                or not isinstance(root_id, str)
                or not _is_root(root)
                or not _contains_nonce(root.get("input"), nonce)
            ):
                continue
            generations = sorted(
                row["id"]
                for row in rows
                if row.get("type") == "GENERATION"
                and isinstance(row.get("id"), str)
                and row["id"] != root_id
                and _is_descendant(row, root_id, by_id)
            )
            if generations:
                matches.append(
                    {
                        "traceId": trace_id,
                        "rootObservationId": root_id,
                        "generationIds": generations,
                        "uiUrl": f"{BASE_URL}/project/local/traces/{quote(trace_id, safe='')}",
                    }
                )
                break
    return matches


def verify_observations(nonce: str, since: str) -> dict:
    if not isinstance(nonce, str) or not nonce.strip() or len(nonce) > 200 or any(ord(char) < 32 for char in nonce):
        raise DeploymentError("nonce must be a non-empty printable string of at most 200 characters")
    start = _parse_since(since)
    end = _utcnow()
    if start >= end:
        raise DeploymentError("since must be earlier than the verification time")
    creds = credentials()
    token = base64.b64encode(f"{creds['publicKey']}:{creds['secretKey']}".encode("utf-8")).decode("ascii")
    headers = {"Authorization": f"Basic {token}", "Accept": "application/json"}
    parameters = {
        "fields": OBSERVATION_FIELDS,
        "parseIoAsJson": "false",
        "fromStartTime": _format_timestamp(start),
        "toStartTime": _format_timestamp(end),
        "environment": ENVIRONMENT,
        "userId": USER_ID,
        "limit": str(PAGE_SIZE),
    }
    observations: list[dict] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()
    pages = 0
    for _ in range(MAX_PAGES):
        query = dict(parameters)
        if cursor:
            query["cursor"] = cursor
        payload = _http_request(
            BASE_URL + OBSERVATIONS_PATH + "?" + urlencode(query),
            headers=headers,
            parse_json=True,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise DeploymentError("Observations API v2 returned an invalid response")
        observations.extend(payload["data"])
        pages += 1
        meta = payload.get("meta") or {}
        next_cursor = meta.get("cursor") if isinstance(meta, dict) else None
        if not next_cursor:
            break
        if not isinstance(next_cursor, str) or next_cursor in seen_cursors:
            raise DeploymentError("Observations API v2 returned an invalid or repeated cursor")
        seen_cursors.add(next_cursor)
        cursor = next_cursor
    else:
        raise DeploymentError("Observations API v2 pagination exceeded the safety bound")
    matches = _matching_traces(observations, nonce)
    return {
        "ok": bool(matches),
        "nonce": nonce,
        "since": _format_timestamp(start),
        "through": _format_timestamp(end),
        "pages": pages,
        "observations": len(observations),
        "traces": matches,
        "reason": None if matches else "no matching opencode.turn root with a GENERATION child was found",
    }


def _parse_iso(value: object) -> dt.datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _latest_label(row: dict) -> str | None:
    raw = row.get("input")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            return None
    messages = raw if isinstance(raw, list) else [raw] if isinstance(raw, dict) else []
    for message in messages:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text = " ".join(
                part["text"]
                for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )
        else:
            continue
        text = " ".join(text.split())
        if text:
            return text[:80]
    return None


def _latest_tokens(row: dict) -> int | None:
    usage = row.get("usageDetails")
    if not isinstance(usage, dict):
        return None
    total = usage.get("total")
    if isinstance(total, (int, float)) and not isinstance(total, bool):
        return int(total)
    parts = [
        value
        for value in usage.values()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    ]
    return int(sum(parts)) if parts else None


def _latest_duration_ms(row: dict) -> int | None:
    start = _parse_iso(row.get("startTime"))
    end = _parse_iso(row.get("endTime"))
    if start is None or end is None:
        return None
    return max(0, int((end - start).total_seconds() * 1000))


def _trace_rollup(trace_id: str) -> dict:
    creds = credentials()
    token = base64.b64encode(f"{creds['publicKey']}:{creds['secretKey']}".encode("utf-8")).decode("ascii")
    parameters = {
        "fields": "core,basic,usage",
        "parseIoAsJson": "false",
        "traceId": trace_id,
        "limit": "100",
    }
    payload = _http_request(
        BASE_URL + OBSERVATIONS_PATH + "?" + urlencode(parameters),
        headers={"Authorization": f"Basic {token}", "Accept": "application/json"},
        parse_json=True,
    )
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise DeploymentError("Observations API v2 returned an invalid response")
    tokens = 0
    priced = False
    cost = 0.0
    errors = 0
    tools = 0
    observed_tokens = False
    for row in payload["data"]:
        if not isinstance(row, dict):
            continue
        if str(row.get("level", "")).upper() == "ERROR":
            errors += 1
        if row.get("type") == "TOOL":
            tools += 1
        if row.get("type") == "GENERATION":
            row_tokens = _latest_tokens(row)
            if row_tokens is not None:
                tokens += row_tokens
                observed_tokens = True
            row_cost = row.get("totalCost")
            if isinstance(row_cost, (int, float)) and not isinstance(row_cost, bool):
                cost += float(row_cost)
                priced = True
    return {
        "tokens": tokens if observed_tokens else None,
        "cost": round(cost, 6) if priced else None,
        "errors": errors,
        "toolCount": tools,
    }


def latest_trace(since: str, session: str | None = None, harness: str = "opencode") -> dict:
    start = _parse_since(since)
    end = _utcnow()
    if start >= end:
        raise DeploymentError("since must be earlier than the lookup time")
    turn_names = _resolve_turn_names(harness)
    creds = credentials()
    token = base64.b64encode(f"{creds['publicKey']}:{creds['secretKey']}".encode("utf-8")).decode("ascii")
    parameters = {
        "fields": LATEST_FIELDS,
        "parseIoAsJson": "false",
        "fromStartTime": _format_timestamp(start),
        "toStartTime": _format_timestamp(end),
        "environment": ENVIRONMENT,
        "userId": USER_ID,
        "isRootObservation": "true",
        "limit": "100",
    }
    if len(turn_names) == 1:
        parameters["name"] = turn_names[0]
    if session:
        parameters["sessionId"] = session
    payload = _http_request(
        BASE_URL + OBSERVATIONS_PATH + "?" + urlencode(parameters),
        headers={"Authorization": f"Basic {token}", "Accept": "application/json"},
        parse_json=True,
    )
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise DeploymentError("Observations API v2 returned an invalid response")
    epoch = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    rows = [
        row
        for row in payload["data"]
        if isinstance(row, dict)
        and row.get("name") in turn_names
        and isinstance(row.get("traceId"), str)
    ]
    rows.sort(key=lambda row: _parse_iso(row.get("startTime")) or epoch, reverse=True)
    if not rows:
        label = _turn_missing_label(harness, turn_names)
        return {
            "ok": False,
            "session": session,
            "reason": (
                f"no {label} trace found for session {session} in the lookback window"
                if session
                else f"no {label} trace found in the lookback window"
            ),
            "since": _format_timestamp(start),
            "through": _format_timestamp(end),
        }
    row = rows[0]
    trace_id = row["traceId"]
    trace_name = row.get("traceName")
    tokens = _latest_tokens(row)
    cost = row.get("totalCost")
    errors = 0
    tool_count = 0
    try:
        rollup = _trace_rollup(trace_id)
    except DeploymentError:
        rollup = {}
    if rollup.get("tokens") is not None:
        tokens = rollup["tokens"]
    if rollup.get("cost") is not None:
        cost = rollup["cost"]
    if rollup:
        errors = rollup.get("errors", 0)
        tool_count = rollup.get("toolCount", 0)
    return {
        "ok": True,
        "session": session,
        "since": _format_timestamp(start),
        "through": _format_timestamp(end),
        "trace": {
            "traceId": trace_id,
            "traceName": trace_name if isinstance(trace_name, str) else None,
            "label": _latest_label(row) or (trace_name if isinstance(trace_name, str) else None),
            "harness": _harness_for_turn_name(row.get("name")),
            "observationId": row.get("id"),
            "startTime": row.get("startTime"),
            "durationMs": _latest_duration_ms(row),
            "tokens": tokens,
            "cost": cost,
            "errors": errors,
            "toolCount": tool_count,
            "sessionId": row.get("sessionId"),
            "userId": row.get("userId"),
            "uiUrl": (
                f"{BASE_URL}/project/local/traces/{quote(trace_id, safe='')}"
                f"?view={TIMELINE_VIEW}"
            ),
        },
    }


def _parse_io(value: object) -> object:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return {}
    return value


def _flatten_text_values(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        texts: list[str] = []
        for item in value:
            texts.extend(_flatten_text_values(item))
        return texts
    if isinstance(value, dict):
        texts = []
        for item in value.values():
            texts.extend(_flatten_text_values(item))
        return texts
    return []


def _injected_skills(rows: list[dict]) -> list[str]:
    generations: list[tuple[dt.datetime, dict]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("type") != "GENERATION":
            continue
        started = _parse_iso(row.get("startTime"))
        if started is not None:
            generations.append((started, row))
    if not generations:
        return []
    generations.sort(key=lambda item: item[0])
    payload = _parse_io(generations[0][1].get("input"))
    if not isinstance(payload, dict):
        return []
    skills: list[str] = []
    seen: set[str] = set()
    for text in _flatten_text_values(payload.get("system")):
        for match in INJECTED_SKILL_RE.finditer(text):
            skill_id = match.group(1)
            if skill_id not in seen:
                seen.add(skill_id)
                skills.append(skill_id)
    return skills


def _skill_anchor(row: dict) -> tuple[str, str] | None:
    """Return (skill, anchor kind) when a TOOL observation starts a skill episode."""
    if row.get("type") != "TOOL":
        return None
    payload = _parse_io(row.get("input"))
    if not isinstance(payload, dict):
        return None
    if row.get("name") == "skill":
        skill_id = payload.get("id") or payload.get("name") or payload.get("skill")
        if isinstance(skill_id, str) and skill_id:
            return skill_id, "skill-tool"
        return None
    if row.get("name") == "read":
        path = payload.get("path") or payload.get("filePath") or payload.get("file_path")
        if isinstance(path, str):
            normalized = path.replace("\\", "/")
            if normalized == "SKILL.md" or normalized.endswith("/SKILL.md"):
                parts = [part for part in normalized.split("/") if part]
                if len(parts) >= 2 and parts[-2] not in {".", ".."}:
                    return parts[-2], "skill-read"
    return None


def _episode_spans(
    root: dict, rows: list[dict]
) -> list[tuple[str | None, str, dt.datetime, dt.datetime, list[dict]]]:
    """Return (skill, anchor, span start, span end, member rows) for each episode span."""
    root_id = root.get("id")
    trace_id = root.get("traceId")
    root_start = _parse_iso(root.get("startTime"))
    if root_start is None or not isinstance(trace_id, str):
        return []
    usable: list[tuple[dt.datetime, dict]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("id") == root_id:
            continue
        started = _parse_iso(row.get("startTime"))
        if started is not None:
            usable.append((started, row))
    usable.sort(key=lambda item: item[0])
    root_end = _parse_iso(root.get("endTime"))
    if root_end is None:
        ends = [end for end in (_parse_iso(row.get("endTime")) for _, row in usable) if end is not None]
        root_end = max(ends) if ends else root_start

    anchors: list[tuple[dt.datetime, str, str]] = []
    for started, row in usable:
        anchor = _skill_anchor(row)
        if anchor is not None:
            anchors.append((started, anchor[0], anchor[1]))

    spans: list[tuple[str | None, str, dt.datetime, dt.datetime]] = []
    if not anchors:
        spans.append((None, "whole-turn", root_start, root_end))
    else:
        if any(started < anchors[0][0] for started, _ in usable):
            spans.append((None, "pre-skill", root_start, anchors[0][0]))
        for index, (started, skill, kind) in enumerate(anchors):
            span_end = anchors[index + 1][0] if index + 1 < len(anchors) else root_end
            spans.append((skill, kind, started, span_end))

    grouped: list[tuple[str | None, str, dt.datetime, dt.datetime, list[dict]]] = []
    for skill, kind, span_start, span_end in spans:
        is_last = span_start == spans[-1][2]
        members = [
            row
            for started, row in usable
            if span_start <= started < span_end or (is_last and started == span_end)
        ]
        grouped.append((skill, kind, span_start, span_end, members))
    return grouped


def _segment_episodes(root: dict, rows: list[dict]) -> list[dict]:
    """Split one turn's observations into skill episodes (read-side, inferred).

    Anchors are skill-tool invocations (explicit) or reads of a ``SKILL.md``
    (inferred). Observations before the first anchor form a labelled
    ``pre-skill`` episode; with no anchors the whole turn is one
    ``whole-turn`` fallback episode. This never writes to Langfuse.
    """
    trace_id = root.get("traceId")
    spans = _episode_spans(root, rows)
    if not spans or not isinstance(trace_id, str):
        return []
    injected_skills = _injected_skills(rows)
    episodes: list[dict] = []
    for skill, kind, span_start, span_end, members in spans:
        generations = 0
        tokens: int | None = None
        cost: float | None = None
        errors = 0
        first_error: dict | None = None
        tools_by_name: dict[str, int] = {}
        for row in members:
            if str(row.get("level", "")).upper() == "ERROR":
                errors += 1
                if first_error is None:
                    first_error = {
                        "name": row.get("name"),
                        "type": row.get("type"),
                        "startTime": row.get("startTime"),
                        "durationMs": _latest_duration_ms(row),
                    }
            if row.get("type") == "TOOL":
                name = row.get("name") if isinstance(row.get("name"), str) else "unknown"
                tools_by_name[name] = tools_by_name.get(name, 0) + 1
            if row.get("type") == "GENERATION":
                generations += 1
                row_tokens = _latest_tokens(row)
                if row_tokens is not None:
                    tokens = row_tokens if tokens is None else tokens + row_tokens
                row_cost = row.get("totalCost")
                if isinstance(row_cost, (int, float)) and not isinstance(row_cost, bool):
                    cost = float(row_cost) if cost is None else cost + float(row_cost)
        episodes.append(
            {
                "skill": skill,
                "anchor": kind,
                "injectedSkills": list(injected_skills),
                "traceId": trace_id,
                "label": _latest_label(root),
                "startTime": _format_timestamp(span_start),
                "endTime": _format_timestamp(span_end),
                "durationMs": max(0, int((span_end - span_start).total_seconds() * 1000)),
                "generations": generations,
                "toolCount": sum(tools_by_name.values()),
                "toolsByName": dict(sorted(tools_by_name.items())),
                "tokens": tokens,
                "cost": round(cost, 6) if cost is not None else None,
                "errors": errors,
                "firstError": first_error,
                "observationCount": len(members),
                "uiUrl": (
                    f"{BASE_URL}/project/local/traces/{quote(trace_id, safe='')}"
                    f"?view={TIMELINE_VIEW}"
                ),
            }
        )
    return episodes


def scoped_rows(root: dict, rows: list[dict], skill: str) -> list[dict]:
    """Return member step rows of the first episode matching ``skill`` in one trace.

    The root row is excluded from the members. Raises ``DeploymentError``
    when no episode in the trace matches ``skill``.
    """
    for span_skill, _kind, _span_start, _span_end, members in _episode_spans(root, rows):
        if span_skill == skill:
            return list(members)
    raise DeploymentError(f"skill {skill!r} not found in trace {root.get('traceId')!r}")


def _fetch_observation_rows(parameters: dict[str, str], headers: dict[str, str]) -> list[dict]:
    observations: list[dict] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()
    for _ in range(MAX_PAGES):
        query = dict(parameters)
        if cursor:
            query["cursor"] = cursor
        payload = _http_request(
            BASE_URL + OBSERVATIONS_PATH + "?" + urlencode(query),
            headers=headers,
            parse_json=True,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise DeploymentError("Observations API v2 returned an invalid response")
        observations.extend(row for row in payload["data"] if isinstance(row, dict))
        meta = payload.get("meta") or {}
        next_cursor = meta.get("cursor") if isinstance(meta, dict) else None
        if not next_cursor:
            break
        if not isinstance(next_cursor, str) or next_cursor in seen_cursors:
            raise DeploymentError("Observations API v2 returned an invalid or repeated cursor")
        seen_cursors.add(next_cursor)
        cursor = next_cursor
    else:
        raise DeploymentError("Observations API v2 pagination exceeded the safety bound")
    return observations


def fetch_trace_rows(trace_id: str) -> tuple[dict, list[dict]]:
    """Fetch one trace's paginated observation rows and its root row.

    Returns ``(root, rows)`` where ``rows`` is the full paginated row list
    including the root: pass it through ``scoped_rows`` (or exclude the
    root) before handing step rows to alignment. Raises
    ``DeploymentError`` when the trace has no known harness root row.
    """
    if not isinstance(trace_id, str) or not trace_id:
        raise DeploymentError("traceId must be a non-empty string")
    creds = credentials()
    token = base64.b64encode(f"{creds['publicKey']}:{creds['secretKey']}".encode("utf-8")).decode("ascii")
    rows = _fetch_observation_rows(
        {
            "fields": OBSERVATION_FIELDS,
            "parseIoAsJson": "false",
            "traceId": trace_id,
            "limit": str(PAGE_SIZE),
        },
        {"Authorization": f"Basic {token}", "Accept": "application/json"},
    )
    root = next(
        (row for row in rows if row.get("name") in ALL_TURN_NAMES and _is_root(row)),
        None,
    )
    if root is None:
        raise DeploymentError(f"no root observation found for traceId {trace_id}")
    return root, rows


SCORE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _scores_path() -> Path:
    return _env_path().parent / "scores.jsonl"


def _validate_score_id(value: object, label: str) -> str:
    if not isinstance(value, str) or not SCORE_ID_RE.match(value):
        raise DeploymentError(f"{label} must be a plain id (letters, digits, '-', '_', '.')")
    return value


def _load_scores() -> list[dict]:
    """Local score ledger: the CLI's source of truth for episode summaries.

    This deployment runs Langfuse in events_only mode, where the public
    score-read endpoints return 404, so recorded scores cannot be read back
    from Langfuse. The ledger (deployment root, mode 0600) is therefore the
    record `episodes` aggregates; the POSTed Langfuse score is for UI
    visibility only.
    """
    path = _scores_path()
    if not path.exists():
        return []
    records: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except (TypeError, ValueError) as exc:
            raise DeploymentError(f"score ledger is corrupt: {path}") from exc
        if not isinstance(record, dict):
            raise DeploymentError(f"score ledger is corrupt: {path}")
        records.append(record)
    return records


def record_score(
    trace_id: str,
    name: str,
    value: float,
    comment: str = "",
    skill: str | None = None,
    observation_id: str | None = None,
    allow_duplicate: bool = True,
) -> dict:
    """Record one caller-supplied external check result as a score.

    The caller (operator or agent running that skill's own verification)
    supplies the value; kem-observe never runs a check or assigns a value
    itself, so nothing here is a self-grade. The score is POSTed to
    Langfuse for UI visibility, then appended to the local ledger that
    `episodes` aggregates. If the POST fails nothing is ledgered.
    With ``allow_duplicate=False`` a score whose (traceId, skill, name,
    observationId) is already ledgered is refused before any POST.
    """
    trace_id = _validate_score_id(trace_id, "traceId")
    name = _validate_score_id(name, "score name")
    if len(name) > 100:
        raise DeploymentError("score name must be at most 100 characters")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise DeploymentError("score value must be a finite number")
    if not isinstance(comment, str) or not comment.strip() or len(comment) > 1000:
        raise DeploymentError(
            "score comment is required (name the check that produced the value) "
            "and must be text of at most 1000 characters"
        )
    if skill is not None:
        skill = _validate_score_id(skill, "skill")
    if observation_id is not None:
        observation_id = _validate_score_id(observation_id, "observationId")
    if not allow_duplicate:
        for record in _load_scores():
            if (
                record.get("traceId"),
                record.get("skill"),
                record.get("name"),
                record.get("observationId"),
            ) == (trace_id, skill, name, observation_id):
                raise DeploymentError(
                    "duplicate score already recorded for "
                    f"traceId={trace_id} skill={skill!r} name={name} observationId={observation_id!r}"
                )

    creds = credentials()
    token = base64.b64encode(f"{creds['publicKey']}:{creds['secretKey']}".encode("utf-8")).decode("ascii")
    payload: dict[str, object] = {
        "name": name,
        "value": value,
        "traceId": trace_id,
        "source": "API",
    }
    if observation_id:
        payload["observationId"] = observation_id
    if comment:
        payload["comment"] = comment
    result = _http_post_json(
        BASE_URL + "/api/public/scores",
        payload,
        headers={"Authorization": f"Basic {token}", "Accept": "application/json"},
    )
    score_id = result.get("id") if isinstance(result, dict) else None
    record: dict[str, object] = {
        "id": score_id if isinstance(score_id, str) else None,
        "traceId": trace_id,
        "observationId": observation_id,
        "skill": skill,
        "name": name,
        "value": value,
        "comment": comment,
        "source": "kem-observe",
        "recordedAt": _format_timestamp(_utcnow()),
    }
    path = _scores_path()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    except OSError as exc:
        raise DeploymentError(
            f"score posted to Langfuse (id={score_id}) but the local ledger append failed: {path}"
        ) from exc
    return {
        "ok": True,
        "score": record,
        "uiUrl": (
            f"{BASE_URL}/project/local/traces/{quote(trace_id, safe='')}"
            f"?view={TIMELINE_VIEW}"
        ),
    }


def episodes(
    since: str,
    skill: str | None = None,
    trace_id: str | None = None,
    harness: str = "opencode",
) -> dict:
    """Read-side skill-episode rollup over recent harness turn traces.

    Capture is unchanged: this only reads observations back and segments each
    turn at skill anchors. It writes nothing. Ledger scores are trace-scoped
    (see `_load_scores`): every episode of a scored trace carries the same
    trace-level scores, and `scoreSummary` deduplicates by score id so
    multi-episode traces do not double-count.
    """
    start = _parse_since(since)
    end = _utcnow()
    if start >= end:
        raise DeploymentError("since must be earlier than the lookup time")
    turn_names = _resolve_turn_names(harness)
    creds = credentials()
    token = base64.b64encode(f"{creds['publicKey']}:{creds['secretKey']}".encode("utf-8")).decode("ascii")
    headers = {"Authorization": f"Basic {token}", "Accept": "application/json"}

    roots: list[dict] = []
    rows_by_trace: dict[str, list[dict]] = {}
    truncated = False
    if trace_id:
        rows = _fetch_observation_rows(
            {
                "fields": OBSERVATION_FIELDS,
                "parseIoAsJson": "false",
                "traceId": trace_id,
                "limit": str(PAGE_SIZE),
            },
            headers,
        )
        rows_by_trace[trace_id] = rows
        roots = [
            row
            for row in rows
            if row.get("name") in turn_names and _is_root(row)
        ]
    else:
        parameters = {
            "fields": LATEST_FIELDS,
            "parseIoAsJson": "false",
            "fromStartTime": _format_timestamp(start),
            "toStartTime": _format_timestamp(end),
            "environment": ENVIRONMENT,
            "userId": USER_ID,
            "isRootObservation": "true",
            "limit": str(PAGE_SIZE),
        }
        if len(turn_names) == 1:
            parameters["name"] = turn_names[0]
        root_rows = _fetch_observation_rows(parameters, headers)
        epoch = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
        roots = [
            row
            for row in root_rows
            if row.get("name") in turn_names and isinstance(row.get("traceId"), str)
        ]
        roots.sort(key=lambda row: _parse_iso(row.get("startTime")) or epoch, reverse=True)
        scan_limit = EPISODE_SKILL_SCAN_LIMIT if skill is not None else EPISODE_TRACE_LIMIT
        truncated = len(roots) > scan_limit
        roots = roots[:scan_limit]

    if not roots:
        label = _turn_missing_label(harness, turn_names)
        return {
            "ok": False,
            "since": _format_timestamp(start),
            "through": _format_timestamp(end),
            "skill": skill,
            "tracesExamined": 0,
            "tracesTruncated": False,
            "episodes": [],
            "episodeSummary": {
                "count": 0,
                "traces": 0,
                "medianDurationMs": None,
                "medianTokens": None,
                "errors": 0,
            },
            "scoreSummary": {},
            "reason": (
                f"no {label} trace found for traceId {trace_id}"
                if trace_id
                else f"no {label} trace found in the lookback window"
            ),
        }

    found: list[dict] = []
    for root in roots:
        root_trace_id = root.get("traceId")
        if not isinstance(root_trace_id, str):
            continue
        rows = rows_by_trace.get(root_trace_id)
        if rows is None:
            rows = _fetch_observation_rows(
                {
                    "fields": OBSERVATION_FIELDS,
                    "parseIoAsJson": "false",
                    "traceId": root_trace_id,
                    "limit": str(PAGE_SIZE),
                },
                headers,
            )
            rows_by_trace[root_trace_id] = rows
        local_root = next(
            (row for row in rows if row.get("id") == root.get("id")),
            root,
        )
        found.extend(_segment_episodes(local_root, rows))

    if skill is not None:
        traces_with_skill = {
            episode.get("traceId") for episode in found if episode.get("skill") == skill
        }
        first_episodes: set[int] = set()
        seen_traces: set[object] = set()
        for episode in found:
            trace_key = episode.get("traceId")
            if trace_key not in seen_traces:
                seen_traces.add(trace_key)
                first_episodes.add(id(episode))
        filtered: list[dict] = []
        for episode in found:
            if episode.get("skill") == skill:
                filtered.append(episode)
            elif (
                skill in (episode.get("injectedSkills") or [])
                and id(episode) in first_episodes
                and episode.get("traceId") not in traces_with_skill
            ):
                episode["anchorKind"] = "skill-injected-turn"
                filtered.append(episode)
        found = filtered
    found.sort(key=lambda episode: episode.get("startTime") or "", reverse=True)

    scores_by_trace: dict[str, list[dict]] = {}
    for record in _load_scores():
        record_trace = record.get("traceId")
        if isinstance(record_trace, str):
            scores_by_trace.setdefault(record_trace, []).append(record)
    summary_values: dict[str, list[float]] = {}
    seen_score_ids: set[object] = set()
    for episode in found:
        attached: list[dict] = []
        for record in scores_by_trace.get(str(episode.get("traceId")), []):
            attached.append(
                {
                    key: record.get(key)
                    for key in ("id", "name", "value", "comment", "skill", "observationId", "recordedAt")
                }
            )
            dedupe_key = record.get("id") or (
                record.get("traceId"),
                record.get("name"),
                record.get("value"),
                record.get("recordedAt"),
            )
            if dedupe_key in seen_score_ids:
                continue
            seen_score_ids.add(dedupe_key)
            score_name = record.get("name")
            score_value = record.get("value")
            if (
                isinstance(score_name, str)
                and isinstance(score_value, (int, float))
                and not isinstance(score_value, bool)
            ):
                summary_values.setdefault(score_name, []).append(float(score_value))
        episode["scores"] = attached
    durations = [
        episode["durationMs"] for episode in found if isinstance(episode.get("durationMs"), int)
    ]
    token_values = [
        episode["tokens"] for episode in found if isinstance(episode.get("tokens"), int)
    ]
    episode_summary = {
        "count": len(found),
        "traces": len({episode.get("traceId") for episode in found}),
        "medianDurationMs": statistics.median(durations) if durations else None,
        "medianTokens": statistics.median(token_values) if token_values else None,
        "errors": sum(episode.get("errors") or 0 for episode in found),
    }
    score_summary = {
        score_name: {
            "count": len(values),
            "mean": round(sum(values) / len(values), 6),
            "min": min(values),
            "max": max(values),
        }
        for score_name, values in sorted(summary_values.items())
    }
    return {
        "ok": bool(found),
        "since": _format_timestamp(start),
        "through": _format_timestamp(end),
        "skill": skill,
        "tracesExamined": len(roots),
        "tracesTruncated": truncated,
        "episodes": found,
        "episodeSummary": episode_summary,
        "scoreSummary": score_summary,
        "reason": None
        if found
        else (f"no skill episodes matched {skill!r}" if skill else "no episodes found"),
    }
