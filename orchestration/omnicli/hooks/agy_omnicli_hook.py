#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

ROUTING = (
    "[omnicli route] Workstation tools run via the `codemode` tool "
    "(Pi QuickJS-WASM Code Mode, `code` param). Inside the script use "
    "`api` / `await searchTools()` for in-script discovery; keep ordinary repo work on native tools."
)

def _session_id(payload):
    common = payload.get("common") if isinstance(payload.get("common"), dict) else {}
    value = payload.get("conversationId") or payload.get("conversation_id") or common.get("conversationId") or "global"
    return str(value).strip() or "global"

def _next_count(session_id):
    root = os.environ.get("OMNICLI_AGY_STATE_DIR") or "~/.local/state/omnicli/agy-hook"
    marker = Path(os.path.expanduser(root)) / f"{session_id}.count"
    try:
        count = int(marker.read_text(encoding="utf-8").strip() or 0) + 1
    except Exception:
        count = 1
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(count), encoding="utf-8")
    except Exception:
        pass
    return count

def handle_pre_invocation(payload):
    if os.environ.get("OMNICLI_ROUTE_OFF") == "1":
        return {}
    count = _next_count(_session_id(payload))
    if count != 1 and count % 25 != 0:
        return {}
    return {"injectSteps": [{"systemMessage": {"systemMessage": ROUTING}}], "terminationBehavior": ""}

def handle_pre_tool_use(payload):
    return {"decision": "allow"}

def main():
    event = sys.argv[1] if len(sys.argv) > 1 else ""
    payload = {}
    if not sys.stdin.isatty():
        try:
            raw = sys.stdin.read()
            payload = json.loads(raw) if raw.strip() else {}
        except Exception:
            payload = {}
    event = event or payload.get("hookEventName") or "PreToolUse"
    if event in ("PreInvocation", "SessionStart"):
        result = handle_pre_invocation(payload)
    elif event == "PreToolUse":
        result = handle_pre_tool_use(payload)
    else:
        result = {"decision": "allow"}
    print(json.dumps(result))

if __name__ == "__main__":
    main()
