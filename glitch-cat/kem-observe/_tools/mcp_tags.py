"""Pure-stdlib MCP invocation classifier and aggregator over local trace spans."""

from __future__ import annotations

import datetime as dt
import json
import math
import posixpath
import re
import statistics
from typing import Any

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_DIRECT_TOOL_RE = re.compile(r"^(?:.*/)?mcp/([^/\s]+)/tools/([^/\s]+)$")
_DIRECT_SEARCH_RE = re.compile(r"^(?:.*/)?mcp/([^/\s]+)/search$")
_COMMAND_PREVIEW_RE = re.compile(r'"(?:command|cmd)"\s*:\s*"((?:\\.|[^"\\])*)(?:"|\\?$)')
_EXIT_CODE_TEXT_RE = re.compile(
    r'(?i)(?:"exitCode"\s*:\s*(-?\d+)|\bexit(?:ed(?:\s+with)?(?:\s+code)?|\s+code)\s*[:=]?\s*(-?\d+)\b)'
)
_TIMEOUT_TEXT_RE = re.compile(r"(?i)(?:request\s+timed\s+out|timed\s+out|unknown\s+outcome|mcpfs[^\n]*cancel)")

_SHELL_NAMES = {"sh", "bash", "dash", "zsh"}
_SEARCH_READERS = {"cat", "grep", "egrep", "fgrep", "rg", "head", "tail", "sed", "awk"}
_LIFECYCLE_ACTIONS = {"up", "down", "refresh", "list", "status", "doctor"}
_WRAPPER_VALUE_FLAGS = {"--timeout", "--mcpfs-bin", "--config", "--root", "--state"}
_SEARCH_VALUE_FLAGS = {"--limit", "--mcpfs-bin", "--config", "--root", "--state"}
_HELP_VALUE_FLAGS = {"--max-chars", "--mcpfs-bin", "--config", "--root", "--state"}
_LIFECYCLE_VALUE_FLAGS = {"--mcpfs-bin", "--config", "--root", "--state"}
_KIND_PRIORITY = {"call": 4, "search": 3, "help": 2, "lifecycle": 1}
_EPOCH_UTC = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
_MAX_SHELL_DEPTH = 4
_RECENT_TIMEOUT_LIMIT = 20


def _parse_iso(value: object) -> dt.datetime | None:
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


def _span_duration_ms(span: dict[str, Any]) -> int | None:
    raw = span.get("durationMs")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw):
        return max(0, int(raw))
    start = _parse_iso(span.get("startTime"))
    end = _parse_iso(span.get("endTime"))
    if start is not None and end is not None:
        return max(0, int((end - start).total_seconds() * 1000))
    return None


def _as_int(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _parse_json_obj(value: object) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("{"):
            try:
                parsed = json.loads(text)
            except (TypeError, ValueError):
                return None
            return parsed if isinstance(parsed, dict) else None
    return None


def _extract_command(span: dict[str, Any]) -> str | None:
    raw_input = span.get("inputPreview")
    parsed = _parse_json_obj(raw_input)
    if parsed is not None:
        for key in ("command", "cmd"):
            candidate = parsed.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate
        return None
    if isinstance(raw_input, str):
        text = raw_input.strip()
        if not text:
            return None
        if text.startswith("{"):
            match = _COMMAND_PREVIEW_RE.search(text)
            if not match:
                return None
            try:
                decoded = json.loads(f'"{match.group(1)}"')
            except ValueError:
                decoded = match.group(1)
            return decoded if isinstance(decoded, str) and decoded.strip() else None
        return text
    meta = span.get("metadata")
    if isinstance(meta, dict):
        for key in ("command", "cmd"):
            candidate = meta.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate
    return None


def _split_shell_segments(command: str) -> list[list[str]]:
    segments: list[list[str]] = []
    tokens: list[str] = []
    buf: list[str] = []
    in_token = False
    quote: str | None = None
    i = 0
    n = len(command)

    def flush_token() -> None:
        nonlocal in_token
        if in_token:
            tokens.append("".join(buf))
            buf.clear()
            in_token = False

    def flush_segment() -> None:
        flush_token()
        if tokens:
            segments.append(list(tokens))
            tokens.clear()

    while i < n:
        ch = command[i]
        if quote == "'":
            if ch == "'":
                quote = None
            else:
                buf.append(ch)
            i += 1
            continue
        if quote == '"':
            if ch == "\\":
                if i + 1 < n:
                    nxt = command[i + 1]
                    if nxt == "\n":
                        i += 2
                        continue
                    if nxt in {'"', "\\", "$", "`"}:
                        buf.append(nxt)
                        i += 2
                        continue
                buf.append(ch)
                i += 1
                continue
            if ch == '"':
                quote = None
            else:
                buf.append(ch)
            i += 1
            continue

        if ch == "\\":
            in_token = True
            if i + 1 < n:
                nxt = command[i + 1]
                if nxt == "\n":
                    i += 2
                    continue
                buf.append(nxt)
                i += 2
                continue
            i += 1
            continue
        if ch in {"'", '"'}:
            quote = ch
            in_token = True
            i += 1
            continue
        if ch == "\n" or ch == ";":
            flush_segment()
            i += 1
            continue
        if ch in {"&", "|"}:
            flush_segment()
            if i + 1 < n and command[i + 1] == ch:
                i += 2
            else:
                i += 1
            continue
        if ch.isspace():
            flush_token()
            i += 1
            continue
        buf.append(ch)
        in_token = True
        i += 1

    flush_segment()
    return segments


def _valid_segment_name(value: str) -> bool:
    return bool(value) and value not in {".", ".."} and "/" not in value


def _has_help_before_dd(args: list[str], value_flags: set[str] | None = None) -> bool:
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--":
            return False
        if value_flags and tok in value_flags:
            i += 2
            continue
        if tok in {"-h", "--help"}:
            return True
        i += 1
    return False


def _extract_shell_c_command(args: list[str]) -> str | None:
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--":
            return None
        if tok == "-o" and i + 1 < len(args):
            i += 2
            continue
        if tok.startswith("-") and not tok.startswith("--") and len(tok) > 1:
            flags = tok[1:]
            if "c" in flags:
                return args[i + 1] if i + 1 < len(args) else None
            if flags.endswith("o") and i + 1 < len(args):
                i += 2
                continue
            i += 1
            continue
        return None
    return None


def _strip_prefixes(tokens: list[str]) -> list[str]:
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if _ENV_ASSIGN_RE.match(tok):
            i += 1
            continue
        base = posixpath.basename(tok)
        if base == "env":
            i += 1
            while i < len(tokens):
                etok = tokens[i]
                if etok == "--":
                    i += 1
                    break
                if etok in {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"}:
                    i += 2
                    continue
                if etok.startswith("-") and etok != "-":
                    i += 1
                    continue
                if _ENV_ASSIGN_RE.match(etok):
                    i += 1
                    continue
                break
            continue
        if base == "exec":
            i += 1
            while i < len(tokens):
                xtok = tokens[i]
                if xtok == "--":
                    i += 1
                    break
                if xtok == "-a":
                    i += 2
                    continue
                if xtok in {"-c", "-l"}:
                    i += 1
                    continue
                break
            continue
        if base == "command":
            i += 1
            if i < len(tokens) and tokens[i] in {"-v", "-V"}:
                return []
            while i < len(tokens) and tokens[i] in {"-p", "--"}:
                stopped = tokens[i] == "--"
                i += 1
                if stopped:
                    break
            continue
        break
    return tokens[i:]


def _classify_wrapper(args: list[str]) -> dict[str, Any] | None:
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--json":
            i += 1
            continue
        if tok in _LIFECYCLE_VALUE_FLAGS:
            i += 2
            continue
        if any(tok.startswith(f"{flag}=") for flag in _LIFECYCLE_VALUE_FLAGS):
            i += 1
            continue
        break
    if i >= len(args):
        return None
    sub = args[i]
    rest = args[i + 1 :]

    if sub == "call":
        positionals: list[str] = []
        j = 0
        while j < len(rest):
            tok = rest[j]
            if tok == "--":
                break
            if tok in _WRAPPER_VALUE_FLAGS:
                j += 2
                continue
            if any(tok.startswith(f"{flag}=") for flag in _WRAPPER_VALUE_FLAGS):
                j += 1
                continue
            if tok.startswith("-"):
                j += 1
                continue
            positionals.append(tok)
            if len(positionals) == 2:
                break
            j += 1
        if len(positionals) < 2:
            return None
        group, tool = positionals[0], positionals[1]
        if not (_valid_segment_name(group) and _valid_segment_name(tool)):
            return None
        kind = "help" if _has_help_before_dd(rest, _WRAPPER_VALUE_FLAGS) else "call"
        return {"kind": kind, "group": group, "tool": tool, "action": None}

    if sub == "search":
        group: str | None = None
        j = 0
        while j < len(rest):
            tok = rest[j]
            if tok == "--":
                j += 1
                if j < len(rest):
                    group = rest[j]
                break
            if tok in _SEARCH_VALUE_FLAGS:
                j += 2
                continue
            if any(tok.startswith(f"{flag}=") for flag in _SEARCH_VALUE_FLAGS):
                j += 1
                continue
            if tok.startswith("-"):
                j += 1
                continue
            group = tok
            break
        if not group or not _valid_segment_name(group):
            return None
        return {"kind": "search", "group": group, "tool": None, "action": None}

    if sub == "help":
        positionals = []
        j = 0
        while j < len(rest):
            tok = rest[j]
            if tok == "--":
                break
            if tok in _HELP_VALUE_FLAGS:
                j += 2
                continue
            if any(tok.startswith(f"{flag}=") for flag in _HELP_VALUE_FLAGS):
                j += 1
                continue
            if tok.startswith("-"):
                j += 1
                continue
            positionals.append(tok)
            if len(positionals) == 2:
                break
            j += 1
        if not positionals:
            return None
        group = positionals[0]
        tool = positionals[1] if len(positionals) > 1 else None
        if not _valid_segment_name(group):
            return None
        if tool is not None and not _valid_segment_name(tool):
            return None
        return {"kind": "help", "group": group, "tool": tool, "action": None}

    if sub in _LIFECYCLE_ACTIONS:
        group = None
        if sub in {"up", "down", "refresh", "status"}:
            j = 0
            while j < len(rest):
                tok = rest[j]
                if tok == "--":
                    break
                if tok in _LIFECYCLE_VALUE_FLAGS:
                    j += 2
                    continue
                if any(tok.startswith(f"{flag}=") for flag in _LIFECYCLE_VALUE_FLAGS):
                    j += 1
                    continue
                if tok.startswith("-"):
                    j += 1
                    continue
                if _valid_segment_name(tok):
                    group = tok
                break
        return {"kind": "lifecycle", "group": group, "tool": None, "action": sub}

    return None


def _match_direct_search(token: str) -> str | None:
    if token.startswith(("http://", "https://")):
        return None
    normalized = token.replace("\\", "/")
    match = _DIRECT_SEARCH_RE.match(normalized)
    if not match:
        return None
    group = match.group(1)
    return group if _valid_segment_name(group) else None


def _match_direct_tool(token: str) -> tuple[str, str] | None:
    if token.startswith(("http://", "https://")):
        return None
    normalized = token.replace("\\", "/")
    match = _DIRECT_TOOL_RE.match(normalized)
    if not match:
        return None
    group, tool = match.group(1), match.group(2)
    if not (_valid_segment_name(group) and _valid_segment_name(tool)):
        return None
    return group, tool


def _classify_command(command: str, depth: int = 0) -> dict[str, Any] | None:
    if depth > _MAX_SHELL_DEPTH:
        return None
    best: dict[str, Any] | None = None
    best_prio = -1

    def consider(candidate: dict[str, Any] | None) -> None:
        nonlocal best, best_prio
        if candidate is None:
            return
        prio = _KIND_PRIORITY.get(str(candidate.get("kind") or ""), 0)
        if prio > best_prio:
            best = candidate
            best_prio = prio

    for raw_tokens in _split_shell_segments(command):
        tokens = _strip_prefixes(raw_tokens)
        if not tokens:
            continue
        head = tokens[0]
        args = tokens[1:]
        base = posixpath.basename(head.replace("\\", "/"))

        if base in _SHELL_NAMES:
            inner = _extract_shell_c_command(args)
            if inner:
                consider(_classify_command(inner, depth + 1))
            continue

        if base == "mcp-mounts":
            consider(_classify_wrapper(args))
            continue

        direct_tool = _match_direct_tool(head)
        if direct_tool is not None:
            group, tool = direct_tool
            kind = "help" if _has_help_before_dd(args) else "call"
            consider({"kind": kind, "group": group, "tool": tool, "action": None})
            continue

        direct_search = _match_direct_search(head)
        if direct_search is not None:
            consider({"kind": "search", "group": direct_search, "tool": None, "action": None})
            continue

        if base in _SEARCH_READERS:
            for arg in args:
                search_group = _match_direct_search(arg)
                if search_group is not None:
                    consider({"kind": "search", "group": search_group, "tool": None, "action": None})
                    break

    return best


def _extract_exit_code(span: dict[str, Any]) -> int | None:
    code = _as_int(span.get("exitCode"))
    if code is not None:
        return code
    meta = span.get("metadata")
    if isinstance(meta, dict):
        for key in ("exitCode", "exit_code", "returncode"):
            code = _as_int(meta.get(key))
            if code is not None:
                return code
    err = span.get("error")
    if isinstance(err, dict):
        for key in ("exitCode", "exit_code", "returncode"):
            code = _as_int(err.get(key))
            if code is not None:
                return code
    output = span.get("outputPreview")
    parsed = _parse_json_obj(output)
    if parsed is not None:
        for key in ("exitCode", "exit_code", "returncode"):
            code = _as_int(parsed.get(key))
            if code is not None:
                return code
    if isinstance(output, str):
        match = _EXIT_CODE_TEXT_RE.search(output)
        if match:
            raw_num = match.group(1) or match.group(2)
            try:
                return int(raw_num)
            except ValueError:
                return None
    return None


def _text_for_timeout_check(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        try:
            return json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            return str(value)
    return ""


def _detect_timeout(span: dict[str, Any], exit_code: int | None) -> bool:
    if exit_code == 124:
        return True
    meta = span.get("metadata")
    if isinstance(meta, dict):
        if meta.get("timedOut") is True or meta.get("timed_out") is True:
            return True
    for source in (span.get("error"), span.get("outputPreview")):
        text = _text_for_timeout_check(source)
        if text and _TIMEOUT_TEXT_RE.search(text):
            return True
    return False


def classify_span(span: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(span, dict):
        return None
    if str(span.get("kind") or "").strip().lower() != "tool":
        return None
    if str(span.get("toolName") or "").strip().lower() != "bash":
        return None
    command = _extract_command(span)
    if not command:
        return None
    classified = _classify_command(command)
    if classified is None:
        return None
    exit_code = _extract_exit_code(span)
    timed_out = _detect_timeout(span, exit_code)
    status = str(span.get("status") or "").strip().lower()
    is_error = (
        status == "error"
        or timed_out
        or bool(span.get("error"))
        or (exit_code is not None and exit_code != 0)
    )
    return {
        "kind": classified["kind"],
        "group": classified["group"],
        "tool": classified["tool"],
        "action": classified["action"],
        "timedOut": timed_out,
        "isError": is_error,
        "durationMs": _span_duration_ms(span),
        "exitCode": exit_code,
    }


def format_marker(tag: dict[str, Any]) -> str:
    prefix = "mcp-timeout" if tag.get("timedOut") else "mcp"
    group = tag.get("group")
    tool = tag.get("tool")
    kind = tag.get("kind") or "unknown"
    action = tag.get("action")
    if group and tool:
        return f"[{prefix}:{group}/{tool}]"
    if group:
        return f"[{prefix}:{group}:{kind}]"
    if action:
        return f"[{prefix}:{kind}:{action}]"
    return f"[{prefix}:{kind}]"


def _latency_summary(values: list[int]) -> dict[str, Any]:
    if not values:
        return {"p50": None, "max": None, "samples": 0}
    med = statistics.median(values)
    p50: int | float = int(med) if isinstance(med, float) and med.is_integer() else (round(med, 1) if isinstance(med, float) else med)
    return {"p50": p50, "max": max(values), "samples": len(values)}


def rollup_episode(spans: list[dict[str, Any]]) -> dict[str, Any]:
    calls = 0
    search = 0
    help_count = 0
    lifecycle = 0
    timeouts = 0
    groups: set[str] = set()
    total_duration = 0
    for span in spans:
        tag = classify_span(span)
        if tag is None:
            continue
        kind = tag["kind"]
        if kind == "call":
            calls += 1
        elif kind == "search":
            search += 1
        elif kind == "help":
            help_count += 1
        elif kind == "lifecycle":
            lifecycle += 1
        if tag["timedOut"]:
            timeouts += 1
        if isinstance(tag.get("group"), str) and tag["group"]:
            groups.add(tag["group"])
        if isinstance(tag.get("durationMs"), int):
            total_duration += tag["durationMs"]
    return {
        "calls": calls,
        "search": search,
        "help": help_count,
        "lifecycle": lifecycle,
        "timeouts": timeouts,
        "groups": sorted(groups),
        "totalDurationMs": total_duration,
    }


def aggregate_traces(
    traces: list[dict[str, Any]],
    *,
    group: str | None = None,
    since: str | None = None,
    harness: str | None = "all",
) -> dict[str, Any]:
    calls = 0
    search = 0
    help_count = 0
    lifecycle = 0
    timeouts = 0
    errors = 0
    total_duration = 0
    call_latencies: list[int] = []
    groups_acc: dict[str, dict[str, Any]] = {}
    recent_timeouts: list[dict[str, Any]] = []

    for trace in traces:
        tid = str(trace.get("traceId") or "")
        for span in trace.get("spans") or []:
            tag = classify_span(span)
            if tag is None:
                continue
            if group is not None and tag.get("group") != group:
                continue
            kind = tag["kind"]
            dur = tag.get("durationMs")
            gkey = tag["group"] if isinstance(tag.get("group"), str) and tag["group"] else "<none>"
            g_entry = groups_acc.setdefault(
                gkey,
                {
                    "calls": 0,
                    "search": 0,
                    "help": 0,
                    "lifecycle": 0,
                    "timeouts": 0,
                    "errors": 0,
                    "totalDurationMs": 0,
                    "_latencies": [],
                    "tools": {},
                },
            )
            if kind == "call":
                calls += 1
                g_entry["calls"] += 1
                if isinstance(dur, int):
                    call_latencies.append(dur)
                    g_entry["_latencies"].append(dur)
            elif kind == "search":
                search += 1
                g_entry["search"] += 1
            elif kind == "help":
                help_count += 1
                g_entry["help"] += 1
            elif kind == "lifecycle":
                lifecycle += 1
                g_entry["lifecycle"] += 1
            if tag["timedOut"]:
                timeouts += 1
                g_entry["timeouts"] += 1
                recent_timeouts.append(
                    {
                        "traceId": tid,
                        "spanId": span.get("spanId"),
                        "startTime": span.get("startTime"),
                        "kind": kind,
                        "group": tag.get("group"),
                        "tool": tag.get("tool"),
                        "action": tag.get("action"),
                        "durationMs": dur,
                        "exitCode": tag.get("exitCode"),
                        "error": span.get("error"),
                    }
                )
            if tag["isError"]:
                errors += 1
                g_entry["errors"] += 1
            if isinstance(dur, int):
                total_duration += dur
                g_entry["totalDurationMs"] += dur

            tool_name = tag.get("tool")
            if isinstance(tool_name, str) and tool_name:
                t_entry = g_entry["tools"].setdefault(
                    tool_name,
                    {
                        "calls": 0,
                        "help": 0,
                        "timeouts": 0,
                        "errors": 0,
                        "totalDurationMs": 0,
                        "_latencies": [],
                    },
                )
                if kind == "call":
                    t_entry["calls"] += 1
                    if isinstance(dur, int):
                        t_entry["_latencies"].append(dur)
                elif kind == "help":
                    t_entry["help"] += 1
                if tag["timedOut"]:
                    t_entry["timeouts"] += 1
                if tag["isError"]:
                    t_entry["errors"] += 1
                if isinstance(dur, int):
                    t_entry["totalDurationMs"] += dur

    groups_out: dict[str, dict[str, Any]] = {}
    for gkey in sorted(groups_acc):
        raw_g = groups_acc[gkey]
        g_lat = _latency_summary(raw_g["_latencies"])
        tools_out: dict[str, dict[str, Any]] = {}
        for tkey in sorted(raw_g["tools"]):
            raw_t = raw_g["tools"][tkey]
            t_lat = _latency_summary(raw_t["_latencies"])
            tools_out[tkey] = {
                "calls": raw_t["calls"],
                "help": raw_t["help"],
                "timeouts": raw_t["timeouts"],
                "errors": raw_t["errors"],
                "totalDurationMs": raw_t["totalDurationMs"],
                "p50LatencyMs": t_lat["p50"],
                "maxLatencyMs": t_lat["max"],
            }
        groups_out[gkey] = {
            "calls": raw_g["calls"],
            "search": raw_g["search"],
            "help": raw_g["help"],
            "lifecycle": raw_g["lifecycle"],
            "timeouts": raw_g["timeouts"],
            "errors": raw_g["errors"],
            "totalDurationMs": raw_g["totalDurationMs"],
            "p50LatencyMs": g_lat["p50"],
            "maxLatencyMs": g_lat["max"],
            "tools": tools_out,
        }

    recent_timeouts.sort(
        key=lambda item: (
            _parse_iso(item.get("startTime")) or _EPOCH_UTC,
            str(item.get("traceId") or ""),
            str(item.get("spanId") or ""),
        ),
        reverse=True,
    )
    total = calls + search + help_count + lifecycle
    return {
        "ok": True,
        "since": since,
        "group": group,
        "harness": harness,
        "tracesExamined": len(traces),
        "total": total,
        "calls": calls,
        "search": search,
        "help": help_count,
        "lifecycle": lifecycle,
        "timeouts": timeouts,
        "errors": errors,
        "totalDurationMs": total_duration,
        "latencyMs": _latency_summary(call_latencies),
        "groups": groups_out,
        "recentTimeouts": recent_timeouts[:_RECENT_TIMEOUT_LIMIT],
    }
