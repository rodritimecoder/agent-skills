"""Antigravity PreInvocation/SessionStart recall hook for kem-graph-memory."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
GRAPH_DIR = SKILL_DIR / "graph"
HOOKS_OFF_ENV = "KEM_GRAPH_HOOKS_OFF"
MAX_PROMPT_CHARS = 4000

_OUTER_USER_REQ_RE = re.compile(
    r"^\s*<user_request>(.*)</user_request>\s*$", re.DOTALL | re.IGNORECASE
)
_INNER_USER_REQ_RE = re.compile(
    r"<user_request>(.*?)</user_request>", re.DOTALL | re.IGNORECASE
)
_USER_MSG_TAIL_RE = re.compile(r"^(?:.*\n)?User message:\s*\n(.*)$", re.DOTALL)


def hooks_off() -> bool:
    return os.environ.get(HOOKS_OFF_ENV) == "1"


def extract_user_message(text: object) -> str:
    if not isinstance(text, str):
        return ""
    candidate = text.strip()
    if not candidate:
        return ""
    outer_match = _OUTER_USER_REQ_RE.match(candidate)
    if outer_match:
        candidate = outer_match.group(1).strip()
        inner_matches = _INNER_USER_REQ_RE.findall(candidate)
        if inner_matches:
            candidate = inner_matches[-1].strip()
    tail_match = _USER_MSG_TAIL_RE.match(candidate)
    if tail_match:
        candidate = tail_match.group(1).strip()
    return candidate[:MAX_PROMPT_CHARS]


def extract_prompt(payload: dict) -> str:
    for key in ("lastUserInput", "prompt", "userInput", "user_input"):
        text = extract_user_message(payload.get(key))
        if text:
            return text
    return ""


def recall_text(prompt: str) -> str:
    if str(GRAPH_DIR) not in sys.path:
        sys.path.insert(0, str(GRAPH_DIR))
    from recall import recall

    facts = recall(prompt, hops=3, top_k=8)
    if not facts.triples:
        return ""
    return facts.as_text()


def handle_pre_invocation(payload: dict) -> dict:
    if not isinstance(payload, dict):
        payload = {}
    text = recall_text(extract_prompt(payload))
    if not text:
        return {"terminationBehavior": ""}
    return {
        "injectSteps": [{"systemMessage": {"systemMessage": text}}],
        "terminationBehavior": "",
    }


def main() -> int:
    if hooks_off():
        return 0
    event = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ORCA_ANTIGRAVITY_EVENT", "")
    payload: dict = {}
    if not sys.stdin.isatty():
        try:
            raw = sys.stdin.read()
            if raw.strip():
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    payload = parsed
        except Exception:
            payload = {}
    if not event:
        event = str(payload.get("hookEventName") or "PreInvocation")
    try:
        if event in ("PreInvocation", "SessionStart"):
            result = handle_pre_invocation(payload)
        else:
            result = {"terminationBehavior": ""}
    except Exception:
        result = {"terminationBehavior": ""}
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
