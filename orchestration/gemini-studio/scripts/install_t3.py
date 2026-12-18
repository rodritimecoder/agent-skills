#!/usr/bin/env python3
"""Register gemini-3.5-flash-lite as a native T3 Code / OpenCode subagent.

Writes a mode-600 key file, adds the `gemini-studio` OpenAI-compatible provider
to the global opencode.json (preserving unrelated settings), and symlinks the
gemini-*.md agent profiles into the OpenCode agents directory.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"
CONFIG_FILE = CONFIG / "opencode.json"
KEY_FILE = CONFIG / "gemini-api-key"
AGENTS_TARGET = CONFIG / "agents"
PROVIDER_ID = "gemini-studio"
MODEL_ID = "gemini-3.5-flash-lite"
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


def read_key() -> str:
    for src in (Path.home() / ".agent_keys.env", Path.home() / ".env", Path.cwd() / ".env"):
        if not src.is_file():
            continue
        for line in src.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].strip()
            match = re.match(r"^GEMINI_API_KEY\s*=\s*(.*)$", line)
            if match:
                return match.group(1).strip().strip("'\"")
    return ""


def desired_provider():
    return {
        "name": "Google AI Studio (Gemini free tier)",
        "env": ["GEMINI_API_KEY"],
        "package": "@opencode/ai/providers/openai-compatible",
        "settings": {
            "baseURL": BASE_URL,
            "apiKey": f"{{file:{KEY_FILE}}}",
        },
        "models": {
            MODEL_ID: {
                "name": "Gemini 3.5 Flash Lite",
                "modelID": MODEL_ID,
            },
        },
    }


def agent_plan():
    return [(src, AGENTS_TARGET / src.name) for src in sorted((SKILL / "agents").glob("gemini-*.md"))]


def check() -> int:
    rows = []
    key_ok = KEY_FILE.is_file() and bool(read_key()) and KEY_FILE.read_text().strip() == read_key()
    rows.append(("key file", "ok" if key_ok else "missing/mismatch"))
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        provider = cfg.get("providers", {}).get(PROVIDER_ID)
        rows.append(("provider", "ok" if provider and MODEL_ID in provider.get("models", {}) else "missing"))
    except Exception as exc:
        rows.append(("provider", f"unreadable: {exc}"))
    for src, dst in agent_plan():
        state = "linked" if dst.is_symlink() and dst.resolve() == src else "conflict" if dst.exists() or dst.is_symlink() else "missing"
        rows.append((src.name, state))
    bad = [n for n, s in rows if s != "ok" and s != "linked"]
    for name, state in rows:
        print(f"  {name:22} {state}")
    print(f"  {len(rows) - len(bad)}/{len(rows)} ok")
    return 1 if bad else 0


def install(dry: bool) -> int:
    key = read_key()
    if not key:
        print("GEMINI_API_KEY not found in ~/.agent_keys.env", file=sys.stderr)
        return 1
    if dry:
        print(f"  would write {KEY_FILE} (mode 600)")
        print(f"  would add provider {PROVIDER_ID}/{MODEL_ID} to {CONFIG_FILE}")
        for _, dst in agent_plan():
            print(f"  would link {dst}")
        return 0

    CONFIG.mkdir(parents=True, exist_ok=True)
    KEY_FILE.write_text(key + "\n", encoding="utf-8")
    os.chmod(KEY_FILE, 0o600)
    print(f"  wrote {KEY_FILE} (mode 600)")

    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        cfg = {}
    cfg.setdefault("$schema", "https://opencode.ai/config.json")
    cfg.setdefault("providers", {})[PROVIDER_ID] = desired_provider()
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    print(f"  added {PROVIDER_ID}/{MODEL_ID} to {CONFIG_FILE}")

    AGENTS_TARGET.mkdir(parents=True, exist_ok=True)
    for src, dst in agent_plan():
        if dst.is_symlink() and dst.resolve() == src:
            continue
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        dst.symlink_to(src)
        print(f"  linked {dst.name}")
    return 0


def remove() -> int:
    for path in sorted(AGENTS_TARGET.glob("gemini-*.md")):
        if path.is_symlink():
            path.unlink()
            print(f"  removed {path.name}")
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        cfg.get("providers", {}).pop(PROVIDER_ID, None)
        CONFIG_FILE.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        print(f"  removed provider {PROVIDER_ID}")
    except Exception:
        pass
    if KEY_FILE.exists():
        KEY_FILE.unlink()
        print(f"  removed {KEY_FILE}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(epilog='Exit codes: 0 success; 1 runtime/validation error; 2 invalid arguments (usage error); other non-zero values are script-specific.', description=__doc__)
    parser.add_argument("--check", action="store_true", help="report state, exit 1 if incomplete")
    parser.add_argument("--remove", action="store_true", help="unlink agents, drop provider and key file")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.remove:
        return remove()
    if args.check:
        return check()
    return install(args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
