#!/usr/bin/env python3
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from config import (  # noqa: E402
    EXIT_OK,
    EXIT_USAGE,
    MountsError,
    resolve_paths,
)
from runtime import (  # noqa: E402
    DEFAULT_SEARCH_LIMIT,
    cmd_call,
    cmd_doctor,
    cmd_help,
    cmd_list,
    cmd_refresh,
    cmd_search,
    cmd_status,
    cmd_up,
    cmd_down,
)

USAGE = """\
usage: mcp-mounts [--json] <command> [options]

commands:
  list [--write-index]
  up <group> [--mcpfs-bin PATH]
  down <group> | --all
  status [group] [--reap]
  refresh <group> [--mcpfs-bin PATH]
  search <group> <query> [--tools] [--resources] [--skills] [--limit N]
  help <group> <tool> [--full] [--max-chars N]
  call <group> <tool> [--timeout S] [--] [tool-args...]
  doctor [--mcpfs-bin PATH]
"""


def _parse_int(value: str, flag: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise MountsError(f"{flag} expects an integer, got {value!r}", EXIT_USAGE) from exc
    if parsed <= 0:
        raise MountsError(f"{flag} must be a positive integer, got {parsed}", EXIT_USAGE)
    return parsed


def _parse_float(value: str, flag: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise MountsError(f"{flag} expects a positive number, got {value!r}", EXIT_USAGE) from exc
    if not math.isfinite(parsed) or parsed <= 0:
        raise MountsError(f"{flag} must be a finite positive number, got {value!r}", EXIT_USAGE)
    return parsed


def _emit_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2))


def _print_groups(groups: list[dict[str, Any]], *, detailed: bool = False) -> None:
    if not groups:
        print("(no groups configured)")
        return
    for item in groups:
        timeout_val = item["timeout"]
        if isinstance(timeout_val, float) and timeout_val.is_integer():
            timeout_str = f"{int(timeout_val)}s"
        elif timeout_val is not None:
            timeout_str = f"{timeout_val:g}s"
        else:
            timeout_str = "-"
        trust_str = item["trust"] or "-"
        if detailed:
            pid_str = f"pid={item['pid']}({'alive' if item['pidAlive'] else 'dead'})" if item["pid"] else "pid=-"
            mounted_at = item["mountedAt"] or "-"
            line = (
                f"{item['group']}\t{item['status']}\t{trust_str}\t{timeout_str}"
                f"\t{pid_str}\tservers={item['serverCount']}\tmountedAt={mounted_at}"
            )
            if item.get("reaped"):
                line += "\treaped=true"
            if item.get("reason"):
                line += f"\t({item['reason']})"
            print(line)
        else:
            desc = item["description"] or ""
            print(f"{item['group']}\t{item['status']}\t{trust_str}\t{timeout_str}\t{desc}")


def _take_opt_value(args: list[str], idx: int, flag: str) -> tuple[str, int]:
    arg = args[idx]
    if "=" in arg:
        return arg.split("=", 1)[1], idx + 1
    if idx + 1 >= len(args):
        raise MountsError(f"{flag} requires a value", EXIT_USAGE)
    return args[idx + 1], idx + 2


def _parse_call_args(rest: list[str], initial_json: bool) -> tuple[str, str, float | None, bool, list[str]]:
    json_mode = initial_json
    timeout: float | None = None
    positionals: list[str] = []
    tool_args: list[str] = []
    idx = 0
    while idx < len(rest):
        arg = rest[idx]
        if arg == "--":
            if len(positionals) < 2:
                raise MountsError("call requires <group> <tool>", EXIT_USAGE)
            tool_args = rest[idx + 1 :]
            break
        if len(positionals) < 2:
            if arg == "--json":
                json_mode = True
                idx += 1
                continue
            if arg == "--timeout" or arg.startswith("--timeout="):
                raw, idx = _take_opt_value(rest, idx, "--timeout")
                timeout = _parse_float(raw, "--timeout")
                continue
            if arg.startswith("-"):
                raise MountsError(f"unknown option for call: {arg}", EXIT_USAGE)
            positionals.append(arg)
            idx += 1
            continue
        if arg == "--json":
            json_mode = True
            idx += 1
            continue
        if arg == "--timeout" or arg.startswith("--timeout="):
            raw, idx = _take_opt_value(rest, idx, "--timeout")
            timeout = _parse_float(raw, "--timeout")
            continue
        tool_args = rest[idx:]
        break

    if len(positionals) != 2:
        raise MountsError("call requires <group> <tool>", EXIT_USAGE)
    return positionals[0], positionals[1], timeout, json_mode, tool_args


def _extract_leading_json(argv: list[str]) -> tuple[bool, list[str]]:
    json_mode = False
    remaining: list[str] = []
    for arg in argv:
        if arg == "--json" and not remaining:
            json_mode = True
        else:
            remaining.append(arg)
    return json_mode, remaining


def _extract_json_flag(rest: list[str]) -> tuple[bool, list[str]]:
    json_mode = False
    cleaned: list[str] = []
    after_sep = False
    for arg in rest:
        if not after_sep and arg == "--":
            after_sep = True
            cleaned.append(arg)
        elif not after_sep and arg == "--json":
            json_mode = True
        else:
            cleaned.append(arg)
    return json_mode, cleaned


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    json_mode = False
    try:
        lead_json, args = _extract_leading_json(raw)
        json_mode = lead_json
        if not args or args[0] in {"-h", "--help"}:
            print(USAGE, end="")
            return EXIT_OK

        command, rest = args[0], args[1:]
        paths = resolve_paths()

        if command == "call":
            group, tool, timeout, json_mode, tool_args = _parse_call_args(rest, json_mode)
            rc, payload = cmd_call(
                paths,
                group,
                tool,
                tool_args,
                timeout=timeout,
                json_mode=json_mode,
            )
            if json_mode:
                _emit_json(payload)
            else:
                if payload["stdout"]:
                    sys.stdout.write(payload["stdout"])
                if payload["stderr"]:
                    sys.stderr.write(payload["stderr"])
                if payload["warning"]:
                    sys.stderr.write(f"mcp-mounts: {payload['warning']}\n")
            return rc

        sub_json, rest = _extract_json_flag(rest)
        json_mode = json_mode or sub_json

        if command == "list":
            write_idx = False
            for arg in rest:
                if arg == "--write-index":
                    write_idx = True
                else:
                    raise MountsError(f"unknown option for list: {arg}", EXIT_USAGE)
            rc, payload = cmd_list(paths, write_index_flag=write_idx)
            if json_mode:
                _emit_json(payload)
            else:
                _print_groups(payload["groups"])
                if "indexPath" in payload:
                    print(f"wrote {payload['indexPath']}")
            return rc

        if command == "up":
            mcpfs_bin: str | None = None
            positionals: list[str] = []
            idx = 0
            while idx < len(rest):
                arg = rest[idx]
                if arg == "--mcpfs-bin" or arg.startswith("--mcpfs-bin="):
                    mcpfs_bin, idx = _take_opt_value(rest, idx, "--mcpfs-bin")
                elif arg.startswith("-"):
                    raise MountsError(f"unknown option for up: {arg}", EXIT_USAGE)
                else:
                    positionals.append(arg)
                    idx += 1
            if len(positionals) != 1:
                raise MountsError("up requires <group>", EXIT_USAGE)
            rc, payload = cmd_up(paths, positionals[0], mcpfs_bin_override=mcpfs_bin)
            if json_mode:
                _emit_json(payload)
            else:
                state_note = "already up" if payload.get("alreadyMounted") else "up"
                print(f"{payload['group']}\t{state_note}\t{payload['mountpoint']}\tpid={payload['pid']}")
            return rc

        if command == "down":
            all_groups = False
            positionals = []
            for arg in rest:
                if arg == "--all":
                    all_groups = True
                elif arg.startswith("-"):
                    raise MountsError(f"unknown option for down: {arg}", EXIT_USAGE)
                else:
                    positionals.append(arg)
            if (all_groups and positionals) or (not all_groups and len(positionals) != 1):
                raise MountsError("down requires either <group> or --all", EXIT_USAGE)
            rc, payload = cmd_down(paths, positionals[0] if positionals else None, all_groups=all_groups)
            if json_mode:
                _emit_json(payload)
            else:
                for item in payload["results"]:
                    state = "error" if item["errors"] else ("unmounted" if item["unmounted"] else "down")
                    print(f"{item['group']}\t{state}\t{item['mountpoint']}")
                    for err in item["errors"]:
                        print(f"mcp-mounts: {err}", file=sys.stderr)
            return rc

        if command == "status":
            reap = False
            positionals = []
            for arg in rest:
                if arg == "--reap":
                    reap = True
                elif arg.startswith("-"):
                    raise MountsError(f"unknown option for status: {arg}", EXIT_USAGE)
                else:
                    positionals.append(arg)
            if len(positionals) > 1:
                raise MountsError("status accepts at most one [group]", EXIT_USAGE)
            rc, payload = cmd_status(paths, positionals[0] if positionals else None, reap=reap)
            if json_mode:
                _emit_json(payload)
            else:
                _print_groups(payload["groups"], detailed=True)
            return rc

        if command == "refresh":
            mcpfs_bin = None
            positionals = []
            idx = 0
            while idx < len(rest):
                arg = rest[idx]
                if arg == "--mcpfs-bin" or arg.startswith("--mcpfs-bin="):
                    mcpfs_bin, idx = _take_opt_value(rest, idx, "--mcpfs-bin")
                elif arg.startswith("-"):
                    raise MountsError(f"unknown option for refresh: {arg}", EXIT_USAGE)
                else:
                    positionals.append(arg)
                    idx += 1
            if len(positionals) != 1:
                raise MountsError("refresh requires <group>", EXIT_USAGE)
            rc, payload = cmd_refresh(paths, positionals[0], mcpfs_bin_override=mcpfs_bin)
            if json_mode:
                _emit_json(payload)
            else:
                up_info = payload["up"]
                print(f"{up_info['group']}\trefreshed\t{up_info['mountpoint']}\tpid={up_info['pid']}")
            return rc

        if command == "search":
            tools = False
            resources = False
            skills = False
            limit = DEFAULT_SEARCH_LIMIT
            positionals = []
            after_sep = False
            idx = 0
            while idx < len(rest):
                arg = rest[idx]
                if not after_sep and arg == "--":
                    after_sep = True
                    idx += 1
                    continue
                if not after_sep and arg == "--tools":
                    tools = True
                    idx += 1
                    continue
                if not after_sep and arg == "--resources":
                    resources = True
                    idx += 1
                    continue
                if not after_sep and arg == "--skills":
                    skills = True
                    idx += 1
                    continue
                if not after_sep and (arg == "--limit" or arg.startswith("--limit=")):
                    raw_limit, idx = _take_opt_value(rest, idx, "--limit")
                    limit = _parse_int(raw_limit, "--limit")
                    continue
                if not after_sep and arg.startswith("-"):
                    raise MountsError(f"unknown option for search: {arg}", EXIT_USAGE)
                positionals.append(arg)
                idx += 1
            if len(positionals) != 2:
                raise MountsError("search requires <group> <query>", EXIT_USAGE)
            rc, payload = cmd_search(
                paths,
                positionals[0],
                positionals[1],
                tools=tools,
                resources=resources,
                skills=skills,
                limit=limit,
            )
            if json_mode:
                _emit_json(payload)
            else:
                for row in payload["results"]:
                    if row["summary"]:
                        print(f"{row['path']} — {row['summary']}")
                    else:
                        print(row["path"])
            return rc

        if command == "help":
            full = False
            max_chars: int | None = None
            positionals = []
            idx = 0
            while idx < len(rest):
                arg = rest[idx]
                if arg == "--full":
                    full = True
                    idx += 1
                elif arg == "--max-chars" or arg.startswith("--max-chars="):
                    raw_max, idx = _take_opt_value(rest, idx, "--max-chars")
                    max_chars = _parse_int(raw_max, "--max-chars")
                elif arg.startswith("-"):
                    raise MountsError(f"unknown option for help: {arg}", EXIT_USAGE)
                else:
                    positionals.append(arg)
                    idx += 1
            if len(positionals) != 2:
                raise MountsError("help requires <group> <tool>", EXIT_USAGE)
            rc, payload = cmd_help(
                paths,
                positionals[0],
                positionals[1],
                full=full,
                max_chars=max_chars,
            )
            if json_mode:
                _emit_json(payload)
            else:
                print(payload["help"])
            return rc

        if command == "doctor":
            mcpfs_bin = None
            idx = 0
            while idx < len(rest):
                arg = rest[idx]
                if arg == "--mcpfs-bin" or arg.startswith("--mcpfs-bin="):
                    mcpfs_bin, idx = _take_opt_value(rest, idx, "--mcpfs-bin")
                else:
                    raise MountsError(f"unknown option for doctor: {arg}", EXIT_USAGE)
            rc, payload = cmd_doctor(paths, mcpfs_bin_override=mcpfs_bin)
            if json_mode:
                _emit_json(payload)
            else:
                for check in payload["checks"]:
                    print(f"[{check['status']}] {check['name']}: {check['detail']}")
            return rc

        raise MountsError(f"unknown command: {command}\n{USAGE}", EXIT_USAGE)
    except MountsError as exc:
        if json_mode:
            _emit_json({"ok": False, "error": exc.message, "exitCode": exc.exit_code})
        else:
            print(f"mcp-mounts: {exc.message}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
