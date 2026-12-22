import argparse
import fcntl
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

MENTION_RE = re.compile(r"@([a-zA-Z0-9][a-zA-Z0-9_-]*)")


def parse_mentions(text: str) -> list[str]:
    seen: set[str] = set()
    mentions: list[str] = []
    for match in MENTION_RE.finditer(text):
        token = match.group(1).lower()
        if token not in seen:
            seen.add(token)
            mentions.append(token)
    return mentions


def load_entries(handle) -> list[dict]:
    entries: list[dict] = []
    for line in handle:
        raw = line.strip()
        if not raw:
            continue
        entries.append(json.loads(raw))
    return entries


def cmd_init(args: argparse.Namespace) -> int:
    path = Path(args.board)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", encoding="utf-8"):
        pass
    print(json.dumps({"ok": True, "path": args.board}))
    return 0


def atomic_post(board_path: str, agent: str, text: str, force_done: bool = False) -> dict:
    path = Path(board_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            handle.seek(0)
            last_seq = 0
            for line in handle:
                raw = line.strip()
                if not raw:
                    continue
                entry = json.loads(raw)
                seq = entry.get("seq", 0)
                if seq > last_seq:
                    last_seq = seq
            record = {
                "seq": last_seq + 1,
                "ts": datetime.now(timezone.utc).isoformat(),
                "agent": agent,
                "mentions": parse_mentions(text),
                "done": True if force_done else ("[done]" in text.lower()),
                "text": text,
            }
            handle.seek(0, os.SEEK_END)
            handle.write(json.dumps(record) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
            return record
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def cmd_post(args: argparse.Namespace) -> int:
    record = atomic_post(args.board, args.sender, args.text)
    print(json.dumps(record))
    return 0


def cmd_done(args: argparse.Namespace) -> int:
    text = f"[done] {args.summary}".strip()
    record = atomic_post(args.board, args.sender, text, force_done=True)
    print(json.dumps(record))
    return 0


def cmd_read(args: argparse.Namespace) -> int:
    path = Path(args.board)
    if not path.is_file():
        print(f"error: board file not found: {args.board}", file=sys.stderr)
        return 2
    with open(path, "r", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
        try:
            entries = load_entries(handle)
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    head = max((entry.get("seq", 0) for entry in entries), default=0)
    messages = [entry for entry in entries if entry.get("seq", 0) > args.since]
    if args.mentions is not None:
        target = args.mentions.lower()
        messages = [
            entry
            for entry in messages
            if target in entry.get("mentions", []) or "all" in entry.get("mentions", [])
        ]
    if args.limit > 0:
        messages = messages[: args.limit]
    if args.json:
        print(json.dumps({"head": head, "messages": messages}))
    else:
        for entry in messages:
            print(f"#{entry['seq']} @{entry['agent']}: {entry['text']}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    path = Path(args.board)
    if not path.is_file():
        print(f"error: board file not found: {args.board}", file=sys.stderr)
        return 2
    with open(path, "r", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
        try:
            entries = load_entries(handle)
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    head = max((entry.get("seq", 0) for entry in entries), default=0)
    total = len(entries)
    by_agent: dict[str, dict] = {}
    for entry in entries:
        agent = entry["agent"]
        seq = entry.get("seq", 0)
        ts = entry.get("ts", "")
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
    agents = [by_agent[name] for name in sorted(by_agent)]
    if args.json:
        print(json.dumps({"head": head, "total": total, "agents": agents}))
    else:
        print(f"head: {head} total: {total}")
        for info in agents:
            state = "done" if info["done"] else "active"
            print(f"@{info['agent']} last_seq={info['last_seq']} last_ts={info['last_ts']} {state}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="board.py")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_p = subparsers.add_parser("init")
    init_p.add_argument("board")
    init_p.set_defaults(func=cmd_init)

    post_p = subparsers.add_parser("post")
    post_p.add_argument("board")
    post_p.add_argument("--from", dest="sender", required=True)
    post_p.add_argument("--text", required=True)
    post_p.set_defaults(func=cmd_post)

    done_p = subparsers.add_parser("done")
    done_p.add_argument("board")
    done_p.add_argument("--from", dest="sender", default="coordinator")
    done_p.add_argument("--summary", default="")
    done_p.set_defaults(func=cmd_done)

    read_p = subparsers.add_parser("read")
    read_p.add_argument("board")
    read_p.add_argument("--since", type=int, default=0)
    read_p.add_argument("--limit", type=int, default=0)
    read_p.add_argument("--mentions", default=None)
    read_p.add_argument("--json", action="store_true")
    read_p.set_defaults(func=cmd_read)

    status_p = subparsers.add_parser("status")
    status_p.add_argument("board")
    status_p.add_argument("--json", action="store_true")
    status_p.set_defaults(func=cmd_status)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
