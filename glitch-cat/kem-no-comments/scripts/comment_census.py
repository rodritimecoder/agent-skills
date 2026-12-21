#!/usr/bin/env python3
"""comment_census.py — count comment lines and enforce a ratchet baseline.

The ratchet half of the kem-no-comments skill: a baseline JSON records per-file
comment-line counts; the gate fails when the total grows. Counts only ever
go down. Heuristic, line-based, deterministic — consistency across runs is
the contract, not linguistic perfection.

Usage:
    comment_census.py census <path>... [--json]
    comment_census.py gate <path>... --baseline <file.json> [--write-baseline] [--json]

`--write-baseline` writes a new ceiling only at or below an existing baseline;
once a baseline exists the ratchet cannot be raised.

Exit codes: 0 = census printed / gate passes, 1 = ratchet grew past baseline
(or baseline missing on gate without --write-baseline), 2 = usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HASH_SUFFIXES = {".py", ".sh", ".bash", ".rb", ".pl", ".pm", ".yaml", ".yml", ".toml"}
SLASH_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".c", ".h", ".cpp", ".cc", ".css", ".scss"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", "archived", "bench"}


def _count_hash(lines: list[str]) -> int:
    count = 0
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            count += 1
    return count


def _count_slash(lines: list[str]) -> int:
    count = 0
    in_block = False
    for line in lines:
        stripped = line.strip()
        if in_block:
            count += 1
            if "*/" in stripped:
                in_block = False
            continue
        if stripped.startswith("//"):
            count += 1
        elif stripped.startswith("/*"):
            count += 1
            if "*/" not in stripped[2:]:
                in_block = True
    return count


def count_file(path: Path) -> int:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return 0
    if path.suffix.lower() in HASH_SUFFIXES:
        return _count_hash(lines)
    if path.suffix.lower() in SLASH_SUFFIXES:
        return _count_slash(lines)
    return 0


def collect(paths: list[Path]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for raw in paths:
        if raw.is_file():
            n = count_file(raw)
            if n:
                counts[str(raw)] = n
            continue
        for f in sorted(raw.rglob("*")):
            if any(part in SKIP_DIRS for part in f.parts):
                continue
            if f.is_file() and f.suffix.lower() in HASH_SUFFIXES | SLASH_SUFFIXES:
                n = count_file(f)
                if n:
                    counts[str(f)] = n
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="comment_census.py", description="Count comment lines; enforce a ratchet baseline.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("census", "gate"):
        p = sub.add_parser(name)
        p.add_argument("paths", nargs="+")
        p.add_argument("--json", action="store_true")
        if name == "gate":
            p.add_argument("--baseline", required=True)
            p.add_argument("--write-baseline", action="store_true")
    args = parser.parse_args(argv)
    paths = [Path(p) for p in args.paths]
    for p in paths:
        if not p.exists():
            print(f"comment_census: error: no such path: {p}", file=sys.stderr)
            return 2
    counts = collect(paths)
    total = sum(counts.values())
    if args.cmd == "census":
        if args.json:
            print(json.dumps({"counts": counts, "total": total}, indent=2, sort_keys=True))
        else:
            for rel in sorted(counts):
                print(f"{counts[rel]:>5}  {rel}")
            print(f"comment_census: {total} comment line(s) in {len(counts)} file(s)")
        return 0
    baseline_path = Path(args.baseline)
    if args.write_baseline:
        if baseline_path.is_file():
            try:
                existing = json.loads(baseline_path.read_text(encoding="utf-8"))
                if not isinstance(existing, dict):
                    raise ValueError("baseline root must be a JSON object")
                previous_total = int(existing.get("total", 0))
            except (OSError, json.JSONDecodeError, ValueError, TypeError, AttributeError) as exc:
                print(f"comment_census: error: cannot read existing baseline to check the ratchet: {exc}", file=sys.stderr)
                return 2
            if total > previous_total:
                print(
                    f"comment_census: FAIL — refusing to raise baseline {previous_total} -> {total} (ratchet only goes down)",
                    file=sys.stderr,
                )
                return 1
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(json.dumps({"counts": counts, "total": total}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"comment_census: baseline written ({total} lines) — {baseline_path}")
        return 0
    if not baseline_path.is_file():
        print(f"comment_census: error: baseline not found: {baseline_path} (run gate --write-baseline first)", file=sys.stderr)
        return 1
    try:
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"comment_census: error: unreadable baseline ({exc})", file=sys.stderr)
        return 2
    base_total = int(baseline.get("total", 0))
    ok = total <= base_total
    growth = sorted(
        rel for rel, n in counts.items()
        if n > int(baseline.get("counts", {}).get(rel, 0))
    )
    if args.json:
        print(json.dumps({"ok": ok, "total": total, "baseline_total": base_total, "growth_files": growth, "counts": counts}, indent=2, sort_keys=True))
    elif ok:
        print(f"comment_census: OK — {total} comment line(s) <= baseline {base_total}")
    else:
        print(f"comment_census: FAIL — {total} comment line(s) > baseline {base_total} (ratchet only goes down)", file=sys.stderr)
        for rel in growth:
            print(f"  grew: {rel}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
