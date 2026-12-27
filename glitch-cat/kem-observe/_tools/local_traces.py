"""File-first JSONL trace store, privacy kill switch, pruning, and health checks."""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_MISSING = 3

KIND_ORDER: dict[str, int] = {
    "turn": 0,
    "subagent": 1,
    "generation": 2,
    "tool": 3,
    "gate": 4,
    "compaction": 5,
}
ROOT_KINDS = ("turn", "subagent")
USAGE_KEYS = ("input", "output", "cacheRead", "cacheWrite", "reasoning", "total")

_DURATION_RE = re.compile(r"^(\d+)([smhdw])$")
_SPAN_INDEX_RE = re.compile(r"^#?(\d+)$")
_UNIT_SECONDS = {
    "s": 1,
    "m": 60,
    "h": 3600,
    "d": 86400,
    "w": 604800,
}
_EPOCH_UTC = dt.datetime.min.replace(tzinfo=dt.timezone.utc)


class ObserveError(RuntimeError):
    exit_code = EXIT_ERROR


class ObserveUsageError(ValueError):
    exit_code = EXIT_USAGE


class ObserveMissingError(RuntimeError):
    exit_code = EXIT_MISSING


class ObserveCorruptError(ObserveError):
    exit_code = EXIT_ERROR


def observe_home(home: str | Path | None = None) -> Path:
    if home is not None:
        return Path(os.path.expanduser(str(home)))
    configured = os.environ.get("KEM_OBSERVE_HOME", "").strip()
    if configured:
        return Path(os.path.expanduser(configured))
    return Path.home() / ".local" / "share" / "kem-observe"


def traces_dir(home: str | Path | None = None) -> Path:
    return observe_home(home) / "traces"


def artifacts_dir(home: str | Path | None = None) -> Path:
    return observe_home(home) / "artifacts"


def scores_path(home: str | Path | None = None) -> Path:
    return observe_home(home) / "scores.jsonl"


def context_ledger_path(home: str | Path | None = None) -> Path:
    configured = os.environ.get("KEM_OBSERVE_CONTEXT_LEDGER", "").strip()
    if configured:
        return Path(os.path.expanduser(configured))
    return observe_home(home) / "context.jsonl"


def capture_flag_path(home: str | Path | None = None) -> Path:
    return observe_home(home) / "capture-disabled"


def is_capture_enabled(home: str | Path | None = None) -> bool:
    if os.environ.get("KEM_OBSERVE_CAPTURE") == "0":
        return False
    return not os.path.lexists(capture_flag_path(home))


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def format_timestamp(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_iso(value: object) -> dt.datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def parse_since(value: str | dt.datetime | None, *, now: dt.datetime | None = None) -> dt.datetime | None:
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=dt.timezone.utc)
        return value.astimezone(dt.timezone.utc)
    if not isinstance(value, str):
        raise ObserveUsageError("--since must be a duration (e.g. 15m, 24h, 7d) or ISO-8601 timestamp")
    text = value.strip()
    if not text:
        return None
    match = _DURATION_RE.match(text)
    if match:
        amount = int(match.group(1))
        if amount <= 0:
            raise ObserveUsageError("--since duration must be positive")
        seconds = amount * _UNIT_SECONDS[match.group(2)]
        anchor = now if now is not None else utcnow()
        return anchor - dt.timedelta(seconds=seconds)
    parsed = parse_iso(text)
    if parsed is None:
        raise ObserveUsageError(
            f"invalid --since value {value!r}; expected duration (30s, 15m, 24h, 7d) or ISO-8601 timestamp"
        )
    return parsed


def ensure_private_dir(path: Path) -> None:
    if path.is_symlink():
        raise ObserveError(f"refusing symlink directory: {path}")
    if path.exists() and not path.is_dir():
        raise ObserveError(f"expected directory but found non-directory: {path}")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise ObserveError(f"refusing symlink directory: {path}")
    try:
        meta = path.lstat()
        if meta.st_uid == os.getuid() and stat.S_IMODE(meta.st_mode) != 0o700:
            os.chmod(path, 0o700)
    except OSError as exc:
        raise ObserveError(f"cannot secure directory permissions on {path}: {exc}") from exc


def open_private_append(path: Path) -> int:
    ensure_private_dir(path.parent)
    if path.is_symlink():
        raise ObserveError(f"refusing symlink file: {path}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except OSError as exc:
        raise ObserveError(f"cannot open {path}: {exc}") from exc
    try:
        meta = os.fstat(fd)
        if not stat.S_ISREG(meta.st_mode):
            raise ObserveError(f"refusing non-regular file: {path}")
        if meta.st_uid == os.getuid():
            os.fchmod(fd, 0o600)
    except Exception:
        os.close(fd)
        raise
    return fd


def write_private_file(path: Path, content: str) -> None:
    ensure_private_dir(path.parent)
    if path.is_symlink():
        raise ObserveError(f"refusing symlink file: {path}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except OSError as exc:
        raise ObserveError(f"cannot write {path}: {exc}") from exc
    try:
        meta = os.fstat(fd)
        if not stat.S_ISREG(meta.st_mode):
            raise ObserveError(f"refusing non-regular file: {path}")
        if meta.st_uid == os.getuid():
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = -1
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if fd >= 0:
            os.close(fd)


def set_capture(enabled: bool, home: str | Path | None = None) -> dict[str, Any]:
    root = observe_home(home)
    flag = capture_flag_path(root)
    if enabled:
        if os.path.lexists(flag):
            if flag.is_dir() and not flag.is_symlink():
                raise ObserveError(f"capture flag path is a directory: {flag}")
            try:
                flag.unlink()
            except OSError as exc:
                raise ObserveError(f"cannot remove capture flag {flag}: {exc}") from exc
    else:
        ensure_private_dir(root)
        write_private_file(flag, f"disabled at {format_timestamp(utcnow())}\n")
    env_disabled = os.environ.get("KEM_OBSERVE_CAPTURE") == "0"
    flag_exists = os.path.lexists(flag)
    return {
        "ok": True,
        "home": str(root),
        "enabled": (not env_disabled) and (not flag_exists),
        "flagPath": str(flag),
        "flagExists": flag_exists,
        "envDisabled": env_disabled,
    }


def _read_jsonl_rows(path: Path, label: str) -> list[dict[str, Any]]:
    if path.is_symlink():
        raise ObserveError(f"refusing symlink {label} file: {path}")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise ObserveError(f"cannot read {label} file {path}: {exc}") from exc
    try:
        meta = os.fstat(fd)
        if not stat.S_ISREG(meta.st_mode):
            raise ObserveError(f"{label} path is not a regular file: {path}")
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            fd = -1
            text = handle.read()
    except UnicodeDecodeError as exc:
        raise ObserveCorruptError(f"corrupt {label} file {path}: invalid UTF-8") from exc
    finally:
        if fd >= 0:
            os.close(fd)
    rows: list[dict[str, Any]] = []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise ObserveCorruptError(f"corrupt {label} line {path}:{line_no}") from exc
        if not isinstance(row, dict):
            raise ObserveCorruptError(f"corrupt {label} line {path}:{line_no}")
        rows.append(row)
    return rows


def span_sort_key(span: dict[str, Any]) -> tuple[dt.datetime, int, str]:
    started = parse_iso(span.get("startTime")) or _EPOCH_UTC
    kind = str(span.get("kind") or "").lower()
    order = KIND_ORDER.get(kind, 99)
    span_id = str(span.get("spanId") or "")
    return (started, order, span_id)


def find_root(spans: list[dict[str, Any]]) -> dict[str, Any]:
    for span in spans:
        if not span.get("parentSpanId") and span.get("kind") in ROOT_KINDS:
            return span
    for span in spans:
        if not span.get("parentSpanId"):
            return span
    for span in spans:
        if span.get("kind") in ROOT_KINDS:
            return span
    return spans[0]


def _numeric_usage(span: dict[str, Any]) -> dict[str, int] | None:
    raw = span.get("usage")
    if not isinstance(raw, dict):
        return None
    out: dict[str, int] = {}
    found = False
    for key in USAGE_KEYS:
        val = raw.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
            out[key] = int(val)
            found = True
    if not found:
        return None
    for key in USAGE_KEYS:
        out.setdefault(key, 0)
    if out["total"] == 0:
        parts = out["input"] + out["output"] + out["cacheRead"] + out["cacheWrite"] + out["reasoning"]
        if parts:
            out["total"] = parts
    return out


def span_tokens(span: dict[str, Any]) -> int | None:
    usage = _numeric_usage(span)
    if usage is None:
        return None
    return usage["total"]


def _aggregate_usage(root: dict[str, Any], spans: list[dict[str, Any]]) -> dict[str, int] | None:
    gen_usages = [u for s in spans if s.get("kind") == "generation" and (u := _numeric_usage(s)) is not None]
    if gen_usages:
        totals = {key: sum(u[key] for u in gen_usages) for key in USAGE_KEYS}
        if totals["total"] == 0:
            totals["total"] = (
                totals["input"]
                + totals["output"]
                + totals["cacheRead"]
                + totals["cacheWrite"]
                + totals["reasoning"]
            )
        return totals
    return _numeric_usage(root)


def _aggregate_cost(root: dict[str, Any], spans: list[dict[str, Any]]) -> float | None:
    gen_costs = [
        float(s["cost"])
        for s in spans
        if s.get("kind") == "generation"
        and isinstance(s.get("cost"), (int, float))
        and not isinstance(s.get("cost"), bool)
        and math.isfinite(s["cost"])
    ]
    if gen_costs:
        return round(sum(gen_costs), 6)
    root_cost = root.get("cost")
    if isinstance(root_cost, (int, float)) and not isinstance(root_cost, bool) and math.isfinite(root_cost):
        return round(float(root_cost), 6)
    return None


def _trace_duration_ms(root: dict[str, Any], spans: list[dict[str, Any]]) -> int | None:
    raw = root.get("durationMs")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw):
        return max(0, int(raw))
    starts = [t for s in spans if (t := parse_iso(s.get("startTime"))) is not None]
    ends = [t for s in spans if (t := parse_iso(s.get("endTime"))) is not None]
    if starts and ends:
        return max(0, int((max(ends) - min(starts)).total_seconds() * 1000))
    return None


def _trace_label(root: dict[str, Any], spans: list[dict[str, Any]]) -> str | None:
    for candidate in (root.get("inputPreview"), root.get("name")):
        if isinstance(candidate, str):
            text = " ".join(candidate.split())
            if text:
                return text[:80]
    for span in spans:
        if isinstance(span.get("name"), str) and span["name"].strip():
            return " ".join(span["name"].split())[:80]
    return None


def _first_field(root: dict[str, Any], spans: list[dict[str, Any]], key: str) -> Any:
    val = root.get(key)
    if val not in (None, ""):
        return val
    for span in spans:
        val = span.get(key)
        if val not in (None, ""):
            return val
    return None


def _aggregate_status(spans: list[dict[str, Any]]) -> str:
    statuses = {str(s.get("status") or "").lower() for s in spans}
    if "error" in statuses:
        return "error"
    if "aborted" in statuses:
        return "aborted"
    if "ok" in statuses:
        return "ok"
    return "unknown"


def _build_trace(trace_id: str, spans: list[dict[str, Any]], files: set[str]) -> dict[str, Any]:
    ordered = sorted(spans, key=span_sort_key)
    root = find_root(ordered)
    usage = _aggregate_usage(root, ordered)
    starts = [t for s in ordered if (t := parse_iso(s.get("startTime"))) is not None]
    ends = [t for s in ordered if (t := parse_iso(s.get("endTime"))) is not None]
    start_time = root.get("startTime") or (format_timestamp(min(starts)) if starts else None)
    end_time = root.get("endTime") or (format_timestamp(max(ends)) if ends else None)
    return {
        "traceId": trace_id,
        "sessionId": _first_field(root, ordered, "sessionId"),
        "harness": _first_field(root, ordered, "harness"),
        "rootSpanId": root.get("spanId"),
        "rootKind": root.get("kind"),
        "name": root.get("name"),
        "label": _trace_label(root, ordered),
        "startTime": start_time,
        "endTime": end_time,
        "durationMs": _trace_duration_ms(root, ordered),
        "status": root.get("status") or _aggregate_status(ordered),
        "error": root.get("error"),
        "model": _first_field(root, ordered, "model"),
        "provider": _first_field(root, ordered, "provider"),
        "usage": usage,
        "tokens": usage["total"] if usage is not None else None,
        "cost": _aggregate_cost(root, ordered),
        "toolCount": sum(1 for s in ordered if s.get("kind") == "tool"),
        "generationCount": sum(1 for s in ordered if s.get("kind") == "generation"),
        "errorCount": sum(1 for s in ordered if str(s.get("status") or "").lower() == "error"),
        "spanCount": len(ordered),
        "cwd": _first_field(root, ordered, "cwd"),
        "gitSha": _first_field(root, ordered, "gitSha"),
        "files": sorted(files),
        "spans": ordered,
    }


def _iter_trace_files(base: Path) -> list[Path]:
    if not os.path.lexists(base):
        return []
    if base.is_symlink():
        raise ObserveError(f"refusing symlink traces directory: {base}")
    if not base.is_dir():
        raise ObserveError(f"traces path is not a directory: {base}")
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        current = Path(dirpath)
        for dirname in list(dirnames):
            candidate = current / dirname
            if candidate.is_symlink():
                raise ObserveError(f"refusing symlink directory under traces: {candidate}")
        dirnames.sort()
        for filename in sorted(filenames):
            if not filename.endswith(".jsonl"):
                continue
            found.append(current / filename)
    return found


def load_traces(
    home: str | Path | None = None,
    since: str | dt.datetime | None = None,
    harness: str | None = "all",
    session: str | None = None,
) -> list[dict[str, Any]]:
    since_dt = parse_since(since)
    harness_filter = (harness or "all").strip().lower()
    base = traces_dir(home)
    grouped: dict[str, list[dict[str, Any]]] = {}
    files_by_trace: dict[str, set[str]] = {}
    for path in _iter_trace_files(base):
        rows = _read_jsonl_rows(path, "trace")
        for idx, row in enumerate(rows, start=1):
            trace_id = row.get("traceId")
            if not isinstance(trace_id, str) or not trace_id.strip():
                raise ObserveCorruptError(f"corrupt trace line {path}:{idx}: missing traceId")
            grouped.setdefault(trace_id, []).append(row)
            files_by_trace.setdefault(trace_id, set()).add(str(path))
    traces: list[dict[str, Any]] = []
    for trace_id, spans in grouped.items():
        trace = _build_trace(trace_id, spans, files_by_trace[trace_id])
        if harness_filter and harness_filter != "all":
            trace_harness = str(trace.get("harness") or "").strip().lower()
            if trace_harness != harness_filter:
                continue
        if session is not None and trace.get("sessionId") != session:
            continue
        if since_dt is not None:
            times = [
                t
                for s in trace["spans"]
                for key in ("startTime", "endTime")
                if (t := parse_iso(s.get(key))) is not None
            ]
            if not times or max(times) < since_dt:
                continue
        traces.append(trace)
    traces.sort(
        key=lambda t: (parse_iso(t.get("startTime")) or _EPOCH_UTC, t["traceId"]),
        reverse=True,
    )
    return traces


def resolve_trace(traces: list[dict[str, Any]], ref: str) -> dict[str, Any]:
    if not isinstance(ref, str) or not ref.strip():
        raise ObserveUsageError("trace reference must be a non-empty string")
    needle = ref.strip()
    if needle == "last":
        if not traces:
            raise ObserveMissingError("no traces found")
        return traces[0]
    exact = [t for t in traces if t.get("traceId") == needle]
    if exact:
        return exact[0]
    prefix = [t for t in traces if str(t.get("traceId") or "").startswith(needle)]
    if len(prefix) == 1:
        return prefix[0]
    if len(prefix) > 1:
        raise ObserveUsageError(f"ambiguous trace prefix {needle!r} matches {len(prefix)} traces")
    raise ObserveMissingError(f"trace not found: {needle}")


def resolve_span(spans: list[dict[str, Any]], ref: str | int) -> tuple[int, dict[str, Any]]:
    if isinstance(ref, bool):
        raise ObserveUsageError("span reference must be a spanId, prefix, or 1-based index")
    if isinstance(ref, int):
        idx = ref
        if 1 <= idx <= len(spans):
            return idx, spans[idx - 1]
        raise ObserveMissingError(f"span index #{idx} out of range (1..{len(spans)})")
    if not isinstance(ref, str) or not ref.strip():
        raise ObserveUsageError("span reference must be a non-empty string")
    needle = ref.strip()
    for idx, span in enumerate(spans, start=1):
        if span.get("spanId") == needle:
            return idx, span
    index_match = _SPAN_INDEX_RE.match(needle)
    if index_match:
        idx = int(index_match.group(1))
        if 1 <= idx <= len(spans):
            return idx, spans[idx - 1]
        if needle.startswith("#"):
            raise ObserveMissingError(f"span index #{idx} out of range (1..{len(spans)})")
    prefix = [
        (idx, span)
        for idx, span in enumerate(spans, start=1)
        if str(span.get("spanId") or "").startswith(needle)
    ]
    if len(prefix) == 1:
        return prefix[0]
    if len(prefix) > 1:
        raise ObserveUsageError(f"ambiguous span prefix {needle!r} matches {len(prefix)} spans")
    raise ObserveMissingError(f"span not found: {needle}")


def list_sessions(traces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for trace in traces:
        sid = trace.get("sessionId")
        key = sid if isinstance(sid, str) and sid else "<none>"
        grouped.setdefault(key, []).append(trace)
    sessions: list[dict[str, Any]] = []
    for sid, items in grouped.items():
        starts = [t for item in items if (t := parse_iso(item.get("startTime"))) is not None]
        ends = [t for item in items if (t := parse_iso(item.get("endTime"))) is not None]
        token_vals = [item["tokens"] for item in items if isinstance(item.get("tokens"), int)]
        cost_vals = [item["cost"] for item in items if isinstance(item.get("cost"), (int, float))]
        dur_vals = [item["durationMs"] for item in items if isinstance(item.get("durationMs"), int)]
        harnesses = sorted({str(item.get("harness")) for item in items if item.get("harness")})
        sessions.append(
            {
                "sessionId": None if sid == "<none>" else sid,
                "harnesses": harnesses,
                "traceCount": len(items),
                "firstStartTime": format_timestamp(min(starts)) if starts else None,
                "lastStartTime": format_timestamp(max(starts)) if starts else None,
                "lastEndTime": format_timestamp(max(ends)) if ends else None,
                "durationMs": sum(dur_vals) if dur_vals else None,
                "tokens": sum(token_vals) if token_vals else None,
                "cost": round(sum(cost_vals), 6) if cost_vals else None,
                "toolCount": sum(item["toolCount"] for item in items),
                "errorCount": sum(item["errorCount"] for item in items),
                "traceIds": [item["traceId"] for item in items],
            }
        )
    sessions.sort(
        key=lambda s: (parse_iso(s.get("lastStartTime")) or _EPOCH_UTC, s.get("sessionId") or ""),
        reverse=True,
    )
    return sessions


def _scan_dir_stats(base: Path) -> tuple[int, int, list[str]]:
    if not os.path.lexists(base):
        return 0, 0, []
    if base.is_symlink():
        return 0, 0, [f"symlink directory refused: {base}"]
    if not base.is_dir():
        return 0, 0, [f"not a directory: {base}"]
    count = 0
    total_bytes = 0
    errors: list[str] = []
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        current = Path(dirpath)
        for dirname in list(dirnames):
            candidate = current / dirname
            if candidate.is_symlink():
                errors.append(f"symlink directory refused: {candidate}")
        for filename in filenames:
            candidate = current / filename
            if candidate.is_symlink():
                errors.append(f"symlink file refused: {candidate}")
                continue
            try:
                meta = candidate.lstat()
            except OSError as exc:
                errors.append(f"unreadable path {candidate}: {exc}")
                continue
            if stat.S_ISREG(meta.st_mode):
                count += 1
                total_bytes += meta.st_size
    return count, total_bytes, errors


def _ledger_info(path: Path) -> dict[str, Any]:
    exists = os.path.lexists(path)
    if not exists:
        return {"path": str(path), "exists": False, "symlink": False, "bytes": 0, "mode": None}
    try:
        meta = path.lstat()
    except OSError:
        return {"path": str(path), "exists": True, "symlink": path.is_symlink(), "bytes": 0, "mode": None}
    is_link = stat.S_ISLNK(meta.st_mode)
    return {
        "path": str(path),
        "exists": True,
        "symlink": is_link,
        "bytes": 0 if is_link else meta.st_size,
        "mode": None if is_link else f"{stat.S_IMODE(meta.st_mode):04o}",
    }


def status(home: str | Path | None = None) -> dict[str, Any]:
    root = observe_home(home)
    exists = os.path.lexists(root)
    is_link = root.is_symlink() if exists else False
    mode = None
    writable = False
    if exists and not is_link:
        try:
            meta = root.lstat()
            mode = f"{stat.S_IMODE(meta.st_mode):04o}"
            writable = root.is_dir() and os.access(root, os.W_OK | os.X_OK)
        except OSError:
            writable = False
    t_dir = traces_dir(root)
    a_dir = artifacts_dir(root)
    t_count, t_bytes, _ = _scan_dir_stats(t_dir)
    a_count, a_bytes, _ = _scan_dir_stats(a_dir)
    flag = capture_flag_path(root)
    flag_exists = os.path.lexists(flag)
    env_disabled = os.environ.get("KEM_OBSERVE_CAPTURE") == "0"
    return {
        "ok": True,
        "home": str(root),
        "exists": exists,
        "symlink": is_link,
        "mode": mode,
        "writable": writable,
        "captureEnabled": (not env_disabled) and (not flag_exists),
        "captureFlagPath": str(flag),
        "captureFlagExists": flag_exists,
        "captureEnvDisabled": env_disabled,
        "traces": {"path": str(t_dir), "files": t_count, "bytes": t_bytes},
        "artifacts": {"path": str(a_dir), "files": a_count, "bytes": a_bytes},
        "contextLedger": _ledger_info(context_ledger_path(root)),
        "scoresLedger": _ledger_info(scores_path(root)),
        "daemonRequired": False,
    }


def doctor(home: str | Path | None = None) -> dict[str, Any]:
    info = status(home)
    errors: list[str] = []
    warnings: list[str] = []
    py_ver = tuple(sys.version_info[:3])
    if py_ver < (3, 10):
        errors.append(f"python 3.10+ required, found {'.'.join(map(str, py_ver))}")
    root = Path(info["home"])
    if info["symlink"]:
        errors.append(f"storage home must not be a symlink: {root}")
    elif info["exists"]:
        if not root.is_dir():
            errors.append(f"storage home is not a directory: {root}")
        else:
            if not info["writable"]:
                errors.append(f"storage home is not writable: {root}")
            if info["mode"] is not None and (int(info["mode"], 8) & 0o077):
                warnings.append(f"storage home mode {info['mode']} is broader than 0700: {root}")
    else:
        warnings.append(f"storage home does not exist yet (will be created on first capture): {root}")

    for label, target in (
        ("traces", Path(info["traces"]["path"])),
        ("artifacts", Path(info["artifacts"]["path"])),
    ):
        _c, _b, scan_errors = _scan_dir_stats(target)
        errors.extend(scan_errors)

    for label, entry in (
        ("context ledger", info["contextLedger"]),
        ("scores ledger", info["scoresLedger"]),
    ):
        if entry["symlink"]:
            errors.append(f"{label} must not be a symlink: {entry['path']}")
        elif entry["exists"] and entry["mode"] is not None and (int(entry["mode"], 8) & 0o077):
            warnings.append(f"{label} mode {entry['mode']} is broader than 0600: {entry['path']}")

    if os.path.lexists(Path(info["traces"]["path"])) and not Path(info["traces"]["path"]).is_symlink():
        try:
            load_traces(root)
        except ObserveError as exc:
            errors.append(str(exc))

    return {
        "ok": not errors,
        "python": ".".join(map(str, py_ver)),
        "status": info,
        "warnings": warnings,
        "errors": errors,
        "daemonRequired": False,
    }


def _collect_prunable_files(base: Path) -> list[tuple[Path, int, float]]:
    if not os.path.lexists(base):
        return []
    if base.is_symlink():
        raise ObserveError(f"refusing symlink directory during prune: {base}")
    if not base.is_dir():
        raise ObserveError(f"expected directory during prune: {base}")
    items: list[tuple[Path, int, float]] = []
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = sorted(d for d in dirnames if not (current / d).is_symlink())
        for filename in sorted(filenames):
            candidate = current / filename
            if candidate.is_symlink():
                continue
            try:
                meta = candidate.lstat()
            except OSError:
                continue
            if stat.S_ISREG(meta.st_mode):
                items.append((candidate, meta.st_size, meta.st_mtime))
    return items


def _remove_empty_dirs(base: Path) -> None:
    if not base.exists() or base.is_symlink() or not base.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(base, topdown=False, followlinks=False):
        current = Path(dirpath)
        if current == base or current.is_symlink():
            continue
        try:
            if not any(current.iterdir()):
                current.rmdir()
        except OSError:
            continue


def prune(
    home: str | Path | None = None,
    max_days: int = 30,
    max_mb: float = 500,
    dry_run: bool = False,
) -> dict[str, Any]:
    if isinstance(max_days, bool) or not isinstance(max_days, int) or max_days < 0:
        raise ObserveUsageError("--max-days must be a non-negative integer")
    if (
        isinstance(max_mb, bool)
        or not isinstance(max_mb, (int, float))
        or not math.isfinite(max_mb)
        or max_mb < 0
    ):
        raise ObserveUsageError("--max-mb must be a non-negative number")

    root = observe_home(home)
    t_dir = traces_dir(root)
    a_dir = artifacts_dir(root)
    candidates = _collect_prunable_files(t_dir) + _collect_prunable_files(a_dir)

    cutoff = utcnow().timestamp() - (max_days * 86400)
    to_remove: dict[Path, tuple[int, float]] = {}
    kept: list[tuple[Path, int, float]] = []
    for path, size, mtime in candidates:
        if mtime < cutoff:
            to_remove[path] = (size, mtime)
        else:
            kept.append((path, size, mtime))

    max_bytes = int(max_mb * 1024 * 1024)
    kept.sort(key=lambda item: (item[2], str(item[0])))
    remaining_bytes = sum(size for _path, size, _mtime in kept)
    still_kept: list[tuple[Path, int, float]] = []
    for path, size, mtime in kept:
        if remaining_bytes > max_bytes:
            to_remove[path] = (size, mtime)
            remaining_bytes -= size
        else:
            still_kept.append((path, size, mtime))

    removed_paths = sorted(to_remove.keys(), key=str)
    removed_bytes = sum(to_remove[path][0] for path in removed_paths)
    if not dry_run:
        for path in removed_paths:
            try:
                path.unlink()
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise ObserveError(f"cannot remove {path}: {exc}") from exc
        _remove_empty_dirs(t_dir)
        _remove_empty_dirs(a_dir)

    return {
        "ok": True,
        "home": str(root),
        "dryRun": bool(dry_run),
        "maxDays": max_days,
        "maxMb": max_mb,
        "removedCount": len(removed_paths),
        "removedBytes": removed_bytes,
        "remainingBytes": remaining_bytes,
        "keptCount": len(still_kept),
        "removed": [str(path) for path in removed_paths],
    }
