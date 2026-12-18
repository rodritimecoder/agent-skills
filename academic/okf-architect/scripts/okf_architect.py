#!/usr/bin/env python3
"""Local shim (see UPSTREAM.md): dispatch validate/scan/viz to sibling scripts.

Contract: top-level --help exits 0 listing only validate/scan/viz; unknown,
bogus, and dropped commands/aliases exit exactly 2; validate/scan/viz exit
codes propagate verbatim. Siblings resolve relative to this file.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DROPPED = (
    "compile-tree",
    "tree",
    "curriculum",
    "graph",
    "audit",
    "scaffold",
    "index",
    "normalize",
)
USAGE = "usage: okf {validate,scan,viz} ...  (run 'okf --help')"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("--help", "-h"):
        print(USAGE)
        print("\nCommands:")
        print("  validate <bundle> [--json] [--strict] [--now DATETIME]")
        print("  scan     <bundle> [--json] [--type|--tag|--grep|--current|")
        print("                     --stale|--deprecated|--unverified] [--now]")
        print("  viz      <bundle> [--out PATH] [--name NAME]")
        return 0
    if not args:
        print(USAGE, file=sys.stderr)
        return 2
    cmd, rest = args[0], args[1:]
    if cmd in DROPPED:
        print(f"okf: '{cmd}' is not a v0.3 command", file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 2
    if cmd == "validate":
        target = HERE / "validate.py"
    elif cmd == "scan":
        target = HERE / "scan.py"
    elif cmd == "viz":
        target = HERE / "viz.py"
    else:
        print(f"okf: unknown command '{cmd}'", file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 2
    return subprocess.run([sys.executable, str(target), *rest]).returncode


if __name__ == "__main__":
    sys.exit(main())
