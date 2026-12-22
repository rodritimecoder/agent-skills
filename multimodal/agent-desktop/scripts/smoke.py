from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time


def run(*args: str) -> dict:
    proc = subprocess.run(["agent-desktop", *args], capture_output=True, text=True)
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        sys.exit(
            f"agent-desktop {args[0]} did not return JSON: "
            f"{proc.stdout[:200]!r} {proc.stderr[:200]!r}"
        )


def find(node: dict, role: str, name: str) -> dict | None:
    if node.get("role") == role and node.get("name") == name:
        return node
    for child in node.get("children", []):
        hit = find(child, role, name)
        if hit:
            return hit
    return None


def first(node: dict, role: str) -> dict | None:
    if node.get("role") == role:
        return node
    for child in node.get("children", []):
        hit = first(child, role)
        if hit:
            return hit
    return None


def snapshot(window_id: str) -> dict:
    envelope = run("snapshot", "--window-id", window_id, "-i", "--compact")
    if not envelope.get("ok"):
        sys.exit(f"snapshot failed: {envelope.get('error')}")
    return envelope["data"]


def compute(window_id: str, keys: list[str]) -> str:
    for label in keys:
        node = find(snapshot(window_id)["tree"], "button", label)
        if node is None:
            sys.exit(f"missing button {label!r}")
        envelope = run("click", node["ref_id"])
        if not envelope.get("ok"):
            sys.exit(f"click {label!r} failed: {envelope.get('error')}")
        time.sleep(0.3)
    textfield = first(snapshot(window_id)["tree"], "textfield")
    if textfield is None:
        sys.exit("missing textfield")
    envelope = run("get", textfield["ref_id"], "--property", "value")
    if not envelope.get("ok"):
        sys.exit(f"get value failed: {envelope.get('error')}")
    return envelope["data"]["value"]


def main() -> int:
    if not os.environ.get("WAYLAND_DISPLAY") and not os.environ.get("DISPLAY"):
        print("FAIL: no graphical session", file=sys.stderr)
        return 2
    launch = run("launch", "gnome-calculator")
    if not launch.get("ok"):
        print(f"FAIL: launch: {launch.get('error')}", file=sys.stderr)
        return 1
    window_id = launch["data"]["window"]["id"]
    pid = launch["data"].get("pid")
    try:
        clean = compute(window_id, ["C", "7", "+", "5", "="])
        if clean != "12":
            print(f"FAIL: clean pass expected 12, got {clean!r}", file=sys.stderr)
            return 1
        print(f"PASS clean: 7 + 5 = {clean}")

        mutated = compute(window_id, ["C", "7", "+", "6", "="])
        if mutated == "12":
            print("FAIL: mutated control read 12 (stale observation)", file=sys.stderr)
            return 1
        print(f"PASS mutated control: 7 + 6 = {mutated} (predicate == 12 failed as required)")
        return 0
    finally:
        if pid:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
