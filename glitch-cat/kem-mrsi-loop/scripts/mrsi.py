#!/usr/bin/env python3
"""Deterministic MRSI (Measure -> Rank -> Split -> Improve) ledger CLI."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import shlex
import stat
import statistics
import subprocess
import sys
import time
from typing import Any, Iterator

SCHEMA_VERSION = 1
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
DEFAULT_WOBBLE_PCT = 20.0
DEFAULT_MIN_GAIN_PCT = 5.0
DEFAULT_PATIENCE = 2
DEFAULT_MAX_ROUNDS = 10


class MrsiError(Exception):
    def __init__(self, message: str, exit_code: int = EXIT_USAGE):
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code


class _MrsiArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:
        raise MrsiError(message, EXIT_USAGE)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _extract_global_json(argv: list[str]) -> tuple[bool, list[str]]:
    use_json = False
    cleaned: list[str] = []
    after_sep = False
    for token in argv:
        if after_sep:
            cleaned.append(token)
            continue
        if token == "--":
            after_sep = True
            cleaned.append(token)
            continue
        if token == "--json":
            use_json = True
            continue
        cleaned.append(token)
    return use_json, cleaned


def _strip_cmd_separator(cmd: list[str]) -> list[str]:
    if cmd and cmd[0] == "--":
        return cmd[1:]
    return cmd


def _reject_symlink(path: Path, label: str) -> None:
    if path.is_symlink():
        raise MrsiError(f"{label} must not be a symlink: {path}", EXIT_FAIL)


def _require_regular_fd(fd: int, path: Path, label: str) -> None:
    mode = os.fstat(fd).st_mode
    if not stat.S_ISREG(mode):
        raise MrsiError(f"{label} is not a regular file: {path}", EXIT_FAIL)


def _reject_non_finite(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant {token!r}")


def _open_regular_read(path: Path, label: str, *, missing_exit: int = EXIT_USAGE) -> int:
    _reject_symlink(path, label)
    if not os.path.lexists(path):
        raise MrsiError(f"{label} not found: {path}", missing_exit)
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise MrsiError(f"{label} is not a regular file: {path}", EXIT_FAIL)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise MrsiError(f"cannot read {label} {path}: {exc}", EXIT_FAIL) from exc
    try:
        _require_regular_fd(fd, path, label)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _check_ledger_path_writable(path: Path) -> None:
    _reject_symlink(path, "ledger")
    if os.path.lexists(path) and not path.is_file():
        raise MrsiError(f"ledger is not a regular file: {path}", EXIT_FAIL)


def _open_ledger_append(path: Path) -> int:
    _check_ledger_path_writable(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except OSError as exc:
        raise MrsiError(f"cannot open ledger {path}: {exc}", EXIT_FAIL) from exc
    try:
        _require_regular_fd(fd, path, "ledger")
    except BaseException:
        os.close(fd)
        raise
    return fd


def _append_records(path: Path, records: list[dict[str, Any]]) -> None:
    fd = _open_ledger_append(path)
    try:
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    except (OSError, ValueError) as exc:
        raise MrsiError(f"failed writing ledger {path}: {exc}", EXIT_FAIL) from exc


def _read_records(path: Path, *, allow_missing: bool = False) -> list[dict[str, Any]]:
    _reject_symlink(path, "ledger")
    if not os.path.lexists(path):
        if allow_missing:
            return []
        raise MrsiError(f"ledger not found: {path}", EXIT_USAGE)
    fd = _open_regular_read(path, "ledger")
    records: list[dict[str, Any]] = []
    with os.fdopen(fd, "r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line:
                continue
            try:
                item = json.loads(line, parse_constant=_reject_non_finite)
            except (json.JSONDecodeError, ValueError) as exc:
                raise MrsiError(f"corrupt JSONL at {path}:{line_no}: {exc}", EXIT_FAIL) from exc
            if not isinstance(item, dict):
                raise MrsiError(f"expected JSON object at {path}:{line_no}", EXIT_FAIL)
            records.append(item)
    return records


@contextmanager
def _serial_lock(ledger_path: Path) -> Iterator[None]:
    lock_path = Path(f"{ledger_path}.lock")
    _reject_symlink(lock_path, "lock file")
    if os.path.lexists(lock_path) and not lock_path.is_file():
        raise MrsiError(f"lock file is not a regular file: {lock_path}", EXIT_FAIL)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        raise MrsiError(f"cannot open lock file {lock_path}: {exc}", EXIT_FAIL) from exc
    try:
        _require_regular_fd(fd, lock_path, "lock file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(fd)


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_positive_int(value: int, label: str) -> None:
    if value < 1:
        raise MrsiError(f"{label} must be >= 1", EXIT_USAGE)


def _validate_non_negative_float(value: float, label: str) -> None:
    if not math.isfinite(value) or value < 0:
        raise MrsiError(f"{label} must be a finite number >= 0", EXIT_USAGE)


def _validate_optional_timeout(value: float | None, label: str) -> None:
    if value is not None and (not math.isfinite(value) or value <= 0):
        raise MrsiError(f"{label} must be a finite number > 0", EXIT_USAGE)


def _parse_check_argv(check_cmd: str | None) -> list[str] | None:
    if check_cmd is None or check_cmd == "":
        return None
    try:
        argv = shlex.split(check_cmd)
    except ValueError as exc:
        raise MrsiError(f"invalid --check command: {exc}", EXIT_USAGE) from exc
    if not argv:
        raise MrsiError("empty --check command", EXIT_USAGE)
    return argv


def _validate_hill_target(
    target_ms: float | None, target_factor: float | None
) -> tuple[float | None, float | None]:
    if target_ms is not None and target_factor is not None:
        raise MrsiError("pass at most one of --target-ms or --target-factor", EXIT_USAGE)
    if target_ms is not None:
        if not _is_finite_number(target_ms) or target_ms <= 0:
            raise MrsiError("--target-ms must be a finite number > 0", EXIT_USAGE)
        return float(target_ms), None
    if target_factor is not None:
        if not _is_finite_number(target_factor) or target_factor <= 1.0:
            raise MrsiError("--target-factor must be a finite number > 1.0", EXIT_USAGE)
        return None, float(target_factor)
    return None, None


def _validate_exec_inputs(
    *,
    step: str,
    cmd: list[str],
    cwd: Path | None,
    repeat: int,
    wobble_pct: float,
    timeout: float | None,
    check_cmd: str | None,
    check_timeout: float | None,
) -> tuple[str, list[str] | None]:
    clean_step = step.strip()
    if not clean_step:
        raise MrsiError("--step must not be empty", EXIT_USAGE)
    if not cmd:
        raise MrsiError("missing command after --", EXIT_USAGE)
    if cwd is not None and not cwd.is_dir():
        raise MrsiError(f"--cwd is not a directory: {cwd}", EXIT_USAGE)
    _validate_positive_int(repeat, "--repeat")
    _validate_non_negative_float(wobble_pct, "--wobble-pct")
    _validate_optional_timeout(timeout, "--timeout")
    _validate_optional_timeout(check_timeout, "--check-timeout")
    check_argv = _parse_check_argv(check_cmd)
    return clean_step, check_argv


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _run_once(cmd: list[str], cwd: Path | None, timeout: float | None) -> tuple[float, int, str, str]:
    start = time.perf_counter_ns()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000.0
        return elapsed_ms, proc.returncode, _sha256_hex(proc.stdout), _sha256_hex(proc.stderr)
    except subprocess.TimeoutExpired:
        elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000.0
        return elapsed_ms, 124, "", ""
    except OSError as exc:
        raise MrsiError(f"failed to execute {cmd[0]!r}: {exc}", EXIT_FAIL) from exc


def _stats(runs_ms: list[float], wobble_pct: float) -> dict[str, Any]:
    ordered = sorted(runs_ms)
    raw_median = float(statistics.median(ordered))
    raw_min = ordered[0]
    raw_max = ordered[-1]
    raw_spread = ((raw_max - raw_min) / raw_median) * 100.0 if raw_median > 0 else 0.0
    wobble = len(ordered) >= 2 and raw_spread > wobble_pct
    return {
        "runs_ms": [round(val, 3) for val in runs_ms],
        "median_ms": round(raw_median, 3),
        "min_ms": round(raw_min, 3),
        "max_ms": round(raw_max, 3),
        "spread_pct": round(raw_spread, 2),
        "wobble": wobble,
        "_raw_median_ms": raw_median,
        "_raw_min_ms": raw_min,
        "_raw_max_ms": raw_max,
    }


def _measure_command(
    *,
    cmd: list[str],
    cwd: Path | None,
    repeat: int,
    wobble_pct: float,
    timeout: float | None,
    check_argv: list[str] | None,
    check_timeout: float | None,
) -> dict[str, Any]:
    runs_ms: list[float] = []
    exit_codes: list[int] = []
    stdout_hashes: list[str] = []
    stderr_hashes: list[str] = []
    for _ in range(repeat):
        elapsed_ms, code, out_hash, err_hash = _run_once(cmd, cwd, timeout)
        runs_ms.append(elapsed_ms)
        exit_codes.append(code)
        stdout_hashes.append(out_hash)
        stderr_hashes.append(err_hash)
    if check_argv is not None:
        _, check_exit, _, _ = _run_once(check_argv, cwd, check_timeout if check_timeout is not None else timeout)
        check_ok = check_exit == 0
    else:
        check_exit, check_ok = None, True
    summary = _stats(runs_ms, wobble_pct)
    first_bad = next((code for code in exit_codes if code != 0), 0)
    summary.update(
        {
            "exit_code": first_bad,
            "exit_codes": exit_codes,
            "check_exit": check_exit,
            "check_ok": check_ok,
            "stdout_sha256": stdout_hashes[-1],
            "stderr_sha256": stderr_hashes[-1],
            "output_stable": all(code != 124 for code in exit_codes) and len(set(stdout_hashes)) == 1,
            "ok": first_bad == 0 and check_ok,
        }
    )
    return summary


def cmd_measure(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    cmd = _strip_cmd_separator(args.command)
    cwd = Path(args.cwd) if args.cwd else None
    step, check_argv = _validate_exec_inputs(
        step=args.step,
        cmd=cmd,
        cwd=cwd,
        repeat=args.repeat,
        wobble_pct=args.wobble_pct,
        timeout=args.timeout,
        check_cmd=args.check,
        check_timeout=args.check_timeout,
    )
    _validate_positive_int(args.freq, "--freq")
    opt_target_ms, opt_target_factor = _validate_hill_target(args.target_ms, args.target_factor)

    ledger = Path(args.ledger)
    _check_ledger_path_writable(ledger)
    lock_path = Path(f"{ledger}.lock")
    _reject_symlink(lock_path, "lock file")

    with _serial_lock(ledger):
        measured = _measure_command(
            cmd=cmd,
            cwd=cwd,
            repeat=args.repeat,
            wobble_pct=args.wobble_pct,
            timeout=args.timeout,
            check_argv=check_argv,
            check_timeout=args.check_timeout,
        )
        raw_median_ms = measured.pop("_raw_median_ms")
        measured.pop("_raw_min_ms", None)
        measured.pop("_raw_max_ms", None)
        if opt_target_factor is not None:
            if raw_median_ms > 0:
                effective_target_ms = round(raw_median_ms / opt_target_factor, 3)
                effective_target_factor: float | None = opt_target_factor
            else:
                effective_target_ms = None
                effective_target_factor = None
        elif opt_target_ms is not None:
            effective_target_ms = round(opt_target_ms, 3)
            effective_target_factor = None
        else:
            effective_target_ms = None
            effective_target_factor = None
        target_met = (
            bool(measured["ok"]) and measured["median_ms"] <= effective_target_ms
            if effective_target_ms is not None
            else None
        )
        score = round(measured["median_ms"] * args.freq, 3)
        record: dict[str, Any] = {
            "schema": SCHEMA_VERSION,
            "kind": "measure",
            "ts": _utc_now(),
            "step": step,
            "frequency": args.freq,
            "score": score,
            "source": "timer",
            "target": args.target,
            "target_ms": effective_target_ms,
            "target_factor": effective_target_factor,
            "target_met": target_met,
            "tokens": None,
            "cmd": cmd,
            "check": args.check if check_argv is not None else None,
            **measured,
        }
        _append_records(ledger, [record])
    return record, EXIT_OK if record["ok"] else EXIT_FAIL


def _number(value: Any, default: float = 0.0) -> float:
    if _is_finite_number(value):
        return float(value)
    return default


def _optional_int(value: Any) -> int | None:
    if _is_finite_number(value):
        return int(value)
    return None


def _build_ingest_record(
    *,
    step: str,
    median_ms: float,
    frequency: int,
    tokens: int | None,
    source: str,
    ok: bool,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    freq = max(1, frequency)
    med = round(max(0.0, median_ms), 3)
    return {
        "schema": SCHEMA_VERSION,
        "kind": "measure",
        "ts": _utc_now(),
        "step": step,
        "frequency": freq,
        "median_ms": med,
        "min_ms": med,
        "max_ms": med,
        "runs_ms": [med],
        "spread_pct": 0.0,
        "wobble": False,
        "score": round(med * freq, 3),
        "tokens": tokens,
        "source": source,
        "ok": ok,
        "exit_code": 0 if ok else 1,
        "check_ok": True,
        "check_exit": None,
        "check": None,
        "meta": meta or {},
    }


def _tokens_from_item(item: dict[str, Any]) -> int | None:
    for key in ("tokens", "totalTokens"):
        parsed = _optional_int(item.get(key))
        if parsed is not None:
            return parsed
    usage = item.get("usage")
    if isinstance(usage, dict):
        for key in ("total", "totalTokens"):
            if usage.get(key) is not None:
                parsed = _optional_int(usage.get(key))
                if parsed is not None:
                    return parsed
    return None


def _episode_error_count(ep: dict[str, Any]) -> int:
    for key in ("errors", "errorCount"):
        parsed = _optional_int(ep.get(key))
        if parsed is not None:
            return parsed
    return 0


def _ingest_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    command = str(payload.get("command") or "")
    raw_data = payload.get("data")
    data = raw_data if isinstance(raw_data, dict) else payload

    records: list[dict[str, Any]] = []
    if command == "sessions" or "sessions" in data:
        sessions = data.get("sessions")
        if not isinstance(sessions, list):
            raise MrsiError("sessions payload missing list 'sessions'", EXIT_USAGE)
        for item in sessions:
            if not isinstance(item, dict):
                continue
            raw_sid = item.get("sessionId")
            session_id = "none" if raw_sid is None or raw_sid == "" else str(raw_sid)
            trace_count = max(1, _optional_int(item.get("traceCount")) or 1)
            total_ms = _number(item.get("durationMs"))
            records.append(
                _build_ingest_record(
                    step=f"session:{session_id}",
                    median_ms=total_ms / trace_count,
                    frequency=trace_count,
                    tokens=_tokens_from_item(item),
                    source="kem-observe:sessions",
                    ok=(_optional_int(item.get("errorCount")) or 0) == 0,
                    meta={"traceCount": trace_count, "toolCount": _optional_int(item.get("toolCount")) or 0},
                )
            )
        return records

    if command == "show" or isinstance(data.get("trace"), dict):
        trace = data.get("trace")
        if not isinstance(trace, dict):
            raise MrsiError("show payload missing object 'trace'", EXIT_USAGE)
        spans = trace.get("spans")
        if not isinstance(spans, list):
            raise MrsiError("show payload missing list 'trace.spans'", EXIT_USAGE)
        root_span_id = trace.get("rootSpanId")
        non_root = [
            span
            for span in spans
            if isinstance(span, dict)
            and not (root_span_id is not None and span.get("spanId") == root_span_id)
            and not (span.get("parentSpanId") is None and span.get("kind") in {"turn", "subagent"})
        ]
        target_spans = non_root if non_root else [span for span in spans if isinstance(span, dict)]
        grouped: dict[str, dict[str, Any]] = {}
        for span in target_spans:
            kind = str(span.get("kind") or "span")
            label = str(span.get("toolName") or span.get("name") or kind)
            key = f"{kind}:{label}"
            bucket = grouped.setdefault(key, {"durations": [], "tokens": 0, "has_tokens": False, "ok": True})
            bucket["durations"].append(_number(span.get("durationMs")))
            tok = _tokens_from_item(span)
            if tok is not None:
                bucket["tokens"] += tok
                bucket["has_tokens"] = True
            if bool(span.get("error")) or span.get("status") in {"error", "failed"}:
                bucket["ok"] = False
        for key, bucket in grouped.items():
            durs = bucket["durations"]
            records.append(
                _build_ingest_record(
                    step=key,
                    median_ms=float(statistics.median(durs)) if durs else 0.0,
                    frequency=len(durs),
                    tokens=bucket["tokens"] if bucket["has_tokens"] else None,
                    source="kem-observe:show",
                    ok=bucket["ok"],
                )
            )
        return records

    if command == "mcp" or "groups" in data or ("calls" in data and "totalDurationMs" in data):
        groups = data.get("groups")
        if isinstance(groups, dict) and groups:
            for name, info in groups.items():
                if not isinstance(info, dict):
                    continue
                calls = max(0, _optional_int(info.get("calls")) or 0)
                search = max(0, _optional_int(info.get("search")) or 0)
                help_cnt = max(0, _optional_int(info.get("help")) or 0)
                lifecycle = max(0, _optional_int(info.get("lifecycle")) or 0)
                event_count = calls + search + help_cnt + lifecycle
                if event_count == 0:
                    explicit_total = _optional_int(info.get("total"))
                    event_count = max(0, explicit_total or 0)
                if event_count == 0:
                    continue
                total_ms = _number(info.get("totalDurationMs") or info.get("durationMs"))
                p50 = info.get("p50LatencyMs")
                if p50 is None and isinstance(info.get("latencyMs"), dict):
                    p50 = info["latencyMs"].get("p50")
                if calls > 0 and _is_finite_number(p50):
                    med_ms = float(p50)
                    freq = calls
                else:
                    med_ms = total_ms / event_count
                    freq = event_count
                errors = _optional_int(info.get("errors")) or 0
                records.append(
                    _build_ingest_record(
                        step=f"mcp:{name}",
                        median_ms=med_ms,
                        frequency=freq,
                        tokens=None,
                        source="kem-observe:mcp",
                        ok=errors == 0,
                        meta={
                            "calls": calls,
                            "search": search,
                            "help": help_cnt,
                            "lifecycle": lifecycle,
                            "errors": errors,
                        },
                    )
                )
            return records
        calls = max(0, _optional_int(data.get("calls")) or 0)
        total = max(
            0,
            _optional_int(data.get("total"))
            or (calls + max(0, _optional_int(data.get("search")) or 0) + max(0, _optional_int(data.get("help")) or 0) + max(0, _optional_int(data.get("lifecycle")) or 0)),
        )
        total_ms = _number(data.get("totalDurationMs"))
        p50_top = data.get("p50LatencyMs")
        if p50_top is None and isinstance(data.get("latencyMs"), dict):
            p50_top = data["latencyMs"].get("p50")
        if calls > 0 and _is_finite_number(p50_top):
            records.append(
                _build_ingest_record(
                    step="mcp:total",
                    median_ms=float(p50_top),
                    frequency=calls,
                    tokens=None,
                    source="kem-observe:mcp",
                    ok=(_optional_int(data.get("errors")) or 0) == 0,
                    meta={"calls": calls, "total": total, "errors": _optional_int(data.get("errors")) or 0},
                )
            )
        elif total > 0:
            records.append(
                _build_ingest_record(
                    step="mcp:total",
                    median_ms=total_ms / total,
                    frequency=total,
                    tokens=None,
                    source="kem-observe:mcp",
                    ok=(_optional_int(data.get("errors")) or 0) == 0,
                    meta={"calls": calls, "total": total, "errors": _optional_int(data.get("errors")) or 0},
                )
            )
        return records

    if command == "episodes" or "episodes" in data:
        episodes = data.get("episodes")
        if not isinstance(episodes, list):
            raise MrsiError("episodes payload missing list 'episodes'", EXIT_USAGE)
        grouped_ep: dict[str, dict[str, Any]] = {}
        for ep in episodes:
            if not isinstance(ep, dict):
                continue
            skill = str(ep.get("skill") or ep.get("anchor") or ep.get("anchorKind") or "turn")
            key = f"episode:{skill}"
            bucket = grouped_ep.setdefault(key, {"durations": [], "tokens": 0, "has_tokens": False, "ok": True})
            bucket["durations"].append(_number(ep.get("durationMs")))
            tok = _tokens_from_item(ep)
            if tok is not None:
                bucket["tokens"] += tok
                bucket["has_tokens"] = True
            if _episode_error_count(ep) > 0:
                bucket["ok"] = False
        for key, bucket in grouped_ep.items():
            durs = bucket["durations"]
            records.append(
                _build_ingest_record(
                    step=key,
                    median_ms=float(statistics.median(durs)) if durs else 0.0,
                    frequency=len(durs),
                    tokens=bucket["tokens"] if bucket["has_tokens"] else None,
                    source="kem-observe:episodes",
                    ok=bucket["ok"],
                )
            )
        return records

    raise MrsiError(f"unsupported kem-observe payload command={command!r}", EXIT_USAGE)


def cmd_ingest(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    if args.source == "-":
        raw = sys.stdin.read()
    else:
        source_path = Path(args.source)
        fd = _open_regular_read(source_path, "ingest input", missing_exit=EXIT_USAGE)
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            raw = handle.read()
    try:
        payload = json.loads(raw, parse_constant=_reject_non_finite)
    except (json.JSONDecodeError, ValueError) as exc:
        raise MrsiError(f"invalid ingest JSON: {exc}", EXIT_USAGE) from exc
    if not isinstance(payload, dict):
        raise MrsiError("ingest JSON root must be an object", EXIT_USAGE)

    records = _ingest_payload(payload)
    ledger = Path(args.ledger)
    _check_ledger_path_writable(ledger)
    if records:
        with _serial_lock(ledger):
            _append_records(ledger, records)
    return {
        "ok": True,
        "ledger": str(ledger),
        "ingested": len(records),
        "steps": [r["step"] for r in records],
    }, EXIT_OK


def _effective_rows(records: list[dict[str, Any]], include_all: bool) -> list[dict[str, Any]]:
    if include_all:
        rows: list[dict[str, Any]] = []
        for rec in records:
            if rec.get("kind") == "measure":
                rows.append(rec)
            elif rec.get("kind") == "gate":
                freq = max(1, _optional_int(rec.get("frequency")) or 1)
                med = _number(rec.get("median_ms"), _number(rec.get("candidate_ms")))
                rows.append(
                    {
                        **rec,
                        "median_ms": med,
                        "frequency": freq,
                        "score": round(med * freq, 3),
                        "source": rec.get("source") or "gate",
                    }
                )
        return rows

    latest: dict[str, dict[str, Any]] = {}
    for rec in records:
        kind = rec.get("kind")
        if kind == "measure" and bool(rec.get("ok")):
            latest[str(rec.get("step", ""))] = rec
        elif kind == "gate" and rec.get("decision") == "keep":
            freq = max(1, _optional_int(rec.get("frequency")) or 1)
            med = _number(rec.get("median_ms"), _number(rec.get("candidate_ms")))
            latest[str(rec.get("step", ""))] = {
                **rec,
                "median_ms": med,
                "frequency": freq,
                "score": round(med * freq, 3),
                "source": rec.get("source") or "gate",
            }
    return list(latest.values())


def cmd_rank(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    if args.top is not None:
        _validate_positive_int(args.top, "--top")
    ledger = Path(args.ledger)
    records = _read_records(ledger)
    rows = _effective_rows(records, include_all=args.all)
    normalized: list[dict[str, Any]] = []
    for rec in rows:
        med = _number(rec.get("median_ms"))
        freq = max(1, _optional_int(rec.get("frequency")) or 1)
        score = round(med * freq, 3)
        normalized.append(
            {
                "step": str(rec.get("step", "")),
                "median_ms": round(med, 3),
                "frequency": freq,
                "score": score,
                "tokens": _optional_int(rec.get("tokens")),
                "wobble": bool(rec.get("wobble")),
                "spread_pct": _number(rec.get("spread_pct")),
                "ok": bool(rec.get("ok", True)),
                "source": str(rec.get("source") or "timer"),
                "target_ms": float(rec["target_ms"]) if _is_finite_number(rec.get("target_ms")) else None,
                "target_factor": float(rec["target_factor"]) if _is_finite_number(rec.get("target_factor")) else None,
                "target_met": rec.get("target_met") if isinstance(rec.get("target_met"), bool) else None,
                "ts": rec.get("ts"),
            }
        )
    normalized.sort(key=lambda row: (-row["score"], -row["median_ms"], row["step"]))
    total_score = round(sum(row["score"] for row in normalized), 3)
    for idx, row in enumerate(normalized, 1):
        row["rank"] = idx
        row["share_pct"] = round((row["score"] / total_score) * 100.0, 1) if total_score > 0 else 0.0
    if args.top is not None:
        normalized = normalized[: args.top]
    return {
        "ok": True,
        "ledger": str(ledger),
        "count": len(normalized),
        "total_score": total_score,
        "rows": normalized,
        "format": args.format,
    }, EXIT_OK


def _latest_baseline(records: list[dict[str, Any]], step: str) -> dict[str, Any] | None:
    baseline: dict[str, Any] | None = None
    for rec in records:
        if rec.get("step") != step:
            continue
        if rec.get("kind") == "measure" and bool(rec.get("ok")):
            med = _number(rec.get("median_ms"))
            baseline = {
                "median_ms": med,
                "min_ms": _number(rec.get("min_ms"), med),
                "max_ms": _number(rec.get("max_ms"), med),
                "wobble": bool(rec.get("wobble")),
                "frequency": max(1, _optional_int(rec.get("frequency")) or 1),
                "check": rec.get("check") or None,
                "target_ms": float(rec["target_ms"]) if _is_finite_number(rec.get("target_ms")) else None,
                "target_factor": float(rec["target_factor"]) if _is_finite_number(rec.get("target_factor")) else None,
                "ts": rec.get("ts"),
            }
        elif rec.get("kind") == "gate" and rec.get("decision") == "keep":
            cand = _number(rec.get("median_ms"), _number(rec.get("candidate_ms")))
            baseline = {
                "median_ms": cand,
                "min_ms": _number(rec.get("min_ms"), cand),
                "max_ms": _number(rec.get("max_ms"), cand),
                "wobble": bool(rec.get("wobble")),
                "frequency": max(1, _optional_int(rec.get("frequency")) or 1),
                "check": rec.get("check") or None,
                "target_ms": float(rec["target_ms"]) if _is_finite_number(rec.get("target_ms")) else None,
                "target_factor": float(rec["target_factor"]) if _is_finite_number(rec.get("target_factor")) else None,
                "ts": rec.get("ts"),
            }
    return baseline


def _gate_history(records: list[dict[str, Any]], step: str) -> tuple[int, int]:
    total_rounds = 0
    consecutive_discards = 0
    for rec in records:
        if rec.get("step") != step:
            continue
        if rec.get("kind") == "measure" and bool(rec.get("ok")):
            total_rounds = 0
            consecutive_discards = 0
            continue
        if rec.get("kind") != "gate":
            continue
        total_rounds += 1
        if rec.get("decision") == "keep":
            consecutive_discards = 0
        else:
            consecutive_discards += 1
    return total_rounds, consecutive_discards


def cmd_gate(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    cmd = _strip_cmd_separator(args.command)
    cwd = Path(args.cwd) if args.cwd else None
    step, check_argv = _validate_exec_inputs(
        step=args.step,
        cmd=cmd,
        cwd=cwd,
        repeat=args.repeat,
        wobble_pct=args.wobble_pct,
        timeout=args.timeout,
        check_cmd=args.check,
        check_timeout=args.check_timeout,
    )
    _validate_positive_int(args.patience, "--patience")
    _validate_positive_int(args.max_rounds, "--max-rounds")
    _validate_non_negative_float(args.min_gain_pct, "--min-gain-pct")
    if args.freq is not None:
        _validate_positive_int(args.freq, "--freq")
    opt_target_ms, opt_target_factor = _validate_hill_target(args.target_ms, args.target_factor)

    ledger = Path(args.ledger)
    initial_records = _read_records(ledger)
    initial_baseline = _latest_baseline(initial_records, step)
    if initial_baseline is None:
        raise MrsiError(f"no passing baseline for step {step!r} in {ledger}; run measure first", EXIT_USAGE)
    supplied_check = args.check if check_argv is not None else None
    if initial_baseline.get("check") is not None and supplied_check != initial_baseline.get("check"):
        raise MrsiError(
            f"frozen --check mismatch for step {step!r}: baseline requires {initial_baseline['check']!r}",
            EXIT_USAGE,
        )

    with _serial_lock(ledger):
        records = _read_records(ledger)
        baseline = _latest_baseline(records, step)
        if baseline is None:
            raise MrsiError(f"no passing baseline for step {step!r} in {ledger}; run measure first", EXIT_USAGE)
        base_check = baseline.get("check")
        supplied_check = args.check if check_argv is not None else None
        if base_check is not None and supplied_check != base_check:
            raise MrsiError(
                f"frozen --check mismatch for step {step!r}: baseline requires {base_check!r}",
                EXIT_USAGE,
            )
        prior_rounds, prior_discards = _gate_history(records, step)
        base_ms = baseline["median_ms"]
        if opt_target_ms is not None:
            effective_target_ms = round(opt_target_ms, 3)
            effective_target_factor = None
        elif opt_target_factor is not None:
            if base_ms > 0:
                effective_target_ms = round(base_ms / opt_target_factor, 3)
                effective_target_factor = opt_target_factor
            else:
                effective_target_ms = None
                effective_target_factor = None
        else:
            effective_target_ms = baseline.get("target_ms")
            effective_target_factor = baseline.get("target_factor")
        if prior_rounds >= args.max_rounds:
            return {
                "ok": False,
                "kind": "gate",
                "step": step,
                "decision": "discard",
                "reason": "max_rounds",
                "stopped": True,
                "plateau": prior_discards >= args.patience,
                "round": prior_rounds,
                "max_rounds": args.max_rounds,
                "consecutive_discards": prior_discards,
                "baseline_ms": round(base_ms, 3),
                "candidate_ms": None,
                "gain_pct": None,
                "target_ms": effective_target_ms,
                "target_factor": effective_target_factor,
                "target_met": None,
                "target_remaining_ms": None,
            }, EXIT_FAIL

        measured = _measure_command(
            cmd=cmd,
            cwd=cwd,
            repeat=args.repeat,
            wobble_pct=args.wobble_pct,
            timeout=args.timeout,
            check_argv=check_argv,
            check_timeout=args.check_timeout,
        )
        raw_cand_ms = measured.pop("_raw_median_ms")
        measured.pop("_raw_min_ms", None)
        raw_cand_max = measured.pop("_raw_max_ms")
        cand_ms = measured["median_ms"]
        raw_gain_pct = ((base_ms - raw_cand_ms) / base_ms) * 100.0 if base_ms > 0 else 0.0
        gain_pct = round(raw_gain_pct, 2)
        speedup = round(base_ms / raw_cand_ms, 3) if raw_cand_ms > 0 else None
        any_wobble = bool(baseline["wobble"] or measured["wobble"])
        overlaps = baseline["min_ms"] <= raw_cand_max

        if not measured["ok"]:
            decision, reason = "discard", "regression"
        elif raw_cand_ms >= base_ms or raw_gain_pct < args.min_gain_pct:
            decision, reason = "discard", "no_gain"
        elif any_wobble and not args.allow_wobble and overlaps:
            decision, reason = "discard", "wobble"
        else:
            decision, reason = "keep", "faster"

        freq = args.freq if args.freq is not None else baseline["frequency"]
        new_round = prior_rounds + 1
        new_discards = 0 if decision == "keep" else prior_discards + 1
        plateau = new_discards >= args.patience
        target_met = (
            bool(measured["ok"]) and cand_ms <= effective_target_ms
            if effective_target_ms is not None
            else None
        )
        target_remaining_ms = (
            round(max(0.0, cand_ms - effective_target_ms), 3)
            if effective_target_ms is not None and measured["ok"]
            else None
        )
        record: dict[str, Any] = {
            "schema": SCHEMA_VERSION,
            "kind": "gate",
            "ts": _utc_now(),
            "step": step,
            "frequency": freq,
            "score": round(cand_ms * freq, 3),
            "baseline_ms": round(base_ms, 3),
            "candidate_ms": cand_ms,
            "gain_pct": gain_pct,
            "speedup": speedup,
            "target_ms": effective_target_ms,
            "target_factor": effective_target_factor,
            "target_met": target_met,
            "target_remaining_ms": target_remaining_ms,
            "decision": decision,
            "reason": reason,
            "stopped": False,
            "plateau": plateau,
            "round": new_round,
            "max_rounds": args.max_rounds,
            "consecutive_discards": new_discards,
            "source": "gate",
            "cmd": cmd,
            "check": supplied_check,
            **measured,
            "ok": decision == "keep",
        }
        _append_records(ledger, [record])
    return record, EXIT_OK if decision == "keep" else EXIT_FAIL


def _format_rank_table(result: dict[str, Any], *, markdown: bool) -> str:
    rows = result["rows"]
    if not rows:
        return "MRSI rank: empty ledger"
    if markdown:
        lines = [
            "| Rank | Step | Median ms | Freq | Score | Share % | Wobble | OK | Source |",
            "| ---: | :--- | ---: | ---: | ---: | ---: | :---: | :---: | :--- |",
        ]
        for r in rows:
            lines.append(
                f"| {r['rank']} | `{r['step']}` | {r['median_ms']:.3f} | {r['frequency']} "
                f"| {r['score']:.3f} | {r['share_pct']:.1f}% | {'!' if r['wobble'] else ''} "
                f"| {'yes' if r['ok'] else 'no'} | `{r['source']}` |"
            )
        return "\n".join(lines)

    lines = [
        f"{'RANK':>4}  {'STEP':<28}  {'MED_MS':>9}  {'FREQ':>4}  {'SCORE':>10}  {'SHARE':>6}  {'FLAG':<4}  SOURCE"
    ]
    for r in rows:
        flag = ("!" if r["wobble"] else "") + ("ERR" if not r["ok"] else "")
        lines.append(
            f"{r['rank']:>4}  {r['step']:<28}  {r['median_ms']:>9.3f}  {r['frequency']:>4}  "
            f"{r['score']:>10.3f}  {r['share_pct']:>5.1f}%  {flag:<4}  {r['source']}"
        )
    return "\n".join(lines)


def _format_text(command: str, result: dict[str, Any]) -> str:
    if command == "measure":
        flag = "!" if result["wobble"] else ""
        status = "OK" if result["ok"] else "FAIL"
        hill = ""
        if result.get("target_ms") is not None:
            hill = f" target={result['target_ms']:.3f}ms ({'MET' if result.get('target_met') else 'open'})"
        return (
            f"{status}: {result['step']} median={result['median_ms']:.3f}ms "
            f"freq={result['frequency']} score={result['score']:.3f} "
            f"spread={result['spread_pct']:.1f}%{flag} exit={result['exit_code']}{hill}"
        )
    if command == "ingest":
        return f"OK: ingested {result['ingested']} step(s) into {result['ledger']}"
    if command == "rank":
        return _format_rank_table(result, markdown=result["format"] == "md")
    if command == "gate":
        if result.get("reason") == "max_rounds":
            plateau = " PLATEAU" if result.get("plateau") else ""
            return (
                f"STOP (max_rounds){plateau}: {result['step']} "
                f"round={result['round']}/{result['max_rounds']} "
                f"consecutive_discards={result['consecutive_discards']}"
            )
        tag = "KEEP" if result["decision"] == "keep" else "DISCARD"
        plateau = " PLATEAU" if result.get("plateau") else ""
        hill = ""
        if result.get("target_ms") is not None:
            hill = f" target={result['target_ms']:.3f}ms ({'MET' if result.get('target_met') else 'open'})"
        return (
            f"{tag} ({result['reason']}){plateau}: {result['step']} "
            f"{result['baseline_ms']:.3f}ms -> {result['candidate_ms']:.3f}ms "
            f"({result['gain_pct']:+.2f}%){hill}"
        )
    return json.dumps(result)


def build_parser() -> argparse.ArgumentParser:
    parser = _MrsiArgumentParser(
        description="MRSI (Measure -> Rank -> Split -> Improve) serialized timing and hill-climb CLI."
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_measure = sub.add_parser("measure", help="Run and time one step under an exclusive lock.")
    p_measure.add_argument("--ledger", required=True)
    p_measure.add_argument("--step", required=True)
    p_measure.add_argument("--freq", type=int, default=1)
    p_measure.add_argument("--repeat", type=int, default=1)
    p_measure.add_argument("--wobble-pct", type=float, default=DEFAULT_WOBBLE_PCT)
    p_measure.add_argument("--timeout", type=float, default=None)
    p_measure.add_argument("--check", default=None)
    p_measure.add_argument("--check-timeout", type=float, default=None)
    p_measure.add_argument("--cwd", default=None)
    p_measure.add_argument("--target", default=None)
    p_measure.add_argument("--target-ms", type=float, default=None)
    p_measure.add_argument("--target-factor", type=float, default=None)
    p_measure.add_argument("command", nargs=argparse.REMAINDER)

    p_ingest = sub.add_parser("ingest", help="Normalize kem-observe JSON into the MRSI ledger.")
    p_ingest.add_argument("--ledger", required=True)
    p_ingest.add_argument("--from", dest="source", required=True)

    p_rank = sub.add_parser("rank", help="Rank bottlenecks descending by median_ms * frequency.")
    p_rank.add_argument("--ledger", required=True)
    p_rank.add_argument("--top", type=int, default=None)
    p_rank.add_argument("--format", choices=("table", "md", "json"), default="table")
    p_rank.add_argument("--all", action="store_true")

    p_gate = sub.add_parser("gate", help="Keep candidate only if faster and non-regressing.")
    p_gate.add_argument("--ledger", required=True)
    p_gate.add_argument("--step", required=True)
    p_gate.add_argument("--freq", type=int, default=None)
    p_gate.add_argument("--repeat", type=int, default=1)
    p_gate.add_argument("--wobble-pct", type=float, default=DEFAULT_WOBBLE_PCT)
    p_gate.add_argument("--min-gain-pct", type=float, default=DEFAULT_MIN_GAIN_PCT)
    p_gate.add_argument("--patience", type=int, default=DEFAULT_PATIENCE)
    p_gate.add_argument("--max-rounds", type=int, default=DEFAULT_MAX_ROUNDS)
    p_gate.add_argument("--allow-wobble", action="store_true")
    p_gate.add_argument("--timeout", type=float, default=None)
    p_gate.add_argument("--check", default=None)
    p_gate.add_argument("--check-timeout", type=float, default=None)
    p_gate.add_argument("--cwd", default=None)
    p_gate.add_argument("--target-ms", type=float, default=None)
    p_gate.add_argument("--target-factor", type=float, default=None)
    p_gate.add_argument("command", nargs=argparse.REMAINDER)

    return parser


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    use_json, cleaned = _extract_global_json(raw_argv)
    parser = build_parser()
    try:
        args = parser.parse_args(cleaned)
        if args.subcommand == "rank" and args.format == "json":
            use_json = True
        handlers = {
            "measure": cmd_measure,
            "ingest": cmd_ingest,
            "rank": cmd_rank,
            "gate": cmd_gate,
        }
        result, exit_code = handlers[args.subcommand](args)
    except MrsiError as exc:
        if use_json:
            print(json.dumps({"ok": False, "error": exc.message}))
        else:
            print(f"error: {exc.message}", file=sys.stderr)
        return exc.exit_code

    if use_json:
        print(json.dumps(result, indent=2, allow_nan=False))
    else:
        print(_format_text(args.subcommand, result))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
