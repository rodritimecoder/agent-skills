#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_PORT = 9222
PROFILE = os.path.expanduser("~/.local/share/agent-browser-cdp")
PID_FILE = os.path.join(PROFILE, "chrome.pid")


def cdp_version(port: int, timeout: float = 1.0):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=timeout) as response:
            return json.load(response)
    except (urllib.error.URLError, ValueError, TimeoutError):
        return None


def chrome_binary() -> str | None:
    override = os.environ.get("AGENT_BROWSER_CHROME")
    if override and Path(override).is_file():
        return override
    browsers = Path.home() / ".agent-browser" / "browsers"
    if browsers.is_dir():
        for candidate in sorted(browsers.glob("chrome-*/chrome"), reverse=True):
            if candidate.is_file():
                return str(candidate)
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def profile_pids() -> list[int]:
    wanted = os.path.realpath(PROFILE)
    pids = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/cmdline", "rb") as handle:
                raw = handle.read()
        except OSError:
            continue
        fields = [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]
        for field in fields:
            if field.startswith("--user-data-dir="):
                current = field.split("=", 1)[1]
                if os.path.realpath(current) == wanted:
                    pids.append(int(entry))
                break
    return pids


def cmd_start(args) -> int:
    if cdp_version(args.port):
        print(f"already running on :{args.port}")
        return 0
    binary = chrome_binary()
    if not binary:
        print("no Chrome binary found (run `agent-browser install` or set AGENT_BROWSER_CHROME)", file=sys.stderr)
        return 1
    os.makedirs(PROFILE, exist_ok=True)
    command = [
        binary,
        "--headless=new",
        "--no-sandbox",
        "--disable-gpu",
        f"--remote-debugging-port={args.port}",
        f"--user-data-dir={PROFILE}",
        "--no-first-run",
        "--no-default-browser-check",
        args.url or "about:blank",
    ]
    proc = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    Path(PID_FILE).write_text(str(proc.pid))
    deadline = time.time() + 20
    while time.time() < deadline:
        version = cdp_version(args.port)
        if version:
            print(f"headless Chrome ready on :{args.port}")
            print(f"  browser : {version.get('Browser', 'unknown')}")
            print(f"  profile : {PROFILE}")
            return 0
        if proc.poll() is not None:
            break
        time.sleep(0.25)
    print("timed out waiting for the CDP endpoint", file=sys.stderr)
    return 1


def cmd_stop(args) -> int:
    pids = profile_pids()
    pid_file = Path(PID_FILE)
    if pid_file.is_file():
        try:
            stored = int(pid_file.read_text().strip())
            if stored not in pids and Path(f"/proc/{stored}").exists():
                pids.append(stored)
        except (OSError, ValueError):
            pass
    if not pids:
        print("headless Chrome is not running")
        return 0
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            continue
    deadline = time.time() + 5
    while time.time() < deadline and profile_pids():
        time.sleep(0.1)
    try:
        pid_file.unlink()
    except OSError:
        pass
    print(f"stopped {len(pids)} headless Chrome process(es)")
    return 0


def cmd_status(args) -> int:
    version = cdp_version(args.port)
    if version:
        print(f"open :{args.port} {version.get('Browser', 'unknown')}")
        return 0
    print(f"closed :{args.port}")
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Headless Chrome CDP launcher for verify-app")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start", help="start headless Chrome on the CDP port")
    start.add_argument("url", nargs="?", default=None)
    start.set_defaults(func=cmd_start)
    sub.add_parser("stop", help="stop the headless Chrome").set_defaults(func=cmd_stop)
    sub.add_parser("status", help="report CDP endpoint state").set_defaults(func=cmd_status)
    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
