#!/usr/bin/env python3
"""skill_usage.py — the "did it fire?" counter for kem mode.

Two independent numbers, one report:

  skills               how many times each OpenCode skill was activated, read
                       from the live session database: ``session_part`` rows
                       whose ``data`` is a tool call named ``skill``, keyed by
                       ``state.input.id``, with the last activation date.
  kem-mode injections  how many ``[kem mode]`` preambles the kem-mode plugin
                       appended to the injections jsonl, with the last date.

A skill activation is counted whether or not its tool call completed: the
state status is deliberately not part of the predicate, so a failed load still
shows up as an attempt.

The database is opened read-only (``file:...?mode=ro``). This report never
writes and never takes a write lock. A missing database or a missing log is a
clean "0 / not found", never a crash. Rows whose JSON does not parse are
skipped. ``time_created`` is epoch milliseconds.

Usage:
    skill_usage.py [--db PATH] [--log PATH] [--skill ID] [--harness NAME]
                   [--since YYYY-MM-DD] [--json] [--expect SKILL]
                   [--expect-injection]

Exit codes: 0 = report produced, 1 = an --expect gate found zero, 2 = usage
error.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

DEFAULT_DB = Path("~/.local/share/opencode/opencode.db")
DEFAULT_LOG = Path("~/.local/share/kem-mode/injections.jsonl")

# The report exists for this skill; always show it, even at zero, so "it has
# still never fired" is a visible row instead of an absent one.
WATCHED_SKILLS = ("kem-mode",)

NEVER = "never"

SKILL_NAME = "skill"


def as_day_from_ms(value: object) -> date | None:
    """Epoch milliseconds -> calendar day (local), or None if unusable."""
    try:
        millis = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    try:
        return datetime.fromtimestamp(millis / 1000.0).date()
    except (OverflowError, OSError, ValueError):
        return None


def as_day(value: object) -> date | None:
    """A log timestamp -> calendar day.

    Accepts an ISO-8601 string (``Z`` allowed) or a bare epoch number in
    seconds or milliseconds. Anything else is unusable and yields None.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        magnitude = abs(float(value))
        # 1e11 seconds is the year 5138; anything bigger is milliseconds.
        return as_day_from_ms(value if magnitude >= 1e11 else float(value) * 1000.0)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp.date()


def days_text(day: date | None) -> str:
    return day.isoformat() if day else NEVER


def open_read_only(path: Path) -> sqlite3.Connection:
    """Open the live database without any chance of writing to it."""
    absolute = path.expanduser().resolve()
    uri = "file:" + quote(str(absolute), safe="/:") + "?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=2.0)


def read_skill_census(
    db_path: Path, since: date | None
) -> tuple[dict[str, dict], bool, str | None]:
    """Return (census, db_found, error). The census maps id -> count/last day."""
    census: dict[str, dict] = {}
    db_path = db_path.expanduser()
    if not db_path.is_file():
        return census, False, None

    try:
        connection = open_read_only(db_path)
    except sqlite3.Error as exc:
        return census, True, f"cannot open ({exc})"

    try:
        rows = connection.execute(
            "SELECT data, time_created FROM session_part WHERE type = 'tool'"
        )
        for row in rows:
            raw, created = row[0], row[1]
            if isinstance(raw, (bytes, bytearray)):
                try:
                    raw = raw.decode("utf-8")
                except UnicodeDecodeError:
                    continue
            if not isinstance(raw, str):
                continue
            try:
                payload = json.loads(raw)
            except (ValueError, TypeError):
                continue
            if not isinstance(payload, dict) or payload.get("name") != SKILL_NAME:
                continue
            state = payload.get("state")
            tool_input = state.get("input") if isinstance(state, dict) else None
            skill_id = tool_input.get("id") if isinstance(tool_input, dict) else None
            if not isinstance(skill_id, str) or not skill_id.strip():
                continue

            day = as_day_from_ms(created)

            # The row proves the skill exists, so it stays in the census even
            # when the range filter leaves it at zero: "0 in this window" is
            # information, an absent row is not.
            entry = census.setdefault(skill_id, {"count": 0, "last": None})
            if since is not None and (day is None or day < since):
                continue
            entry["count"] += 1
            if day is not None and (entry["last"] is None or day > entry["last"]):
                entry["last"] = day
    except sqlite3.Error as exc:
        return census, True, f"cannot read ({exc})"
    finally:
        connection.close()

    return census, True, None


def read_injections(
    log_path: Path, since: date | None, harness_filter: str | None = None
) -> tuple[dict, bool]:
    """Return ({"count", "last", "by_harness", "by_kind"}, log_found) for the injections jsonl."""
    by_harness: dict[str, dict] = {}
    by_kind: dict[str, dict] = {}
    summary: dict = {
        "count": 0,
        "last": None,
        "by_harness": by_harness,
        "by_kind": by_kind,
    }
    log_path = log_path.expanduser()
    if not log_path.is_file():
        return summary, False

    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return summary, False

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        day = as_day(record.get("ts")) if isinstance(record, dict) else None
        if since is not None and (day is None or day < since):
            continue

        raw_harness = record.get("harness") if isinstance(record, dict) else None
        harness = (
            raw_harness.strip()
            if isinstance(raw_harness, str) and raw_harness.strip()
            else "unspecified"
        )
        h_entry = by_harness.setdefault(harness, {"count": 0, "last": None})
        h_entry["count"] += 1
        if day is not None and (h_entry["last"] is None or day > h_entry["last"]):
            h_entry["last"] = day

        if harness_filter is None or harness == harness_filter:
            summary["count"] += 1
            if day is not None and (summary["last"] is None or day > summary["last"]):
                summary["last"] = day
            raw_kind = record.get("kind") if isinstance(record, dict) else None
            kind = (
                raw_kind.strip()
                if isinstance(raw_kind, str) and raw_kind.strip()
                else "unspecified"
            )
            k_entry = by_kind.setdefault(kind, {"count": 0, "last": None})
            k_entry["count"] += 1
            if day is not None and (k_entry["last"] is None or day > k_entry["last"]):
                k_entry["last"] = day

    summary["by_harness"] = {
        k: {"count": v["count"], "last": v["last"]} for k, v in sorted(by_harness.items())
    }
    summary["by_kind"] = {
        k: {"count": v["count"], "last": v["last"]} for k, v in sorted(by_kind.items())
    }
    return summary, True


def build_report(
    db_path: Path,
    log_path: Path,
    skill_filter: str | None,
    since: date | None,
    expect_skill: str | None,
    expect_injection: bool,
    harness_filter: str | None = None,
) -> dict:
    census, db_found, db_error = read_skill_census(db_path, since)
    injections, log_found = read_injections(log_path, since, harness_filter)

    shown = {skill_filter} if skill_filter else set(census) | set(WATCHED_SKILLS)
    skills = {
        skill_id: {
            "count": census.get(skill_id, {}).get("count", 0),
            "last_seen": days_text(census.get(skill_id, {}).get("last")),
        }
        for skill_id in sorted(shown)
    }

    expect_result = None
    if expect_skill is not None:
        count = census.get(expect_skill, {}).get("count", 0)
        expect_result = {"skill": expect_skill, "count": count, "ok": count > 0}

    injection_result = None
    if expect_injection:
        injection_result = {
            "count": injections["count"],
            "ok": injections["count"] > 0,
            "harness": harness_filter,
        }

    ok = all(
        result is None or result["ok"] for result in (expect_result, injection_result)
    )

    by_harness_report = {
        harness_name: {
            "count": entry["count"],
            "last_seen": days_text(entry["last"]),
        }
        for harness_name, entry in injections["by_harness"].items()
    }
    by_kind_report = {
        kind_name: {
            "count": entry["count"],
            "last_seen": days_text(entry["last"]),
        }
        for kind_name, entry in injections["by_kind"].items()
    }

    return {
        "ok": ok,
        "since": since.isoformat() if since else None,
        "harness": harness_filter,
        "db": {"path": str(db_path), "found": db_found, "error": db_error},
        "log": {"path": str(log_path), "found": log_found},
        "skills": skills,
        "injections": {
            "count": injections["count"],
            "last_seen": days_text(injections["last"]),
            "by_harness": by_harness_report,
            "by_kind": by_kind_report,
        },
        "expect": expect_result,
        "expect_injection": injection_result,
    }


def render_text(report: dict) -> list[str]:
    db = report["db"]
    log = report["log"]
    db_state = "found" if db["found"] else "not found"
    if db["found"] and db.get("error"):
        db_state = f"found — {db['error']}"
    log_state = "found" if log["found"] else "not found"

    lines = [
        f"skill_usage: db {db['path']} ({db_state}) — log {log['path']} ({log_state})",
        "",
        "skills",
        f"  {'id':<24} {'count':>5}  last seen",
    ]
    for skill_id, entry in report["skills"].items():
        lines.append(f"  {skill_id:<24} {entry['count']:>5}  {entry['last_seen']}")

    lines += [
        "",
        "kem-mode injections",
        f"  {'count':>5}  {report['injections']['count']}",
        f"  {'last':>5}  {report['injections']['last_seen']}",
    ]

    by_harness = report["injections"].get("by_harness") or {}
    harness_filter = report.get("harness")
    if harness_filter is not None or any(h != "unspecified" for h in by_harness):
        lines.append("  by harness")
        if by_harness:
            for harness_name, entry in by_harness.items():
                lines.append(
                    f"    {harness_name:<22} {entry['count']:>5}  {entry['last_seen']}"
                )
        elif harness_filter:
            lines.append(f"    {harness_filter:<22} {0:>5}  {NEVER}")

    by_kind = report["injections"].get("by_kind") or {}
    if any(k != "unspecified" for k in by_kind):
        lines.append("  by kind")
        for kind_name, entry in by_kind.items():
            lines.append(
                f"    {kind_name:<22} {entry['count']:>5}  {entry['last_seen']}"
            )

    if report["expect"] is not None:
        gate = report["expect"]
        verdict = "OK" if gate["ok"] else "FAIL"
        lines.append(
            f"expect {gate['skill']}: {verdict} — {gate['count']} activation(s)"
        )
    if report["expect_injection"] is not None:
        gate = report["expect_injection"]
        verdict = "OK" if gate["ok"] else "FAIL"
        label = (
            f"expect-injection ({harness_filter})"
            if harness_filter
            else "expect-injection"
        )
        lines.append(f"{label}: {verdict} — {gate['count']} injection(s)")

    return lines


def parse_since(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"invalid date '{value}' — expected YYYY-MM-DD"
        ) from None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skill_usage.py",
        description="Count skill activations and kem-mode injections: did it fire?",
    )
    parser.add_argument(
        "--db",
        default=str(DEFAULT_DB),
        metavar="PATH",
        help=f"OpenCode session database, opened read-only (default: {DEFAULT_DB})",
    )
    parser.add_argument(
        "--log",
        default=str(DEFAULT_LOG),
        metavar="PATH",
        help=f"kem-mode injections jsonl (default: {DEFAULT_LOG})",
    )
    parser.add_argument(
        "--skill",
        metavar="ID",
        help="show only this skill id in the skills table",
    )
    parser.add_argument(
        "--harness",
        metavar="NAME",
        help="count/gate injections only for this harness (e.g. opencode, antigravity)",
    )
    parser.add_argument(
        "--since",
        type=parse_since,
        metavar="YYYY-MM-DD",
        help="count only activations/injections on or after this day",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the report as machine-readable JSON",
    )
    parser.add_argument(
        "--expect",
        metavar="SKILL",
        help="exit 1 when this skill has zero activations",
    )
    parser.add_argument(
        "--expect-injection",
        action="store_true",
        help="exit 1 when the injections log has zero lines in range",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    for flag, value in (
        ("--skill", args.skill),
        ("--harness", args.harness),
        ("--expect", args.expect),
    ):
        if value is not None and not value.strip():
            parser.print_usage(sys.stderr)
            print(f"skill_usage: error: {flag} needs a non-empty id", file=sys.stderr)
            return 2

    report = build_report(
        db_path=Path(args.db),
        log_path=Path(args.log),
        skill_filter=args.skill.strip() if args.skill else None,
        since=args.since,
        expect_skill=args.expect.strip() if args.expect else None,
        expect_injection=args.expect_injection,
        harness_filter=args.harness.strip() if args.harness else None,
    )

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for line in render_text(report):
            print(line)

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
