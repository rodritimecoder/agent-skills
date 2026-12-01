"""Tests for the Antigravity state-compactor hook.

The hook is the only thing that makes the ledger per-chat on a harness without
the OpenCode plugin: it turns conversationId into a session scope, initialises
the ledger, and injects the zero-loss handover.

Run: python3 glitch-cat/state-compactor/tests/test_agy_state_compactor_hook.py -v
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HOOK = ROOT / "glitch-cat" / "state-compactor" / "hooks" / "agy_state_compactor_hook.py"


def run_hook(payload: dict | str, home: Path) -> dict:
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["STATE_COMPACTOR_LOG"] = str(home / "injections.jsonl")
    proc = subprocess.run(
        [sys.executable, str(HOOK)],
        input=raw,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


class HookTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def sessions(self) -> Path:
        return self.home / ".local" / "state" / "state-compactor" / "sessions"

    def test_first_invocation_injects_and_initialises(self) -> None:
        out = run_hook(
            {"conversationId": "chat-1", "invocationNum": 0, "hookEventName": "PreInvocation"},
            self.home,
        )
        steps = out["injectSteps"]
        self.assertEqual(len(steps), 1)
        text = steps[0]["systemMessage"]["systemMessage"]
        self.assertTrue(text.startswith("[state compactor]"))
        self.assertIn("## Objective", text)
        self.assertTrue((self.sessions() / "chat-1" / ".agent_state.json").is_file())

    def test_conversation_id_is_sanitised_not_rejected(self) -> None:
        raw_id = "thread:delegated-task:command%3Amcp%3Aabc"
        out = run_hook({"conversationId": raw_id, "invocationNum": 0}, self.home)
        self.assertEqual(len(out["injectSteps"]), 1)
        safe = "thread-delegated-task-command-3Amcp-3Aabc"
        self.assertTrue((self.sessions() / safe / ".agent_state.json").is_file())
        # no workspace fallback was written
        self.assertFalse((self.home / ".agent_state.json").exists())

    def test_later_invocations_stay_quiet(self) -> None:
        out = run_hook({"conversationId": "chat-2", "invocationNum": 3}, self.home)
        self.assertEqual(out["injectSteps"], [])

    def test_missing_conversation_id_injects_nothing(self) -> None:
        out = run_hook({"invocationNum": 0}, self.home)
        self.assertEqual(out["injectSteps"], [])

    def test_malformed_payload_fails_open(self) -> None:
        out = run_hook("{not json", self.home)
        self.assertEqual(out["injectSteps"], [])

    def test_control_empty_payload_produces_no_ledger(self) -> None:
        run_hook({}, self.home)
        self.assertFalse(self.sessions().exists() and any(self.sessions().iterdir()))


if __name__ == "__main__":
    unittest.main()
