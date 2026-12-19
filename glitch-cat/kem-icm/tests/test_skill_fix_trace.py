"""Control probes for skill_fix_trace tier 1A (kem-observe read-only proof).

Run: python3 -m unittest discover -s glitch-cat/kem-skill-fix/tests -p 'test_skill_fix_trace.py' -v

A PATH shim named ``kem-observe`` stands in for the real CLI (temp dir only;
the real kem-observe/verify-app/hook_audit CLIs are never invoked). The shim
logs every argv; tests assert the argv subcommand subset of {status, last}
and that --since is passed verbatim. Negative controls: session mismatch,
exit 3, missing binary, healthy=false, exit 1, unparseable JSON.
"""

import importlib.util
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / "scripts" / "skill_fix_trace.py"

_spec = importlib.util.spec_from_file_location("skill_fix_trace", SCRIPT)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

SINCE = "2026-12-12T00:00:00Z"
TRACE = {
    "traceId": "trace-1",
    "uiUrl": "http://127.0.0.1:3000/project/local/traces/trace-1",
    "tokens": 123,
    "durationMs": 456,
    "errors": 0,
    "toolCount": 2,
}

SHIM = r'''#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
log = os.environ.get("SHIM_LOG")
if log:
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(args) + "\n")
cmd = next((a for a in args if not a.startswith("-")), "")
mode = os.environ.get("SHIM_MODE", "healthy")

def emit(payload, code):
    sys.stdout.write(json.dumps(payload))
    sys.exit(code)

if mode == "exit3":
    emit({"ok": False, "command": cmd, "exit": 3, "data": {}, "error": "unconfigured"}, 3)
if mode == "exit1":
    emit({"ok": False, "command": cmd, "exit": 1, "data": {}, "error": "boom"}, 1)
if mode == "garbage":
    sys.stdout.write("not json\n")
    sys.exit(0)
if mode == "notrace" and cmd == "last":
    emit({"ok": False, "data": {"ok": False, "reason": "no opencode.turn trace found in the lookback window"}, "exit": 1}, 1)
if cmd == "status":
    healthy = mode != "unhealthy"
    emit({"ok": True, "command": "status", "exit": 0,
          "data": {"deployment": {"healthy": healthy}, "opencode": {"ok": True}},
          "error": None}, 0)
if cmd == "last":
    trace = dict(os.environ.get("SHIM_TRACE_JSON") and json.loads(os.environ["SHIM_TRACE_JSON"]) or {})
    if not trace:
        trace = {"traceId": "trace-1",
                 "uiUrl": "http://127.0.0.1:3000/project/local/traces/trace-1",
                 "tokens": 123, "durationMs": 456,
                 "sessionId": os.environ.get("SHIM_SESSION", "ses_match"),
                 "errors": 0, "toolCount": 2}
    emit({"ok": True, "command": "last", "exit": 0, "data": {"trace": trace}, "error": None}, 0)
emit({"ok": False, "command": cmd, "exit": 2, "data": {}, "error": "bad shim cmd"}, 9)
'''


class SkillFixTraceTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        shim = self.bin / "kem-observe"
        shim.write_text(SHIM, encoding="utf-8")
        shim.chmod(shim.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
        self.log = self.tmp / "argv.log"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def call(self, *, mode="healthy", session_id="ses_match", since=SINCE, trace=None, path=None):
        path_value = (
            str(path)
            if path is not None
            else str(self.bin) + os.pathsep + os.environ.get("PATH", "")
        )
        env = {
            "PATH": path_value,
            "SHIM_MODE": mode,
            "SHIM_LOG": str(self.log),
            "SHIM_SESSION": "ses_match",
        }
        if trace is not None:
            env["SHIM_TRACE_JSON"] = json.dumps(trace)
        with mock.patch.dict(os.environ, env, clear=False):
            return mod.trace_tier(since_iso=since, session_id=session_id, kem_observe_cmd=["kem-observe"])

    def logged_argv(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines() if line.strip()]

    def assert_allowlist(self) -> None:
        for argv in self.logged_argv():
            sub = next((a for a in argv if not a.startswith("-")), "")
            self.assertIn(sub, {"status", "last"}, argv)
            self.assertNotIn("verify", argv)

    def test_healthy_session_match_passes_with_trace_fields(self) -> None:
        result = self.call()
        self.assertEqual(set(result), {"tier", "status", "evidence", "detail"})
        self.assertEqual(result["tier"], "1A")
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual(result["evidence"]["traceId"], "trace-1")
        self.assertEqual(result["evidence"]["sessionId"], "ses_match")
        self.assertEqual(result["evidence"]["tokens"], 123)
        self.assertEqual(result["evidence"]["durationMs"], 456)
        self.assertEqual(result["evidence"]["toolCount"], 2)
        self.assertEqual(
            set(result["evidence"]),
            {"traceId", "uiUrl", "sessionId", "tokens", "durationMs", "errors", "toolCount"},
        )
        self.assert_allowlist()
        lasts = [a for a in self.logged_argv() if "last" in a]
        self.assertTrue(lasts)
        last_argv = lasts[-1]
        self.assertEqual(last_argv[last_argv.index("--since") + 1], SINCE)
        self.assertIn("--json", last_argv)

    def test_no_expected_session_passes(self) -> None:
        result = self.call(session_id=None)
        self.assertEqual(result["status"], "pass", result)
        self.assert_allowlist()

    def test_session_mismatch_unconfigured(self) -> None:
        result = self.call(session_id="ses_other")
        self.assertEqual(result["status"], "unconfigured", result)
        self.assertEqual(result["evidence"], {})
        self.assert_allowlist()

    def test_exit3_unconfigured(self) -> None:
        result = self.call(mode="exit3")
        self.assertEqual(result["status"], "unconfigured", result)
        self.assert_allowlist()

    def test_binary_missing_unconfigured(self) -> None:
        empty = self.tmp / "empty-bin"
        empty.mkdir()
        result = self.call(path=empty)
        self.assertEqual(result["status"], "unconfigured", result)
        self.assertEqual(result["detail"], "kem-observe unavailable")

    def test_unhealthy_status_unconfigured_even_with_good_last(self) -> None:
        result = self.call(mode="unhealthy")
        self.assertEqual(result["status"], "unconfigured", result)
        self.assert_allowlist()

    def test_exit1_fail(self) -> None:
        result = self.call(mode="exit1")
        self.assertEqual(result["status"], "fail", result)
        self.assert_allowlist()

    def test_no_trace_in_window_unconfigured(self) -> None:
        result = self.call(mode="notrace")
        self.assertEqual(result["status"], "unconfigured", result)
        self.assertIn("no opencode.turn trace found in the lookback window", result["detail"])
        self.assert_allowlist()

    def test_unparseable_json_unconfigured(self) -> None:
        result = self.call(mode="garbage")
        self.assertEqual(result["status"], "unconfigured", result)
        self.assert_allowlist()

    def test_round_trace_link_pass_subset(self) -> None:
        result = self.call()
        link = mod.round_trace_link(result)
        self.assertEqual(
            link,
            {
                "traceId": "trace-1",
                "uiUrl": "http://127.0.0.1:3000/project/local/traces/trace-1",
                "sessionId": "ses_match",
                "tokens": 123,
                "durationMs": 456,
            },
        )

    def test_round_trace_link_non_pass_is_none(self) -> None:
        self.assertIsNone(mod.round_trace_link(self.call(mode="exit3")))
        self.assertIsNone(mod.round_trace_link(self.call(mode="exit1")))
        self.assertIsNone(mod.round_trace_link({"tier": "1A", "status": "gap", "evidence": {}, "detail": "x"}))
        self.assert_allowlist()


if __name__ == "__main__":
    unittest.main()
