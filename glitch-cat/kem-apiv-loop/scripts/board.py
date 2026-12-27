"""Append-only stdlib shared board (.apiv/<slug>/board.jsonl) for kem-apiv-loop."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2

AGENT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
MENTION_RE = re.compile(r"(?<![A-Za-z0-9._-])@([a-zA-Z0-9][a-zA-Z0-9_-]*)")
SLICE_RE = re.compile(r"^\s*-\s*\[([ xX])\]\s+(.+)$")
LEAD_NAMES = frozenset({"lead", "coordinator", "conductor", "orchestrator"})
DEFAULT_READ_LIMIT = 20
DEFAULT_MAX_CHARS = 4000
PREVIEW_LEN = 140


class BoardError(Exception):
    def __init__(
        self,
        message: str,
        exit_code: int = EXIT_FAIL,
        payload: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code
        self.payload = payload


def normalize_agent(raw: str) -> str:
    cleaned = raw.strip().lstrip("@").lower()
    if not AGENT_RE.match(cleaned):
        raise BoardError(
            f"invalid agent name {raw!r}: use 1-32 chars [a-z0-9_-] starting with [a-z0-9]",
            exit_code=EXIT_USAGE,
        )
    return cleaned


def parse_mentions(text: str) -> list[str]:
    seen: set[str] = set()
    mentions: list[str] = []
    for match in MENTION_RE.finditer(text):
        token = match.group(1).lower()
        if AGENT_RE.match(token) and token not in seen:
            seen.add(token)
            mentions.append(token)
    return mentions


def _ensure_not_symlink(path: Path) -> None:
    if path.is_symlink():
        raise BoardError(f"board file must not be a symlink: {path}", exit_code=EXIT_FAIL)


def _open_nofollow(path: Path, flags: int, mode: int = 0o600):
    no_follow = getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags | no_follow, mode)
    except OSError as exc:
        raise BoardError(f"failed to open board file {path}: {exc}", exit_code=EXIT_FAIL) from exc
    return os.fdopen(fd, "a+" if (flags & os.O_RDWR) else "r", encoding="utf-8")


def _load_entries(handle, path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for lineno, line in enumerate(handle, start=1):
        raw = line.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise BoardError(f"corrupt JSONL in {path}:{lineno}: {exc}", exit_code=EXIT_FAIL) from exc
        if not isinstance(obj, dict) or not isinstance(obj.get("seq"), int):
            raise BoardError(f"invalid board entry in {path}:{lineno}", exit_code=EXIT_FAIL)
        entries.append(obj)
    return entries


def _preview(text: str, max_len: int = PREVIEW_LEN) -> str:
    compact = " ".join(text.split())
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 1] + "…"


def _agent_states(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_agent: dict[str, dict[str, Any]] = {}
    for entry in entries:
        agent = str(entry.get("agent", ""))
        if not agent:
            continue
        seq = int(entry.get("seq", 0))
        ts = str(entry.get("ts", ""))
        done = bool(entry.get("done", False))
        current = by_agent.get(agent)
        if current is None:
            by_agent[agent] = {
                "agent": agent,
                "last_seq": seq,
                "last_ts": ts,
                "done": done,
            }
        else:
            if seq >= current["last_seq"]:
                current["last_seq"] = seq
                current["last_ts"] = ts
            if done:
                current["done"] = True
    return [by_agent[name] for name in sorted(by_agent)]


def init_board(board_path: str | Path) -> dict[str, Any]:
    path = Path(board_path)
    _ensure_not_symlink(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _open_nofollow(path, os.O_RDWR | os.O_CREAT | os.O_APPEND) as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            handle.seek(0)
            entries = _load_entries(handle, path)
            head = max((entry["seq"] for entry in entries), default=0)
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return {"ok": True, "path": str(board_path), "head": head}


def atomic_post(
    board_path: str | Path,
    agent: str,
    text: str,
    force_done: bool = False,
    *,
    strict_agent: bool = False,
) -> dict[str, Any]:
    if strict_agent:
        clean_agent = normalize_agent(agent)
    else:
        clean_agent = agent.strip()
        if not clean_agent:
            raise BoardError("--from must be non-empty", exit_code=EXIT_USAGE)
    if not text or not text.strip():
        raise BoardError("--text must be non-empty", exit_code=EXIT_USAGE)
    clean_text = text.strip() if strict_agent else text
    path = Path(board_path)
    _ensure_not_symlink(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _open_nofollow(path, os.O_RDWR | os.O_CREAT | os.O_APPEND) as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            handle.seek(0)
            entries = _load_entries(handle, path)
            last_seq = max((entry["seq"] for entry in entries), default=0)
            record = {
                "seq": last_seq + 1,
                "ts": datetime.now(timezone.utc).isoformat(),
                "agent": clean_agent,
                "mentions": parse_mentions(clean_text),
                "done": True if force_done else ("[done]" in clean_text.lower()),
                "text": clean_text,
            }
            handle.seek(0, os.SEEK_END)
            handle.write(json.dumps(record) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
            return record
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def append_message(
    board_path: str | Path,
    sender: str,
    text: str,
    force_done: bool = False,
) -> dict[str, Any]:
    return atomic_post(board_path, sender, text, force_done=force_done, strict_agent=True)


def read_entries(board_path: str | Path) -> list[dict[str, Any]]:
    path = Path(board_path)
    _ensure_not_symlink(path)
    if not path.is_file():
        raise BoardError(
            f"board file not found: {board_path} (run 'board.py init {board_path}')",
            exit_code=EXIT_USAGE,
        )
    with _open_nofollow(path, os.O_RDONLY) as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
        try:
            return _load_entries(handle, path)
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def read_board(
    board_path: str | Path,
    *,
    since: int = 0,
    limit: int = DEFAULT_READ_LIMIT,
    mentions: str | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    show_all: bool = False,
) -> dict[str, Any]:
    if since < 0:
        raise BoardError("--since must be >= 0", exit_code=EXIT_USAGE)
    if limit < 0:
        raise BoardError("--limit must be >= 0", exit_code=EXIT_USAGE)
    if max_chars < 1:
        raise BoardError("--max-chars must be >= 1", exit_code=EXIT_USAGE)

    entries = read_entries(board_path)
    head = max((entry["seq"] for entry in entries), default=0)
    filtered = [entry for entry in entries if entry["seq"] > since]
    if mentions is not None:
        target = normalize_agent(mentions)
        filtered = [
            entry
            for entry in filtered
            if target in entry.get("mentions", []) or "all" in entry.get("mentions", [])
        ]

    matched = len(filtered)
    truncated = False
    if not show_all and limit > 0 and len(filtered) > limit:
        filtered = filtered[-limit:] if since == 0 else filtered[:limit]
        truncated = True

    lines = [f"#{entry['seq']} @{entry['agent']}: {entry['text']}" for entry in filtered]
    kept_entries: list[dict[str, Any]] = []
    used = 0
    budget = max(1, max_chars - 1) if max_chars >= 2 else max_chars
    footer_reserve = 64 if budget > 120 else 0
    for entry, line in zip(filtered, lines):
        add_len = len(line) + (1 if kept_entries else 0)
        if kept_entries and used + add_len + footer_reserve > budget:
            truncated = True
            break
        if not kept_entries and len(line) > budget:
            prefix = f"#{entry['seq']} @{entry['agent']}: "
            avail = max(1, budget - len(prefix))
            kept_text = _preview(entry["text"], avail) if budget > len(prefix) else entry["text"][:1]
            kept_entries.append({**entry, "text": kept_text})
            truncated = True
            break
        kept_entries.append(entry)
        used += add_len

    return {
        "ok": True,
        "head": head,
        "total": len(entries),
        "matched": matched,
        "truncated": truncated,
        "path": str(board_path),
        "messages": kept_entries,
    }


def board_status(board_path: str | Path) -> dict[str, Any]:
    entries = read_entries(board_path)
    head = max((entry["seq"] for entry in entries), default=0)
    agents = _agent_states(entries)
    last_seq_by_agent = {info["agent"].lower(): info["last_seq"] for info in agents}
    known_agents = set(last_seq_by_agent)

    unanswered: dict[str, int] = {name: 0 for name in known_agents}
    for entry in entries:
        sender = str(entry["agent"]).lower()
        seq = int(entry["seq"])
        targets = set(str(m).lower() for m in entry.get("mentions", []))
        if "all" in targets:
            targets.discard("all")
            targets.update(known_agents - {sender})
        for target in targets:
            if target == sender:
                continue
            if last_seq_by_agent.get(target, 0) < seq:
                unanswered[target] = unanswered.get(target, 0) + 1

    for info in agents:
        info["unanswered_mentions"] = unanswered.get(info["agent"].lower(), 0)
    unanswered_total = sum(unanswered.values())
    waiting_on = sorted(target for target, count in unanswered.items() if count > 0)

    return {
        "ok": True,
        "path": str(board_path),
        "head": head,
        "total": len(entries),
        "agents": agents,
        "unanswered_total": unanswered_total,
        "waiting_on": waiting_on,
    }


def _find_cycles(edges: dict[str, set[str]]) -> list[list[str]]:
    cycles: list[list[str]] = []
    seen_keys: set[tuple[str, ...]] = set()
    for start in sorted(edges):
        stack: list[tuple[str, list[str]]] = [(start, [start])]
        while stack:
            node, path = stack.pop()
            for nxt in sorted(edges.get(node, ())):
                if nxt == start and len(path) >= 2:
                    cyc = path + [start]
                    rotations = [tuple(path[i:] + path[:i]) for i in range(len(path))]
                    key = min(rotations)
                    if key not in seen_keys:
                        seen_keys.add(key)
                        cycles.append(cyc)
                elif nxt not in path:
                    stack.append((nxt, path + [nxt]))
    return cycles


def detect_stall(
    board_path: str | Path,
    context: dict[str, Any] | list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    entries = read_entries(board_path)
    head = max((entry["seq"] for entry in entries), default=0)
    agents = _agent_states(entries)
    last_seq_by_agent = {info["agent"].lower(): info["last_seq"] for info in agents}
    known_agents = set(last_seq_by_agent)

    state: dict[str, Any] | None = context if isinstance(context, dict) else None
    if state is not None:
        slices = [item for item in state.get("slices", []) if isinstance(item, dict)]
        for item in slices:
            if item.get("owner"):
                owner = str(item["owner"]).strip().lstrip("@").lower()
                if AGENT_RE.match(owner):
                    known_agents.add(owner)
        open_slices = [item for item in slices if item.get("status") != "done"]
    else:
        slices = context if isinstance(context, list) else []
        open_slices = [item for item in slices if isinstance(item, dict) and not item.get("done")]

    findings: list[dict[str, Any]] = []
    if state is not None:
        cap_slices = [
            item.get("id")
            for item in slices
            if item.get("repairCapReached") and item.get("status") != "done"
        ]
        if state.get("repairCapReached") or cap_slices:
            findings.append(
                {
                    "kind": "repair_cap",
                    "target": "lead",
                    "slices": cap_slices,
                    "detail": (
                        f"repair cap reached (slices={cap_slices or 'run'}); "
                        "stop patching and reopen align"
                    ),
                }
            )

    if not entries:
        return {
            "ok": True,
            "path": str(board_path),
            "head": 0,
            "stalled": bool(findings),
            "dormant": not findings and not open_slices,
            "reason": "repair_cap" if findings else "empty_board",
            "findings": findings,
        }

    latest = entries[-1]
    latest_agent = str(latest["agent"]).lower()
    latest_is_final_done = (
        latest_agent in LEAD_NAMES
        and bool(latest.get("done", False))
        and not latest.get("mentions")
    )
    if latest_is_final_done and not findings:
        return {
            "ok": True,
            "path": str(board_path),
            "head": head,
            "stalled": False,
            "dormant": True,
            "reason": "lead_done",
            "findings": [],
        }

    lead_last = max((last_seq_by_agent.get(name, 0) for name in LEAD_NAMES), default=0)
    earliest_unanswered: dict[str, dict[str, Any]] = {}
    last_outgoing: dict[str, set[str]] = {}
    for entry in entries:
        sender = str(entry["agent"]).lower()
        seq = int(entry["seq"])
        targets = set(str(m).lower() for m in entry.get("mentions", []))
        if "all" in targets:
            targets.discard("all")
            targets.update(known_agents - {sender})
        targets.discard(sender)
        if bool(entry.get("done", False)):
            last_outgoing.pop(sender, None)
        elif targets:
            last_outgoing[sender] = set(targets)
        for target in sorted(targets):
            if last_seq_by_agent.get(target, 0) < seq and target not in earliest_unanswered:
                earliest_unanswered[target] = {
                    "kind": "unanswered_mention",
                    "target": target,
                    "from": sender,
                    "seq": seq,
                    "detail": (
                        f"@{target} unanswered since #{seq} from @{sender}: "
                        f"{_preview(str(entry.get('text', '')))}"
                    ),
                }

    for cycle in _find_cycles(last_outgoing):
        findings.append(
            {
                "kind": "circular_wait",
                "target": "lead",
                "cycle": cycle,
                "detail": "circular wait: " + " -> ".join(f"@{name}" for name in cycle),
            }
        )

    for target in sorted(earliest_unanswered):
        findings.append(earliest_unanswered[target])

    for entry in entries:
        sender = str(entry["agent"]).lower()
        seq = int(entry["seq"])
        if sender not in LEAD_NAMES and bool(entry.get("done", False)) and not entry.get("mentions"):
            if lead_last < seq:
                findings.append(
                    {
                        "kind": "unaddressed_result",
                        "target": "lead",
                        "from": sender,
                        "seq": seq,
                        "detail": f"#{seq} from @{sender} marked [done] with no @mention and unread by @lead",
                    }
                )

    if not findings and open_slices:
        findings.append(
            {
                "kind": "idle_unfinished",
                "target": "lead",
                "detail": f"no unanswered mentions at head #{head}, but {len(open_slices)} slice(s) remain open",
            }
        )

    dormant = not findings and not open_slices
    reason = findings[0]["kind"] if findings else ("no_open_slices" if dormant else "healthy")
    return {
        "ok": True,
        "path": str(board_path),
        "head": head,
        "stalled": bool(findings),
        "dormant": dormant,
        "reason": reason,
        "findings": findings,
    }


def board_summary_line(
    board_path: str | Path,
    context: dict[str, Any] | list[dict[str, Any]] | None = None,
) -> str | None:
    path = Path(board_path)
    if path.is_symlink() or not path.is_file():
        return None
    try:
        status = board_status(path)
        stall = detect_stall(path, context)
    except BoardError:
        return "board: unreadable"
    unanswered = int(status.get("unanswered_total", 0))
    tag = "dormant" if stall["dormant"] else ("stalled" if stall["stalled"] else "active")
    return f"board: head={status['head']} agents={len(status['agents'])} unanswered={unanswered} ({tag})"


def format_read_text(result: dict[str, Any]) -> str:
    lines = [f"#{entry['seq']} @{entry['agent']}: {entry['text']}" for entry in result["messages"]]
    if not lines:
        lines.append(f"(no messages; head={result['head']})")
    if result["truncated"]:
        lines.append(
            f"...[truncated; head={result['head']} total={result['total']} file={result['path']}]"
        )
    return "\n".join(lines)


def format_status_text(result: dict[str, Any]) -> str:
    lines = [f"head: {result['head']} total: {result['total']}"]
    for info in result["agents"]:
        state = "done" if info["done"] else "active"
        extra = f" unanswered={info['unanswered_mentions']}" if info["unanswered_mentions"] else ""
        lines.append(f"@{info['agent']} last_seq={info['last_seq']} last_ts={info['last_ts']} {state}{extra}")
    if result.get("waiting_on"):
        lines.append("waiting_on: " + ", ".join(f"@{name}" for name in result["waiting_on"]))
    return "\n".join(lines)


def format_stall_text(result: dict[str, Any]) -> str:
    if result["dormant"]:
        return f"DORMANT (head={result['head']}): {result['reason']}"
    if not result["stalled"]:
        return f"OK (head={result['head']}): no stall detected"
    lines = [f"STALLED (head={result['head']}, findings={len(result['findings'])}):"]
    for item in result["findings"]:
        lines.append(f"- [{item['kind']}] -> @{item['target']}: {item['detail']}")
    return "\n".join(lines)


def cmd_init(args: argparse.Namespace) -> int:
    print(json.dumps(init_board(args.board)))
    return EXIT_OK


def cmd_post(args: argparse.Namespace) -> int:
    record = atomic_post(args.board, args.sender, args.text)
    print(json.dumps(record))
    return EXIT_OK


def cmd_done(args: argparse.Namespace) -> int:
    text = f"[done] {args.summary}".strip()
    record = atomic_post(args.board, args.sender, text, force_done=True)
    print(json.dumps(record))
    return EXIT_OK


def cmd_read(args: argparse.Namespace) -> int:
    result = read_board(
        args.board,
        since=args.since,
        limit=args.limit,
        mentions=args.mentions,
        max_chars=args.max_chars,
        show_all=args.show_all,
    )
    if args.json:
        print(json.dumps(result))
    else:
        for entry in result["messages"]:
            print(f"#{entry['seq']} @{entry['agent']}: {entry['text']}")
        if result["truncated"]:
            print(
                f"...[truncated; head={result['head']} total={result['total']} file={result['path']}]"
            )
    return EXIT_OK


def cmd_status(args: argparse.Namespace) -> int:
    result = board_status(args.board)
    if args.json:
        print(json.dumps(result))
    else:
        print(format_status_text(result))
    return EXIT_OK


def cmd_stall(args: argparse.Namespace) -> int:
    if args.plan and not Path(args.plan).is_file():
        print(f"error: plan file not found: {args.plan}", file=sys.stderr)
        return EXIT_USAGE
    slices = parse_plan_slices(args.plan) if args.plan else None
    result = detect_stall(args.board, slices)
    if args.json:
        print(json.dumps(result))
    else:
        print(format_stall_text(result))
    return EXIT_FAIL if result["stalled"] else EXIT_OK


def parse_plan_slices(plan_path: str | None) -> list[dict]:
    if not plan_path:
        return []
    path = Path(plan_path)
    if not path.is_file():
        return []
    in_slices = False
    slices: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            in_slices = stripped.lower() == "## slices"
            continue
        if in_slices:
            match = SLICE_RE.match(line)
            if match:
                slices.append(
                    {
                        "done": match.group(1).lower() == "x",
                        "text": match.group(2).strip(),
                    }
                )
    return slices


def read_snapshot(board_path: str) -> tuple[int, list[dict], list[dict]]:
    entries = read_entries(board_path)
    head = max((entry["seq"] for entry in entries), default=0)
    agents = _agent_states(entries)
    return head, entries, agents


def format_watch_frame(
    board_path: str,
    head: int,
    entries: list[dict],
    agents: list[dict],
    slices: list[dict],
    limit: int,
) -> str:
    lines: list[str] = [f"board: {board_path}  head: {head}  total: {len(entries)}"]
    if agents:
        summary = "  ".join(
            f"@{info['agent']}[{'done' if info['done'] else 'active'}:{info['last_seq']}]"
            for info in agents
        )
        lines.append(f"agents: {summary}")
    else:
        lines.append("agents: (none)")
    if slices:
        done_count = sum(1 for item in slices if item["done"])
        lines.append(f"slices: {done_count}/{len(slices)} done")
        for item in slices:
            mark = "x" if item["done"] else " "
            lines.append(f"  [{mark}] {item['text']}")
    lines.append("messages:")
    recent = entries[-limit:] if limit > 0 else entries
    if recent:
        for entry in recent:
            lines.append(f"  #{entry['seq']} @{entry['agent']}: {entry['text']}")
    else:
        lines.append("  (none)")
    return "\n".join(lines)


def stat_sig(path: str | None) -> tuple[int, int] | None:
    if not path:
        return None
    target = Path(path)
    if not target.is_file():
        return None
    st = target.stat()
    return (st.st_mtime_ns, st.st_size)


def cmd_watch(args: argparse.Namespace) -> int:
    board = Path(args.board)
    _ensure_not_symlink(board)
    if not board.is_file():
        print(f"error: board file not found: {args.board}", file=sys.stderr)
        return EXIT_USAGE
    if args.plan and not Path(args.plan).is_file():
        print(f"error: plan file not found: {args.plan}", file=sys.stderr)
        return EXIT_USAGE
    interval = max(0.1, float(args.interval))
    last_sig = None
    try:
        while True:
            sig = (stat_sig(args.board), stat_sig(args.plan))
            if sig != last_sig:
                head, entries, agents = read_snapshot(args.board)
                slices = parse_plan_slices(args.plan)
                frame = format_watch_frame(
                    args.board, head, entries, agents, slices, args.limit
                )
                if not args.once:
                    sys.stdout.write("\033[2J\033[H")
                sys.stdout.write(frame + "\n")
                sys.stdout.flush()
                last_sig = sig
            if args.once:
                return EXIT_OK
            time.sleep(interval)
    except KeyboardInterrupt:
        return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="board.py")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_p = subparsers.add_parser("init")
    init_p.add_argument("board")
    init_p.add_argument("--json", action="store_true")
    init_p.set_defaults(func=cmd_init)

    post_p = subparsers.add_parser("post")
    post_p.add_argument("board")
    post_p.add_argument("--from", dest="sender", required=True)
    post_p.add_argument("--text", required=True)
    post_p.add_argument("--json", action="store_true")
    post_p.set_defaults(func=cmd_post)

    done_p = subparsers.add_parser("done")
    done_p.add_argument("board")
    done_p.add_argument("--from", dest="sender", default="lead")
    done_p.add_argument("--summary", default="")
    done_p.add_argument("--json", action="store_true")
    done_p.set_defaults(func=cmd_done)

    read_p = subparsers.add_parser("read")
    read_p.add_argument("board")
    read_p.add_argument("--since", type=int, default=0)
    read_p.add_argument("--limit", type=int, default=DEFAULT_READ_LIMIT)
    read_p.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    read_p.add_argument("--all", dest="show_all", action="store_true")
    read_p.add_argument("--mentions", default=None)
    read_p.add_argument("--json", action="store_true")
    read_p.set_defaults(func=cmd_read)

    status_p = subparsers.add_parser("status")
    status_p.add_argument("board")
    status_p.add_argument("--json", action="store_true")
    status_p.set_defaults(func=cmd_status)

    stall_p = subparsers.add_parser("stall")
    stall_p.add_argument("board")
    stall_p.add_argument("--plan", default=None)
    stall_p.add_argument("--json", action="store_true")
    stall_p.set_defaults(func=cmd_stall)

    watch_p = subparsers.add_parser("watch")
    watch_p.add_argument("board")
    watch_p.add_argument("--plan", default=None)
    watch_p.add_argument("--interval", type=float, default=1.0)
    watch_p.add_argument("--limit", type=int, default=20)
    watch_p.add_argument("--once", action="store_true")
    watch_p.set_defaults(func=cmd_watch)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except BoardError as exc:
        print(f"error: {exc.message}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
