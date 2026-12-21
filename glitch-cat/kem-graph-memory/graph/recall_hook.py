"""UserPromptSubmit hook. additionalContext is the injection.

Zero facts means nothing to inject: the hook prints ``{}`` and stops. An empty
recall line still costs a turn and tells the model nothing, so silence is the
correct output. A non-empty result is unchanged.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from recall import recall

try:
    payload = json.load(sys.stdin)
except Exception:
    print("{}")
    sys.exit(0)
if not isinstance(payload, dict):
    print("{}")
    sys.exit(0)
prompt = payload.get("prompt", "")
if not isinstance(prompt, str):
    print("{}")
    sys.exit(0)
facts = recall(prompt, hops=3, top_k=8)
if not facts.triples:
    print("{}")
    sys.exit(0)
text = facts.as_text()

print(json.dumps({
    "systemMessage": text.split("\n")[0],
    "hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": text,
    }
}))
