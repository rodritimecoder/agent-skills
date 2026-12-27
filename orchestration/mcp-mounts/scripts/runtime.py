from __future__ import annotations

import errno
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import (
    EXIT_ERROR,
    EXIT_MISSING,
    EXIT_OK,
    EXIT_TIMEOUT,
    EXIT_USAGE,
    NAME_RE,
    UPSTREAM_RPC_CEILING_SECS,
    GroupConfig,
    MountsConfig,
    MountsError,
    RuntimePaths,
    assert_not_in_git_repo,
    build_mount_argv,
    config_mode_info,
    find_git_repo,
    load_config,
    locate_mcpfs_bin,
    validate_name,
    validate_tool_name,
)

UNKNOWN_OUTCOME_MSG = (
    "unknown outcome: remote state may have changed; verify with a read before retrying"
)
TIMEOUT_DIAG_RE = re.compile(r"\b(?:timed\s*out|timeout|cancell?ed)\b", re.IGNORECASE)
SCOPES = ("tools", "resources", "skills")
DEFAULT_SEARCH_LIMIT = 20
DEFAULT_HELP_MAX_CHARS = 4000
FULL_HELP_MAX_CHARS = 65536
SUMMARY_MAX_CHARS = 160
LOG_TAIL_LINES = 40
EXECUTABLE_MARKER = "# --- Executable logic ---"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_norm(path: Path) -> str:
    parent = os.path.realpath(str(path.parent))
    return os.path.normpath(os.path.join(parent, path.name))


def _unescape_mountinfo(raw: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), raw)


def _mount_entries() -> set[str]:
    entries: set[str] = set()
    mountinfo = Path("/proc/self/mountinfo")
    if mountinfo.is_file():
        try:
            for line in mountinfo.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split()
                if len(parts) >= 5:
                    entries.add(os.path.normpath(_unescape_mountinfo(parts[4])))
            return entries
        except OSError:
            pass
    proc_mounts = Path("/proc/mounts")
    if proc_mounts.is_file():
        try:
            for line in proc_mounts.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split()
                if len(parts) >= 2:
                    entries.add(os.path.normpath(_unescape_mountinfo(parts[1])))
        except OSError:
            pass
    return entries


def _is_mounted(mountpoint: Path, entries: set[str] | None = None) -> bool:
    mount_set = _mount_entries() if entries is None else entries
    raw = os.path.normpath(os.path.abspath(str(mountpoint)))
    safe = _safe_norm(mountpoint)
    return raw in mount_set or safe in mount_set


def _probe_mount(mountpoint: Path) -> tuple[bool, str | None]:
    try:
        os.stat(mountpoint)
        return True, None
    except OSError as exc:
        if exc.errno == errno.ENOENT:
            return True, None
        if exc.errno in {errno.ENOTCONN, errno.EIO, errno.ESTALE}:
            return False, f"stale mount ({os.strerror(exc.errno)})"
        return False, str(exc)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    stat_file = Path(f"/proc/{pid}/stat")
    if stat_file.is_file():
        try:
            text = stat_file.read_text(encoding="utf-8", errors="replace")
            rparen = text.rfind(")")
            if rparen >= 0:
                fields = text[rparen + 2 :].split()
                if fields and fields[0] == "Z":
                    return False
        except OSError:
            pass
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _state_files(paths: RuntimePaths, group: str) -> tuple[Path, Path, Path]:
    return (
        paths.state_dir / f"{group}.pid",
        paths.state_dir / f"{group}.log",
        paths.state_dir / f"{group}.meta.json",
    )


def _read_pid(pid_file: Path) -> int | None:
    try:
        text = pid_file.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not text.isdigit():
        return None
    pid = int(text)
    return pid if pid > 0 else None


def _read_meta(meta_file: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _write_private_atomic(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, target)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _ensure_private_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)


def _read_log_tail(log_file: Path, lines: int = LOG_TAIL_LINES) -> str:
    try:
        content = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    if not content:
        return ""
    return "\n".join(content[-lines:])


def _run_fusermount(mountpoint: Path, *, lazy: bool) -> tuple[int, str]:
    binary = shutil.which("fusermount3")
    if not binary:
        return EXIT_MISSING, "fusermount3 not found on PATH"
    flag = "-uz" if lazy else "-u"
    try:
        result = subprocess.run(
            [binary, flag, "--", str(mountpoint)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
            check=False,
        )
        msg = (result.stderr or result.stdout).strip()
        return result.returncode, msg
    except subprocess.TimeoutExpired:
        return EXIT_TIMEOUT, f"fusermount3 {flag} timed out"
    except OSError as exc:
        return EXIT_ERROR, str(exc)


def _stop_pid(pid: int, wait_secs: float = 2.0) -> None:
    if not _pid_alive(pid):
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except PermissionError:
        return
    deadline = time.monotonic() + wait_secs
    while time.monotonic() < deadline:
        try:
            os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            pass
        if not _pid_alive(pid):
            return
        time.sleep(0.05)
    try:
        os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        return
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline:
        try:
            os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            pass
        if not _pid_alive(pid):
            return
        time.sleep(0.05)


def _escape_md_cell(text: str) -> str:
    return " ".join(text.replace("|", "\\|").split())


def _known_state_groups(paths: RuntimePaths) -> list[str]:
    names: set[str] = set()
    if not paths.state_dir.is_dir():
        return []
    try:
        for entry in paths.state_dir.iterdir():
            name = entry.name
            for suffix in (".pid", ".meta.json"):
                if name.endswith(suffix):
                    candidate = name[: -len(suffix)]
                    if ".." not in candidate and NAME_RE.match(candidate):
                        names.add(candidate)
    except OSError:
        return []
    return sorted(names)


def _group_status(
    paths: RuntimePaths,
    group_name: str,
    cfg: GroupConfig | None,
    mount_entries: set[str] | None = None,
) -> dict[str, Any]:
    mountpoint = paths.mount_root / group_name
    pid_file, log_file, meta_file = _state_files(paths, group_name)
    meta = _read_meta(meta_file)
    pid = _read_pid(pid_file)
    if pid is None and meta is not None and type(meta.get("pid")) is int:
        pid = meta["pid"]
    pid_alive = _pid_alive(pid) if pid is not None else False
    mounted = _is_mounted(mountpoint, mount_entries)
    healthy = True
    reason: str | None = None

    if mounted:
        try:
            os.stat(mountpoint)
        except OSError as exc:
            healthy = False
            reason = f"stale mount ({os.strerror(exc.errno)})" if exc.errno in {errno.ENOTCONN, errno.EIO, errno.ESTALE} else str(exc)
        if not healthy:
            status = "stale"
        elif pid is not None and not pid_alive:
            status = "stale"
            reason = f"daemon pid {pid} is not running"
        else:
            status = "up"
    else:
        probe_ok, probe_reason = _probe_mount(mountpoint)
        if not probe_ok and probe_reason and "stale mount" in probe_reason:
            status = "stale"
            reason = probe_reason
        elif pid_file.exists() or meta_file.exists():
            status = "stale"
            reason = "stale pid/meta state without active mount"
        else:
            status = "down"

    trust = cfg.trust if cfg is not None else (meta.get("trust") if meta else None)
    timeout = cfg.timeout if cfg is not None else (meta.get("timeout") if meta else None)
    description = cfg.description if cfg is not None else ""
    servers = (
        sorted(cfg.servers)
        if cfg is not None
        else (meta.get("servers", []) if isinstance(meta, dict) and isinstance(meta.get("servers"), list) else [])
    )

    return {
        "group": group_name,
        "status": status,
        "trust": trust,
        "timeout": timeout,
        "description": description,
        "mountpoint": str(mountpoint),
        "pid": pid,
        "pidAlive": pid_alive,
        "mountedAt": meta.get("mountedAt") if meta else None,
        "serverCount": len(servers),
        "servers": servers,
        "logFile": str(log_file),
        "configured": cfg is not None,
        "reason": reason,
    }


def render_index(statuses: list[dict[str, Any]]) -> str:
    lines = [
        "# MCP Mounts",
        "",
        "| group | status | trust | timeout | description | mountpoint |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in statuses:
        timeout_val = item["timeout"]
        if isinstance(timeout_val, float) and timeout_val.is_integer():
            timeout_str = f"{int(timeout_val)}s"
        elif timeout_val is not None:
            timeout_str = f"{timeout_val:g}s"
        else:
            timeout_str = "-"
        lines.append(
            f"| {_escape_md_cell(str(item['group']))} "
            f"| {_escape_md_cell(str(item['status']))} "
            f"| {_escape_md_cell(str(item['trust'] or '-'))} "
            f"| {_escape_md_cell(timeout_str)} "
            f"| {_escape_md_cell(str(item['description'] or '-'))} "
            f"| {_escape_md_cell(str(item['mountpoint']))} |"
        )
    lines.append("")
    return "\n".join(lines)


def write_index(paths: RuntimePaths, cfg: MountsConfig) -> Path:
    assert_not_in_git_repo(paths.mount_root)
    _ensure_private_dir(paths.mount_root)
    entries = _mount_entries()
    names = sorted(set(cfg.groups) | set(_known_state_groups(paths)))
    statuses = [_group_status(paths, name, cfg.groups.get(name), entries) for name in names]
    index_path = paths.mount_root / "INDEX.md"
    _write_private_atomic(index_path, render_index(statuses))
    return index_path


def _teardown_group(paths: RuntimePaths, group_name: str) -> dict[str, Any]:
    mountpoint = paths.mount_root / group_name
    pid_file, _, meta_file = _state_files(paths, group_name)
    meta = _read_meta(meta_file)
    pid = _read_pid(pid_file)
    if pid is None and meta is not None and type(meta.get("pid")) is int:
        pid = meta["pid"]

    unmounted = False
    lazy_fallback = False
    errors: list[str] = []

    mounted = _is_mounted(mountpoint)
    needs_unmount = mounted
    if not needs_unmount:
        ok, reason = _probe_mount(mountpoint)
        if not ok and reason and "stale mount" in reason:
            needs_unmount = True

    if needs_unmount:
        rc, msg = _run_fusermount(mountpoint, lazy=False)
        if rc == 0:
            unmounted = True
        else:
            lazy_rc, lazy_msg = _run_fusermount(mountpoint, lazy=True)
            if lazy_rc == 0:
                unmounted = True
                lazy_fallback = True
            else:
                errors.append(f"fusermount3 -u: {msg}; -uz: {lazy_msg}")

    if pid is not None and _pid_alive(pid):
        _stop_pid(pid)

    for state_path in (pid_file, meta_file):
        try:
            state_path.unlink(missing_ok=True)
        except OSError as exc:
            errors.append(f"removing {state_path}: {exc}")

    return {
        "group": group_name,
        "mountpoint": str(mountpoint),
        "unmounted": unmounted,
        "lazyFallback": lazy_fallback,
        "pid": pid,
        "errors": errors,
    }


def cmd_list(paths: RuntimePaths, *, write_index_flag: bool = False) -> tuple[int, dict[str, Any]]:
    cfg = load_config(paths.config)
    entries = _mount_entries()
    groups = [_group_status(paths, name, cfg.groups[name], entries) for name in sorted(cfg.groups)]
    payload: dict[str, Any] = {"config": str(paths.config), "mountRoot": str(paths.mount_root), "groups": groups}
    if write_index_flag:
        index_path = write_index(paths, cfg)
        payload["indexPath"] = str(index_path)
    return EXIT_OK, payload


def cmd_status(
    paths: RuntimePaths,
    group_name: str | None = None,
    *,
    reap: bool = False,
) -> tuple[int, dict[str, Any]]:
    cfg = load_config(paths.config, allow_missing=True)
    if group_name is not None:
        validate_name(group_name, "group name")
        known = set(cfg.groups) | set(_known_state_groups(paths))
        if group_name not in known:
            raise MountsError(f"unknown group {group_name!r}", EXIT_MISSING)
        names = [group_name]
    else:
        names = sorted(set(cfg.groups) | set(_known_state_groups(paths)))

    entries = _mount_entries()
    results: list[dict[str, Any]] = []
    reaped_any = False
    for name in names:
        info = _group_status(paths, name, cfg.groups.get(name), entries)
        if reap and info["status"] == "stale":
            teardown = _teardown_group(paths, name)
            entries = _mount_entries()
            info = _group_status(paths, name, cfg.groups.get(name), entries)
            info["reaped"] = True
            info["reapErrors"] = teardown["errors"]
            reaped_any = True
        results.append(info)

    if reaped_any and find_git_repo(paths.mount_root) is None and paths.mount_root.exists():
        write_index(paths, cfg)

    return EXIT_OK, {"mountRoot": str(paths.mount_root), "groups": results}


def _format_fail_with_log(prefix: str, log_file: Path) -> str:
    tail = _read_log_tail(log_file)
    if tail:
        return f"{prefix}\n--- log tail ({log_file}) ---\n{tail}"
    return prefix


def _spawn_daemon(argv: list[str], log_file: Path) -> int:
    log_fd = os.open(str(log_file), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.fchmod(log_fd, 0o600)
        if log_fd <= 2:
            moved_fd = fcntl.fcntl(log_fd, fcntl.F_DUPFD_CLOEXEC, 3)
            os.close(log_fd)
            log_fd = moved_fd
        file_actions: list[tuple[Any, ...]] = [
            (os.POSIX_SPAWN_OPEN, 0, os.devnull, os.O_RDONLY, 0),
            (os.POSIX_SPAWN_DUP2, log_fd, 1),
            (os.POSIX_SPAWN_DUP2, log_fd, 2),
        ]
        if hasattr(os, "POSIX_SPAWN_CLOSEFROM"):
            file_actions.append((os.POSIX_SPAWN_CLOSEFROM, 3))
        else:
            file_actions.append((os.POSIX_SPAWN_CLOSE, log_fd))
        return os.posix_spawnp(
            argv[0],
            argv,
            os.environ,
            file_actions=file_actions,
            setsid=True,
        )
    finally:
        os.close(log_fd)


def _poll_child(pid: int) -> int | None:
    try:
        wpid, status = os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        return None
    if wpid == 0:
        return None
    return os.waitstatus_to_exitcode(status)


def cmd_up(
    paths: RuntimePaths,
    group_name: str,
    *,
    mcpfs_bin_override: str | None = None,
    ready_timeout: float | None = None,
) -> tuple[int, dict[str, Any]]:
    validate_name(group_name, "group name")
    cfg = load_config(paths.config)
    group = cfg.groups.get(group_name)
    if group is None:
        raise MountsError(f"unknown group {group_name!r}", EXIT_MISSING)

    assert_not_in_git_repo(paths.mount_root)
    mountpoint = paths.mount_root / group_name
    assert_not_in_git_repo(mountpoint)
    mcpfs_bin = locate_mcpfs_bin(mcpfs_bin_override)

    current = _group_status(paths, group_name, group)
    if current["status"] == "up":
        index_path = write_index(paths, cfg)
        return EXIT_OK, {
            **current,
            "alreadyMounted": True,
            "indexPath": str(index_path),
        }
    if current["status"] == "stale":
        reap_res = _teardown_group(paths, group_name)
        if reap_res["errors"]:
            raise MountsError(
                f"failed to reap stale mount for {group_name!r}: {'; '.join(reap_res['errors'])}",
                EXIT_ERROR,
            )

    _ensure_private_dir(paths.mount_root)
    _ensure_private_dir(mountpoint)
    _ensure_private_dir(paths.state_dir)
    pid_file, log_file, meta_file = _state_files(paths, group_name)

    argv = build_mount_argv(mcpfs_bin, mountpoint, group)
    try:
        pid = _spawn_daemon(argv, log_file)
    except OSError as exc:
        raise MountsError(f"failed to launch mcpfs-fusefs for {group_name!r}: {exc}", EXIT_ERROR) from exc

    deadline = time.monotonic() + (
        ready_timeout if ready_timeout is not None else min(30.0, max(10.0, group.timeout * 2.0))
    )
    ready = False
    while time.monotonic() < deadline:
        rc = _poll_child(pid)
        if rc is not None:
            _teardown_group(paths, group_name)
            raise MountsError(
                _format_fail_with_log(
                    f"mcpfs-fusefs exited with code {rc} before mount became ready for {group_name!r}",
                    log_file,
                ),
                EXIT_ERROR,
            )
        if _is_mounted(mountpoint):
            try:
                os.stat(mountpoint)
                ready = True
                break
            except OSError:
                pass
        time.sleep(0.05)

    if not ready:
        _stop_pid(pid)
        _teardown_group(paths, group_name)
        raise MountsError(
            _format_fail_with_log(
                f"timed out waiting for FUSE mount {mountpoint} to become ready",
                log_file,
            ),
            EXIT_ERROR,
        )

    mounted_at = _now_iso()
    meta = {
        "schema": 1,
        "group": group_name,
        "trust": group.trust,
        "timeout": group.timeout,
        "mountpoint": str(mountpoint),
        "pid": pid,
        "mountedAt": mounted_at,
        "servers": sorted(group.servers),
    }
    _write_private_atomic(pid_file, f"{pid}\n")
    _write_private_atomic(meta_file, json.dumps(meta, indent=2) + "\n")
    index_path = write_index(paths, cfg)
    return EXIT_OK, {
        **_group_status(paths, group_name, group),
        "alreadyMounted": False,
        "indexPath": str(index_path),
    }


def cmd_down(
    paths: RuntimePaths,
    group_name: str | None = None,
    *,
    all_groups: bool = False,
) -> tuple[int, dict[str, Any]]:
    cfg = load_config(paths.config, allow_missing=True)
    if all_groups:
        targets = sorted(set(cfg.groups) | set(_known_state_groups(paths)))
    else:
        if group_name is None:
            raise MountsError("down requires <group> or --all", EXIT_USAGE)
        validate_name(group_name, "group name")
        known = set(cfg.groups) | set(_known_state_groups(paths))
        if group_name not in known:
            raise MountsError(f"unknown group {group_name!r}", EXIT_MISSING)
        targets = [group_name]

    results = [_teardown_group(paths, target) for target in targets]
    has_errors = any(item["errors"] for item in results)
    index_path: str | None = None
    if find_git_repo(paths.mount_root) is None and (paths.mount_root.exists() or cfg.groups):
        index_path = str(write_index(paths, cfg))

    payload: dict[str, Any] = {"results": results}
    if index_path is not None:
        payload["indexPath"] = index_path
    return (EXIT_ERROR if has_errors else EXIT_OK), payload


def cmd_refresh(
    paths: RuntimePaths,
    group_name: str,
    *,
    mcpfs_bin_override: str | None = None,
) -> tuple[int, dict[str, Any]]:
    validate_name(group_name, "group name")
    cfg = load_config(paths.config)
    if group_name not in cfg.groups:
        raise MountsError(f"unknown group {group_name!r}", EXIT_MISSING)
    down_rc, down_res = cmd_down(paths, group_name)
    if down_rc != EXIT_OK:
        raise MountsError(
            f"refresh failed during down for {group_name!r}: {down_res}",
            down_rc,
        )
    up_rc, up_res = cmd_up(paths, group_name, mcpfs_bin_override=mcpfs_bin_override)
    return up_rc, {"down": down_res, "up": up_res}


def _require_mounted_group(paths: RuntimePaths, group_name: str) -> tuple[GroupConfig | None, Path, dict[str, Any]]:
    validate_name(group_name, "group name")
    cfg = load_config(paths.config, allow_missing=True)
    group = cfg.groups.get(group_name)
    known = set(cfg.groups) | set(_known_state_groups(paths))
    info = _group_status(paths, group_name, group)
    if group_name not in known and info["status"] == "down":
        raise MountsError(f"unknown group {group_name!r}", EXIT_MISSING)
    if info["status"] != "up":
        detail = f" ({info['reason']})" if info.get("reason") else ""
        raise MountsError(
            f"group {group_name!r} is not mounted (status: {info['status']}{detail})",
            EXIT_MISSING,
        )
    return group, paths.mount_root / group_name, info


def _extract_summary(searchable: str) -> str:
    parts = searchable.split("\0")
    if len(parts) >= 3:
        raw = " ".join(part.strip() for part in parts[2:] if part.strip())
    elif len(parts) == 2:
        raw = parts[1].strip()
    else:
        raw = ""
    collapsed = " ".join(raw.split())
    if len(collapsed) > SUMMARY_MAX_CHARS:
        return collapsed[: SUMMARY_MAX_CHARS - 3].rstrip() + "..."
    return collapsed


def cmd_search(
    paths: RuntimePaths,
    group_name: str,
    query: str,
    *,
    tools: bool = False,
    resources: bool = False,
    skills: bool = False,
    limit: int = DEFAULT_SEARCH_LIMIT,
) -> tuple[int, dict[str, Any]]:
    if limit <= 0:
        raise MountsError("--limit must be a positive integer", EXIT_USAGE)
    tokens = [tok for tok in query.lower().split() if tok]
    if not tokens:
        raise MountsError("search query must not be empty", EXIT_USAGE)
    _, mountpoint, _ = _require_mounted_group(paths, group_name)
    search_file = mountpoint / "search"
    if not search_file.is_file():
        raise MountsError(f"search index not found: {search_file}", EXIT_MISSING)

    enabled = {
        scope
        for scope, flag in (("tools", tools), ("resources", resources), ("skills", skills))
        if flag
    }
    if not enabled:
        enabled = set(SCOPES)

    matches: list[dict[str, str]] = []
    try:
        with search_file.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.startswith("#["):
                    continue
                try:
                    row = json.loads(line[1:])
                except json.JSONDecodeError:
                    continue
                if not (
                    isinstance(row, list)
                    and len(row) == 2
                    and isinstance(row[0], str)
                    and isinstance(row[1], str)
                ):
                    continue
                rel_path, searchable = row
                namespace = rel_path.split("/", 1)[0]
                if namespace not in enabled:
                    continue
                haystack = f"{rel_path}\0{searchable}".lower()
                if all(tok in haystack for tok in tokens):
                    matches.append(
                        {
                            "path": rel_path,
                            "namespace": namespace,
                            "summary": _extract_summary(searchable),
                        }
                    )
                    if len(matches) >= limit:
                        break
    except OSError as exc:
        raise MountsError(f"failed reading search index {search_file}: {exc}", EXIT_ERROR) from exc

    return EXIT_OK, {
        "group": group_name,
        "query": query,
        "scopes": sorted(enabled),
        "limit": limit,
        "count": len(matches),
        "results": matches,
    }


def _read_tool_header(tool_path: Path) -> str:
    lines: list[str] = []
    try:
        with tool_path.open("r", encoding="utf-8", errors="replace") as handle:
            for idx, raw_line in enumerate(handle):
                stripped = raw_line.rstrip("\r\n")
                if idx == 0 and stripped.startswith("#!"):
                    continue
                if stripped.startswith(EXECUTABLE_MARKER):
                    break
                if stripped.startswith("#"):
                    if stripped.startswith("# "):
                        lines.append(stripped[2:])
                    elif stripped == "#":
                        lines.append("")
                    else:
                        lines.append(stripped[1:])
                elif not stripped.strip() and not lines:
                    continue
                else:
                    break
    except OSError as exc:
        raise MountsError(f"failed reading tool header {tool_path}: {exc}", EXIT_ERROR) from exc
    return "\n".join(lines).strip()


def _summarize_header(header: str, *, full: bool, max_chars: int) -> tuple[str, bool]:
    if not header:
        return "(no help header found)", False
    if full:
        if len(header) <= max_chars:
            return header, False
        suffix = "\n...[truncated]"
        cut = max(0, max_chars - len(suffix))
        return header[:cut].rstrip() + suffix, True

    sections: list[tuple[str, list[str]]] = []
    current_name = ""
    current_lines: list[str] = []
    for line in header.splitlines():
        if line and line == line.upper() and re.fullmatch(r"[A-Z][A-Z0-9 _-]+", line.strip()):
            if current_name or current_lines:
                sections.append((current_name, current_lines))
            current_name = line.strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_name or current_lines:
        sections.append((current_name, current_lines))

    priority = ("NAME", "DESCRIPTION", "SYNOPSIS", "OPTIONS")
    selected: list[str] = []
    if any(name in priority for name, _ in sections):
        by_name: dict[str, list[str]] = {}
        for name, body in sections:
            if name and name not in by_name:
                by_name[name] = body
        for name in priority:
            if name in by_name:
                body = "\n".join(by_name[name]).rstrip()
                selected.append(f"{name}\n{body}" if body else name)
        text = "\n\n".join(selected).strip()
        for name, body in sections:
            if name in priority or not name:
                continue
            block = f"\n\n{name}\n" + "\n".join(body).rstrip()
            if len(text) + len(block) <= max_chars:
                text += block
            else:
                break
    else:
        text = header

    if len(text) <= max_chars:
        return text, False
    suffix = "\n...[truncated; use --full]"
    cut = max(0, max_chars - len(suffix))
    return text[:cut].rstrip() + suffix, True


def cmd_help(
    paths: RuntimePaths,
    group_name: str,
    tool_name: str,
    *,
    full: bool = False,
    max_chars: int | None = None,
) -> tuple[int, dict[str, Any]]:
    validate_tool_name(tool_name)
    effective_max = (
        max_chars
        if max_chars is not None
        else (FULL_HELP_MAX_CHARS if full else DEFAULT_HELP_MAX_CHARS)
    )
    if effective_max <= 0:
        raise MountsError("--max-chars must be a positive integer", EXIT_USAGE)

    _, mountpoint, _ = _require_mounted_group(paths, group_name)
    tool_path = mountpoint / "tools" / tool_name
    if not tool_path.is_file():
        raise MountsError(f"tool not found: {group_name}/{tool_name}", EXIT_MISSING)
    header = _read_tool_header(tool_path)
    text, truncated = _summarize_header(header, full=full, max_chars=effective_max)
    return EXIT_OK, {
        "group": group_name,
        "tool": tool_name,
        "full": full,
        "maxChars": effective_max,
        "truncated": truncated,
        "help": text,
    }


def _kill_process_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    time.sleep(0.1)
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        return


def cmd_call(
    paths: RuntimePaths,
    group_name: str,
    tool_name: str,
    tool_args: list[str],
    *,
    timeout: float | None = None,
    json_mode: bool = False,
) -> tuple[int, dict[str, Any]]:
    validate_tool_name(tool_name)
    group, mountpoint, info = _require_mounted_group(paths, group_name)
    tool_path = mountpoint / "tools" / tool_name
    if not tool_path.is_file():
        raise MountsError(f"tool not found: {group_name}/{tool_name}", EXIT_MISSING)
    if not os.access(tool_path, os.X_OK):
        raise MountsError(f"tool is not executable: {tool_path}", EXIT_ERROR)

    configured_timeout = group.timeout if group is not None else info.get("timeout")
    effective_timeout = timeout if timeout is not None else float(configured_timeout or 5.0)
    if effective_timeout <= 0:
        raise MountsError("--timeout must be a positive number", EXIT_USAGE)

    cmd = [str(tool_path), *tool_args]
    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
    except OSError as exc:
        raise MountsError(f"failed to execute tool {group_name}/{tool_name}: {exc}", EXIT_ERROR) from exc

    timed_out = False
    stdout = ""
    stderr = ""
    returncode = EXIT_ERROR
    try:
        stdout, stderr = proc.communicate(timeout=effective_timeout)
        returncode = proc.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        _kill_process_group(proc.pid)
        try:
            rem_out, rem_err = proc.communicate(timeout=1.0)
        except subprocess.TimeoutExpired:
            rem_out, rem_err = "", ""
        part_out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        part_err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        stdout = part_out + (rem_out or "")
        stderr = part_err + (rem_err or "")
        returncode = EXIT_TIMEOUT

    duration_ms = int((time.monotonic() - started) * 1000)
    if not timed_out and returncode != 0 and TIMEOUT_DIAG_RE.search(stderr):
        timed_out = True
        returncode = EXIT_TIMEOUT

    warning = UNKNOWN_OUTCOME_MSG if timed_out else None
    payload = {
        "ok": returncode == 0 and not timed_out,
        "group": group_name,
        "tool": tool_name,
        "exitCode": returncode,
        "timedOut": timed_out,
        "timeoutSecs": effective_timeout,
        "durationMs": duration_ms,
        "stdout": stdout,
        "stderr": stderr,
        "warning": warning,
    }
    if not json_mode:
        return returncode, payload
    return returncode, payload


def cmd_doctor(
    paths: RuntimePaths,
    *,
    mcpfs_bin_override: str | None = None,
) -> tuple[int, dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    exit_code = EXIT_OK

    try:
        mcpfs_bin = locate_mcpfs_bin(mcpfs_bin_override)
        checks.append({"name": "mcpfs-fusefs", "status": "ok", "detail": str(mcpfs_bin)})
    except MountsError as exc:
        checks.append({"name": "mcpfs-fusefs", "status": "error", "detail": exc.message})
        exit_code = EXIT_MISSING

    dev_fuse = Path("/dev/fuse")
    if dev_fuse.exists() and os.access(dev_fuse, os.R_OK | os.W_OK):
        checks.append({"name": "/dev/fuse", "status": "ok", "detail": "readable and writable"})
    elif dev_fuse.exists():
        checks.append({"name": "/dev/fuse", "status": "error", "detail": "exists but lacks read/write access"})
        if exit_code == EXIT_OK:
            exit_code = EXIT_MISSING
    else:
        checks.append({"name": "/dev/fuse", "status": "error", "detail": "/dev/fuse not found"})
        if exit_code == EXIT_OK:
            exit_code = EXIT_MISSING

    fusermount = shutil.which("fusermount3")
    if fusermount:
        checks.append({"name": "fusermount3", "status": "ok", "detail": fusermount})
    else:
        checks.append({"name": "fusermount3", "status": "error", "detail": "fusermount3 not found on PATH"})
        if exit_code == EXIT_OK:
            exit_code = EXIT_MISSING

    cfg: MountsConfig | None = None
    if paths.config.exists():
        mode_str, loose = config_mode_info(paths.config)
        if loose:
            checks.append(
                {
                    "name": "config-perms",
                    "status": "warn",
                    "detail": f"{paths.config} has loose mode {mode_str} (expected 0600; run chmod 600 {paths.config})",
                }
            )
        else:
            checks.append({"name": "config-perms", "status": "ok", "detail": f"{paths.config} mode {mode_str}"})
        try:
            cfg = load_config(paths.config)
            checks.append({"name": "config", "status": "ok", "detail": f"{len(cfg.groups)} group(s) valid"})
        except MountsError as exc:
            checks.append({"name": "config", "status": "error", "detail": exc.message})
            exit_code = EXIT_USAGE
    else:
        checks.append({"name": "config", "status": "warn", "detail": f"config not found: {paths.config}"})

    repo = find_git_repo(paths.mount_root)
    if repo is not None:
        checks.append(
            {
                "name": "mount-root",
                "status": "error",
                "detail": f"mount root {paths.mount_root} is inside git repo {repo}",
            }
        )
        if exit_code == EXIT_OK:
            exit_code = EXIT_USAGE
    else:
        checks.append({"name": "mount-root", "status": "ok", "detail": str(paths.mount_root)})

    known_groups = sorted(set(cfg.groups if cfg else {}) | set(_known_state_groups(paths)))
    entries = _mount_entries()
    stale_groups: list[str] = []
    for name in known_groups:
        info = _group_status(paths, name, cfg.groups.get(name) if cfg else None, entries)
        if info["status"] == "stale":
            stale_groups.append(name)
    if stale_groups:
        checks.append(
            {
                "name": "stale-mounts",
                "status": "error",
                "detail": f"stale group(s): {', '.join(stale_groups)} (run mcp-mounts status --reap)",
            }
        )
        if exit_code == EXIT_OK:
            exit_code = EXIT_ERROR
    else:
        checks.append({"name": "stale-mounts", "status": "ok", "detail": "none"})

    note = (
        f"upstream mcpfs-fusefs enforces an internal {UPSTREAM_RPC_CEILING_SECS}s RPC request ceiling; "
        "group/call timeouts above 5s cannot extend a single upstream RPC."
    )
    checks.append({"name": "rpc-ceiling", "status": "info", "detail": note})

    return exit_code, {
        "ok": exit_code == EXIT_OK,
        "config": str(paths.config),
        "mountRoot": str(paths.mount_root),
        "stateDir": str(paths.state_dir),
        "upstreamRpcCeilingSecs": UPSTREAM_RPC_CEILING_SECS,
        "staleGroups": stale_groups,
        "checks": checks,
    }
