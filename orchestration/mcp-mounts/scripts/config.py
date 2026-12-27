from __future__ import annotations

import math
import os
import re
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

try:
    import tomllib as _tomllib
except ModuleNotFoundError:
    _tomllib = None

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_MISSING = 3
EXIT_TIMEOUT = 124

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
ENV_VAR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ALLOWED_TRUST = frozenset({"ro", "rw"})
ALLOWED_TOP_KEYS = frozenset({"groups"})
ALLOWED_GROUP_KEYS = frozenset({"description", "trust", "timeout", "servers"})
ALLOWED_SERVER_KEYS = frozenset({"uri", "bearer_token_env", "resources", "command"})
UPSTREAM_RPC_CEILING_SECS = 5


class MountsError(Exception):
    def __init__(self, message: str, exit_code: int = EXIT_ERROR) -> None:
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code


@dataclass(frozen=True)
class ServerConfig:
    name: str
    uri: str
    bearer_token_env: str | None = None
    resources: tuple[str, ...] = ()
    command: tuple[str, ...] = ()


@dataclass(frozen=True)
class GroupConfig:
    name: str
    description: str
    trust: str
    timeout: float
    servers: dict[str, ServerConfig]


@dataclass(frozen=True)
class MountsConfig:
    groups: dict[str, GroupConfig]
    path: Path


@dataclass(frozen=True)
class RuntimePaths:
    config: Path
    mount_root: Path
    state_dir: Path


def resolve_paths(env: dict[str, str] | None = None) -> RuntimePaths:
    source = os.environ if env is None else env
    home = Path(source.get("HOME") or str(Path.home()))
    config_raw = source.get("MCP_MOUNTS_CONFIG")
    if config_raw:
        config_path = Path(config_raw).expanduser()
    else:
        xdg_config = source.get("XDG_CONFIG_HOME")
        base_config = Path(xdg_config).expanduser() if xdg_config else home / ".config"
        config_path = base_config / "mcpfs" / "mounts.toml"

    root_raw = source.get("MCP_MOUNTS_ROOT")
    if root_raw:
        mount_root = Path(root_raw).expanduser()
    else:
        xdg_runtime = source.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        mount_root = Path(xdg_runtime).expanduser() / "mcp"

    state_raw = source.get("MCP_MOUNTS_STATE")
    if state_raw:
        state_dir = Path(state_raw).expanduser()
    else:
        xdg_state = source.get("XDG_STATE_HOME")
        base_state = Path(xdg_state).expanduser() if xdg_state else home / ".local" / "state"
        state_dir = base_state / "mcpfs"

    return RuntimePaths(
        config=Path(os.path.abspath(str(config_path))),
        mount_root=Path(os.path.abspath(str(mount_root))),
        state_dir=Path(os.path.abspath(str(state_dir))),
    )


def validate_name(value: str, label: str = "name") -> str:
    if not isinstance(value, str) or ".." in value or not NAME_RE.match(value):
        raise MountsError(
            f"invalid {label} {value!r}: must match {NAME_RE.pattern} without '..'",
            EXIT_USAGE,
        )
    return value


def validate_tool_name(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value in {".", ".."}
        or "/" in value
        or "\\" in value
        or "\0" in value
        or ".." in value
    ):
        raise MountsError(f"invalid tool name {value!r}", EXIT_USAGE)
    return value


def find_git_repo(path: Path) -> Path | None:
    candidates: list[Path] = []
    raw = Path(os.path.abspath(str(path)))
    candidates.append(raw)
    try:
        resolved = raw.resolve(strict=False)
        if resolved != raw:
            candidates.append(resolved)
    except OSError:
        pass
    for candidate in candidates:
        for current in (candidate, *candidate.parents):
            if (current / ".git").exists():
                return current
    return None


def assert_not_in_git_repo(path: Path) -> None:
    repo = find_git_repo(path)
    if repo is not None:
        raise MountsError(
            f"refusing to mount inside git repository {repo}: {path}",
            EXIT_USAGE,
        )


def locate_mcpfs_bin(
    explicit: str | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    source = os.environ if env is None else env
    override = explicit if explicit is not None else source.get("MCPFS_BIN")
    if override is not None:
        if not override.strip():
            raise MountsError("MCPFS_BIN/--mcpfs-bin is empty", EXIT_MISSING)
        candidate = Path(override).expanduser()
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return Path(os.path.abspath(str(candidate)))
        which_hit = shutil.which(override)
        if which_hit:
            return Path(which_hit)
        raise MountsError(f"mcpfs-fusefs binary not executable or not found: {override}", EXIT_MISSING)

    which_hit = shutil.which("mcpfs-fusefs")
    if which_hit:
        return Path(which_hit)

    home = Path(source.get("HOME") or str(Path.home()))
    for candidate in (
        home / "src" / "mcpfs" / "target" / "release" / "mcpfs-fusefs",
        home / ".local" / "bin" / "mcpfs-fusefs",
    ):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return Path(os.path.abspath(str(candidate)))

    raise MountsError(
        "could not locate mcpfs-fusefs (checked --mcpfs-bin/MCPFS_BIN, PATH, "
        "~/src/mcpfs/target/release/mcpfs-fusefs, ~/.local/bin/mcpfs-fusefs)",
        EXIT_MISSING,
    )


def _strip_toml_comment(line: str) -> str:
    in_basic = False
    in_literal = False
    escaped = False
    for idx, ch in enumerate(line):
        if in_basic:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_basic = False
        elif in_literal:
            if ch == "'":
                in_literal = False
        elif ch == '"':
            in_basic = True
        elif ch == "'":
            in_literal = True
        elif ch == "#":
            return line[:idx]
    return line


def _parse_toml_string(raw: str, pos: int) -> tuple[str, int]:
    quote = raw[pos]
    if quote == "'":
        end = raw.find("'", pos + 1)
        if end < 0:
            raise ValueError("unterminated literal string")
        return raw[pos + 1 : end], end + 1
    out: list[str] = []
    idx = pos + 1
    escapes = {
        "b": "\b",
        "t": "\t",
        "n": "\n",
        "f": "\f",
        "r": "\r",
        '"': '"',
        "\\": "\\",
    }
    while idx < len(raw):
        ch = raw[idx]
        if ch == "\\":
            idx += 1
            if idx >= len(raw):
                raise ValueError("unterminated escape sequence")
            esc = raw[idx]
            if esc in escapes:
                out.append(escapes[esc])
                idx += 1
            elif esc == "u" and idx + 4 < len(raw):
                out.append(chr(int(raw[idx + 1 : idx + 5], 16)))
                idx += 5
            elif esc == "U" and idx + 8 < len(raw):
                out.append(chr(int(raw[idx + 1 : idx + 9], 16)))
                idx += 9
            else:
                raise ValueError(f"unsupported escape sequence \\{esc}")
        elif ch == '"':
            return "".join(out), idx + 1
        else:
            out.append(ch)
            idx += 1
    raise ValueError("unterminated basic string")


def _parse_toml_scalar(raw: str) -> Any:
    text = raw.strip()
    if not text:
        raise ValueError("empty value")
    if text[0] in {'"', "'"}:
        val, end = _parse_toml_string(text, 0)
        if text[end:].strip():
            raise ValueError(f"unexpected trailing text after string: {text[end:]!r}")
        return val
    if text == "true":
        return True
    if text == "false":
        return False
    cleaned = text.replace("_", "")
    if re.fullmatch(r"[+-]?\d+", cleaned):
        return int(cleaned)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\d*\.\d+)(?:[eE][+-]?\d+)?|[+-]?\d+[eE][+-]?\d+", cleaned):
        return float(cleaned)
    if cleaned in {"inf", "+inf", "-inf", "nan", "+nan", "-nan"}:
        return float(cleaned)
    raise ValueError(f"unsupported TOML value: {text!r}")


def _parse_toml_array(text: str) -> list[Any]:
    inner = text.strip()
    if not (inner.startswith("[") and inner.endswith("]")):
        raise ValueError("invalid array")
    body = inner[1:-1]
    items: list[Any] = []
    pos = 0
    while pos < len(body):
        while pos < len(body) and body[pos] in " \t\r\n,":
            pos += 1
        if pos >= len(body):
            break
        if body[pos] in {'"', "'"}:
            val, pos = _parse_toml_string(body, pos)
            items.append(val)
        else:
            end = pos
            while end < len(body) and body[end] != ",":
                end += 1
            items.append(_parse_toml_scalar(body[pos:end]))
            pos = end
        while pos < len(body) and body[pos] in " \t\r\n":
            pos += 1
        if pos < len(body):
            if body[pos] != ",":
                raise ValueError(f"expected ',' in array near {body[pos:]!r}")
            pos += 1
    return items


def _parse_table_header(text: str) -> list[str]:
    pos = 0
    parts: list[str] = []
    while pos < len(text):
        while pos < len(text) and text[pos] in " \t":
            pos += 1
        if pos >= len(text):
            break
        if text[pos] in {'"', "'"}:
            key, pos = _parse_toml_string(text, pos)
            parts.append(key)
        else:
            end = pos
            while end < len(text) and (text[end].isalnum() or text[end] in "_-"):
                end += 1
            if end == pos:
                raise ValueError(f"invalid table key near {text[pos:]!r}")
            parts.append(text[pos:end])
            pos = end
        while pos < len(text) and text[pos] in " \t":
            pos += 1
        if pos < len(text):
            if text[pos] != ".":
                raise ValueError(f"expected '.' in table header near {text[pos:]!r}")
            pos += 1
    if not parts:
        raise ValueError("empty table header")
    return parts


def _parse_key(text: str) -> str:
    raw = text.strip()
    if not raw:
        raise ValueError("empty key")
    if raw[0] in {'"', "'"}:
        key, end = _parse_toml_string(raw, 0)
        if raw[end:].strip():
            raise ValueError(f"invalid key {raw!r}")
        return key
    if not re.fullmatch(r"[A-Za-z0-9_-]+", raw):
        raise ValueError(f"invalid bare key {raw!r}")
    return raw


def parse_toml_fallback(content: str) -> dict[str, Any]:
    root: dict[str, Any] = {}
    current: dict[str, Any] = root
    declared_tables: set[tuple[str, ...]] = set()
    lines = content.splitlines()
    idx = 0
    while idx < len(lines):
        raw_line = _strip_toml_comment(lines[idx]).strip()
        idx += 1
        if not raw_line:
            continue
        if raw_line.startswith("[") and raw_line.endswith("]") and not raw_line.startswith("[["):
            parts = _parse_table_header(raw_line[1:-1])
            path = tuple(parts)
            if path in declared_tables:
                raise ValueError(f"duplicate table [{'.'.join(parts)}]")
            declared_tables.add(path)
            target = root
            for part in parts:
                existing = target.get(part)
                if existing is None:
                    existing = {}
                    target[part] = existing
                elif not isinstance(existing, dict):
                    raise ValueError(f"table {part!r} conflicts with non-table value")
                target = existing
            current = target
            continue
        eq = raw_line.find("=")
        if eq < 0:
            raise ValueError(f"expected key = value at line {idx}: {raw_line!r}")
        key = _parse_key(raw_line[:eq])
        val_raw = raw_line[eq + 1 :].strip()
        if not val_raw:
            raise ValueError(f"missing value for {key!r} at line {idx}")
        if key in current:
            raise ValueError(f"duplicate key {key!r}")
        if val_raw.startswith("["):
            acc = val_raw
            while not acc.rstrip().endswith("]"):
                if idx >= len(lines):
                    raise ValueError(f"unterminated array for {key!r}")
                nxt = _strip_toml_comment(lines[idx]).strip()
                idx += 1
                if nxt:
                    acc = f"{acc} {nxt}"
            current[key] = _parse_toml_array(acc)
        else:
            current[key] = _parse_toml_scalar(val_raw)
    return root


def parse_toml(content: str) -> dict[str, Any]:
    if _tomllib is not None:
        return _tomllib.loads(content)
    return parse_toml_fallback(content)


def _validate_timeout(value: Any, group_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MountsError(
            f"group {group_name!r}: timeout must be a positive number",
            EXIT_USAGE,
        )
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise MountsError(
            f"group {group_name!r}: timeout must be a finite positive number",
            EXIT_USAGE,
        )
    return result


def _validate_string_list(value: Any, field: str, context: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item and "\0" not in item for item in value
    ):
        raise MountsError(
            f"{context}: {field} must be a list of non-empty strings",
            EXIT_USAGE,
        )
    return tuple(value)


def _validate_server(group_name: str, server_name: str, raw: Any) -> ServerConfig:
    validate_name(server_name, "server name")
    context = f"group {group_name!r} server {server_name!r}"
    if not isinstance(raw, dict):
        raise MountsError(f"{context}: must be a TOML table", EXIT_USAGE)
    unknown = set(raw) - ALLOWED_SERVER_KEYS
    if unknown:
        raise MountsError(
            f"{context}: unknown keys: {', '.join(sorted(unknown))}",
            EXIT_USAGE,
        )

    uri = raw.get("uri")
    if not isinstance(uri, str) or not uri or any(ch.isspace() for ch in uri) or "\0" in uri:
        raise MountsError(f"{context}: uri must be a non-empty URI string", EXIT_USAGE)

    is_stdio = uri == "stdio://"
    if not is_stdio:
        parsed = urlparse(uri)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise MountsError(
                f"{context}: uri must be 'stdio://' or an http(s):// URL with host (got {uri!r})",
                EXIT_USAGE,
            )

    bearer_token_env = raw.get("bearer_token_env")
    if bearer_token_env is not None:
        if not isinstance(bearer_token_env, str) or not ENV_VAR_RE.match(bearer_token_env):
            raise MountsError(
                f"{context}: bearer_token_env must be a valid environment variable name",
                EXIT_USAGE,
            )
        if not uri.startswith("https://"):
            raise MountsError(
                f"{context}: bearer_token_env requires an https:// uri (got {uri!r})",
                EXIT_USAGE,
            )

    resources: tuple[str, ...] = ()
    if "resources" in raw:
        resources = _validate_string_list(raw["resources"], "resources", context)
        if any(not item.strip() for item in resources):
            raise MountsError(f"{context}: resources entries must not be blank", EXIT_USAGE)

    command: tuple[str, ...] = ()
    if "command" in raw:
        command = _validate_string_list(raw["command"], "command", context)

    if is_stdio and not command:
        raise MountsError(f"{context}: command is required when uri == 'stdio://'", EXIT_USAGE)
    if not is_stdio and command:
        raise MountsError(f"{context}: command is only valid when uri == 'stdio://'", EXIT_USAGE)

    return ServerConfig(
        name=server_name,
        uri=uri,
        bearer_token_env=bearer_token_env,
        resources=resources,
        command=command,
    )


def validate_config_data(data: dict[str, Any], path: Path) -> MountsConfig:
    if not isinstance(data, dict):
        raise MountsError(f"{path}: config root must be a table", EXIT_USAGE)
    unknown_top = set(data) - ALLOWED_TOP_KEYS
    if unknown_top:
        raise MountsError(
            f"{path}: unknown top-level keys: {', '.join(sorted(unknown_top))}",
            EXIT_USAGE,
        )
    raw_groups = data.get("groups", {})
    if not isinstance(raw_groups, dict):
        raise MountsError(f"{path}: [groups] must be a table", EXIT_USAGE)

    groups: dict[str, GroupConfig] = {}
    for group_name, raw_group in raw_groups.items():
        validate_name(group_name, "group name")
        if not isinstance(raw_group, dict):
            raise MountsError(f"group {group_name!r}: must be a TOML table", EXIT_USAGE)
        unknown_group = set(raw_group) - ALLOWED_GROUP_KEYS
        if unknown_group:
            raise MountsError(
                f"group {group_name!r}: unknown keys: {', '.join(sorted(unknown_group))}",
                EXIT_USAGE,
            )
        description = raw_group.get("description", "")
        if not isinstance(description, str) or "\n" in description or "\r" in description:
            raise MountsError(
                f"group {group_name!r}: description must be a single-line string",
                EXIT_USAGE,
            )
        trust = raw_group.get("trust", "ro")
        if not isinstance(trust, str) or trust not in ALLOWED_TRUST:
            raise MountsError(
                f"group {group_name!r}: trust must be 'ro' or 'rw' (got {trust!r})",
                EXIT_USAGE,
            )
        timeout = _validate_timeout(raw_group.get("timeout", 5), group_name)
        raw_servers = raw_group.get("servers")
        if not isinstance(raw_servers, dict) or not raw_servers:
            raise MountsError(
                f"group {group_name!r}: must define at least one [groups.{group_name}.servers.<name>] table",
                EXIT_USAGE,
            )
        servers = {
            srv_name: _validate_server(group_name, srv_name, raw_srv)
            for srv_name, raw_srv in raw_servers.items()
        }
        groups[group_name] = GroupConfig(
            name=group_name,
            description=description,
            trust=trust,
            timeout=timeout,
            servers=servers,
        )
    return MountsConfig(groups=groups, path=path)


def load_config(path: Path, *, allow_missing: bool = False) -> MountsConfig:
    if not path.exists():
        if allow_missing:
            return MountsConfig(groups={}, path=path)
        raise MountsError(f"config file not found: {path}", EXIT_MISSING)
    if not path.is_file():
        raise MountsError(f"config path is not a regular file: {path}", EXIT_USAGE)
    try:
        content = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MountsError(f"cannot read config {path}: {exc}", EXIT_ERROR) from exc
    try:
        raw = parse_toml(content)
    except Exception as exc:
        raise MountsError(f"invalid TOML in {path}: {exc}", EXIT_USAGE) from exc
    return validate_config_data(raw, path)


def config_mode_info(path: Path) -> tuple[str | None, bool]:
    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        return None, False
    return f"{mode:04o}", (mode & 0o077) != 0


def build_mount_argv(mcpfs_bin: Path, mountpoint: Path, group: GroupConfig) -> list[str]:
    argv = [str(mcpfs_bin), "mount", str(mountpoint)]
    for server in group.servers.values():
        argv.extend(["--server", server.name, server.uri])
        for resource in server.resources:
            argv.extend(["--resource", resource])
        if server.bearer_token_env is not None:
            argv.extend(["--bearer-token-env", server.bearer_token_env])
        if server.command:
            argv.append("--command")
            argv.extend(server.command)
    return argv
