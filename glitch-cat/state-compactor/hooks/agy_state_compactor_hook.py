#!/usr/bin/env python3
"""agy_state_compactor_hook.py — Antigravity PreInvocation hook for state-compactor.

Wired into ~/.gemini/config/hooks.json under "state-compactor". On the first
invocation of a session (and every REINJECT_EVERY after it, to survive a
compaction the harness does not announce):

  * scopes the ledger to the conversation: STATE_SESSION_ID = sanitised
    conversationId, so two Antigravity chats in one repo never share facts
  * initialises the ledger if the session has none
  * injects the zero-loss handover (`bridge-summary`) as a system message

Why the sanitising: the ledger path is validated against [A-Za-z0-9_.-]{1,128},
and harness ids carry colons and percent signs (`thread:...`). Passing one raw
raises; rewriting it keeps the session scoped instead of falling back to a
workspace ledger that another chat is also writing to.

Fail-open by design: a missing python, ledger or summary never blocks a turn.
Disable with STATE_COMPACTOR_HOOK=0.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ID = "agy-state-compactor"
MARKER = "[state compactor]"
REINJECT_EVERY = 25
MAX_HANDOVER_CHARS = 8000

SKILL_ROOT = Path(__file__).resolve().parents[1]
COMPACTOR = SKILL_ROOT / "scripts" / "compactor.py"
SESSION_ROOT = Path.home() / ".local" / "state" / "state-compactor" / "sessions"
LOG_PATH = Path(
    os.environ.get(
        "STATE_COMPACTOR_LOG",
        str(Path.home() / ".local" / "share" / "state-compactor" / "injections.jsonl"),
    )
)

SAFE_ID = re.compile(r"[^A-Za-z0-9_.-]")


def enabled() -> bool:
    return os.environ.get("STATE_COMPACTOR_HOOK") != "0"


def sanitise(conversation_id: str) -> str:
    return SAFE_ID.sub("-", str(conversation_id))[:128]


def run_compactor(args: list[str], session_id: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["STATE_SESSION_ID"] = session_id
    return subprocess.run(
        [sys.executable, str(COMPACTOR), *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )


def cap_handover(text: str, session_id: str) -> str:
    if len(text) <= MAX_HANDOVER_CHARS:
        return text
    ledger = SESSION_ROOT / session_id / ".agent_state.json"
    note = (
        f"\n\n[handover truncated: showing {MAX_HANDOVER_CHARS} of {len(text)} chars"
        f" — full state at {ledger}]"
    )
    return text[: max(0, MAX_HANDOVER_CHARS - len(note))] + note


def log(event: str, detail: dict) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "at": datetime.now(timezone.utc).isoformat(),
            "harness": "antigravity",
            "hook": ID,
            "event": event,
            **detail,
        }
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
    except Exception:
        pass


def emit(steps: list[dict]) -> int:
    print(json.dumps({"injectSteps": steps, "terminationBehavior": ""}))
    return 0


def main() -> int:
    if not enabled():
        return emit([])
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return emit([])

    conversation_id = (
        payload.get("conversationId")
        or payload.get("sessionId")
        or payload.get("session_id")
        or ""
    )
    session_id = sanitise(conversation_id)
    if not session_id:
        return emit([])

    invocation = payload.get("invocationNum") or 0
    if invocation % REINJECT_EVERY != 0:
        return emit([])

    ledger = SESSION_ROOT / session_id / ".agent_state.json"
    if not ledger.is_file():
        run_compactor(
            ["init", "--goal", f"Antigravity session {session_id}", "--limit", "30000"],
            session_id,
        )

    result = run_compactor(["bridge-summary"], session_id)
    text = (result.stdout or "").strip()
    if result.returncode != 0 or not text:
        log("summary_unavailable", {"session": session_id, "rc": result.returncode})
        return emit([])

    text = cap_handover(text, session_id)
    log("handover_injected", {"session": session_id, "chars": len(text)})
    return emit([{"systemMessage": {"systemMessage": f"{MARKER}\n{text}"}}])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        # fail-open: never block a turn on the state hook
        print(json.dumps({"injectSteps": [], "terminationBehavior": ""}))
        sys.exit(0)
