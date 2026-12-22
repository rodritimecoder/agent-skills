#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys

SESSION = f"skill-smoke-{os.getpid()}"
PAGE = (
    "data:text/html,<button id=go "
    "onclick=\"document.getElementById('out').textContent='clicked'\">Go</button>"
    "<p id=out>idle</p>"
)


def run(*args: str) -> dict:
    command = ["agent-browser", "--session", SESSION, "--args", "--no-sandbox", "--json", *args]
    proc = subprocess.run(command, capture_output=True, text=True)
    try:
        envelope = json.loads(proc.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        sys.exit(f"agent-browser {args[0]} did not return JSON: {proc.stdout[:200]!r} {proc.stderr[:200]!r}")
    if not envelope.get("success"):
        sys.exit(f"agent-browser {args[0]} failed: {envelope.get('error')}")
    return envelope.get("data", {})


def main() -> int:
    try:
        run("open", PAGE)
        refs = run("snapshot", "-i").get("refs", {})
        ref = next(
            (f"@{key}" for key, value in refs.items()
             if value.get("role") == "button" and value.get("name") == "Go"),
            None,
        )
        if ref is None:
            print("FAIL: Go button ref not found", file=sys.stderr)
            return 1
        run("click", ref)
        clean = run("get", "text", "#out").get("text")
        if clean != "clicked":
            print(f"FAIL: clean pass expected clicked, got {clean!r}", file=sys.stderr)
            return 1
        print(f"PASS clean: click {ref} -> #out = {clean}")

        run("reload")
        reverted = run("get", "text", "#out").get("text")
        if reverted != "idle":
            print(f"FAIL: reload control expected idle, got {reverted!r}", file=sys.stderr)
            return 1
        print(f"PASS mutated control: reload -> #out = {reverted} (live state observed)")
        return 0
    finally:
        subprocess.run(["agent-browser", "--session", SESSION, "close"], capture_output=True, text=True)


if __name__ == "__main__":
    raise SystemExit(main())
