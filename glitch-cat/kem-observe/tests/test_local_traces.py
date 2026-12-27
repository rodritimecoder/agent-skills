#!/usr/bin/env python3
"""Tests for zero-daemon local JSONL trace commands in kem-observe."""

from __future__ import annotations

import importlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS_DIR = Path(__file__).resolve().parent.parent / "_tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import kem_observe as CLI


def _write_trace(home: Path, trace_id: str, session_id: str, start: str, end: str, artifact_path: Path) -> None:
    month_dir = home / "traces" / start[:7]
    month_dir.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            "schema": 1,
            "traceId": trace_id,
            "spanId": "root-1",
            "parentSpanId": None,
            "kind": "turn",
            "name": "turn",
            "sessionId": session_id,
            "harness": "pi",
            "status": "ok",
            "startTime": start,
            "endTime": end,
            "durationMs": 1200,
            "usage": {"input": 100, "output": 50, "total": 150},
        },
        {
            "schema": 1,
            "traceId": trace_id,
            "spanId": "tool-1",
            "parentSpanId": "root-1",
            "kind": "tool",
            "name": "bash",
            "toolName": "bash",
            "sessionId": session_id,
            "harness": "pi",
            "status": "ok",
            "startTime": start,
            "endTime": end,
            "durationMs": 45,
            "exitCode": 0,
            "inputPreview": json.dumps({"command": "mcp-mounts call docs search_docs --query test"}),
            "artifacts": [{"role": "log", "path": str(artifact_path), "bytes": 5}],
        },
    ]
    (month_dir / f"{trace_id}.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n",
        encoding="utf-8",
    )


class LocalTraceCommandsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="kem-observe-local-")
        self.home = Path(self.tmp.name) / "observe-home"
        self.home.mkdir(mode=0o700)
        self.artifact = self.home / "artifacts" / "out.log"
        self.artifact.parent.mkdir(parents=True, mode=0o700)
        self.artifact.write_text("hello", encoding="utf-8")
        _write_trace(
            self.home,
            "tr-123456",
            "ses-alpha",
            "2026-12-27T10:00:00.000Z",
            "2026-12-27T10:00:01.200Z",
            self.artifact,
        )
        self.env = mock.patch.dict(os.environ, {"KEM_OBSERVE_HOME": str(self.home)}, clear=False)
        self.env.start()

    def tearDown(self) -> None:
        self.env.stop()
        self.tmp.cleanup()

    def _run(self, argv: list[str]) -> tuple[int, dict]:
        buf = io.StringIO()
        code = CLI.main(argv, stdout=buf, stderr=io.StringIO())
        return code, json.loads(buf.getvalue())

    def test_sessions_session_show_artifact_and_mcp(self) -> None:
        code, sessions = self._run(["sessions", "--since", "365d", "--json"])
        self.assertEqual(code, 0, sessions)
        self.assertEqual(sessions["data"]["count"], 1)
        self.assertEqual(sessions["data"]["sessions"][0]["sessionId"], "ses-alpha")

        code, session = self._run(["session", "ses-alpha", "--json"])
        self.assertEqual(code, 0, session)
        self.assertEqual(session["data"]["traces"][0]["traceId"], "tr-123456")

        code, shown = self._run(["show", "last", "--span", "#2", "--json"])
        self.assertEqual(code, 0, shown)
        self.assertEqual(shown["data"]["span"]["mcp"]["group"], "docs")
        self.assertEqual(shown["data"]["span"]["mcp"]["kind"], "call")

        code, art = self._run(["artifact", "tr-123456", "--span", "tool-1", "--json"])
        self.assertEqual(code, 0, art)
        self.assertEqual(art["data"]["artifacts"][0]["path"], str(self.artifact))
        self.assertTrue(art["data"]["artifacts"][0]["exists"])

        code, missing_art = self._run(["artifact", "tr-123456", "--span", "root-1", "--json"])
        self.assertEqual(code, 3, missing_art)

        code, mcp = self._run(["mcp", "--since", "365d", "--group", "docs", "--json"])
        self.assertEqual(code, 0, mcp)
        self.assertEqual(mcp["data"]["calls"], 1)

    def test_capture_toggle_and_prune_dry_run(self) -> None:
        code, off = self._run(["capture", "off", "--json"])
        self.assertEqual(code, 0, off)
        self.assertFalse(off["data"]["enabled"])

        code, status = self._run(["capture", "status", "--json"])
        self.assertEqual(code, 0, status)
        self.assertFalse(status["data"]["enabled"])

        code, on = self._run(["capture", "on", "--json"])
        self.assertEqual(code, 0, on)
        self.assertTrue(on["data"]["enabled"])

        code, pruned = self._run(["prune", "--max-days", "0", "--dry-run", "--json"])
        self.assertEqual(code, 0, pruned)
        self.assertTrue(pruned["data"]["dryRun"])
        self.assertTrue(self.artifact.is_file())

    def test_local_commands_load_no_deploy_or_opencode(self) -> None:
        loaded: list[str] = []

        def load_only_local(name: str):
            loaded.append(name)
            if name not in ("local_traces", "mcp_tags"):
                raise AssertionError(f"unexpected module load: {name}")
            return importlib.import_module(name)

        with mock.patch.object(CLI, "_load_module", side_effect=load_only_local):
            buf = io.StringIO()
            code = CLI.main(["sessions", "--since", "365d", "--json"], stdout=buf, stderr=io.StringIO())
        self.assertEqual(code, 0)
        self.assertEqual(loaded, ["local_traces"])


if __name__ == "__main__":
    unittest.main()
