from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
TOOLS_PATH = REPO / "glitch-cat" / "kem-observe" / "_tools"


def _load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS_PATH / filename)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


context = _load_module("kem_observe_context", "context.py")


def _row(
    ts: str,
    session: str,
    used: int,
    *,
    categories: dict | None = None,
    details: dict | None = None,
    provider: str = "local-rp-big",
    model: str = "muse-glimmer-1.5-30b",
    window: int = 1000,
) -> dict:
    return {
        "schema": 1,
        "ts": ts,
        "sessionId": session,
        "provider": provider,
        "model": model,
        "contextWindow": window,
        "usedTokens": used,
        "usedBasis": "provider_input_plus_cache",
        "percent": round(used / window * 100, 1),
        "freeTokens": max(0, window - used),
        "usage": {
            "input": used,
            "output": 0,
            "cacheRead": 0,
            "cacheWrite": 0,
            "totalTokens": used,
        },
        "categories": categories
        or {
            "toolResults": 0,
            "assistant": 0,
            "systemTools": 10,
            "skills": 0,
            "systemPrompt": used - 10,
            "userRules": 0,
            "mcpTools": 0,
            "userInput": 0,
            "checkpoint": 0,
        },
        "details": details
        or {
            "sections": {"preamble": {"tokens": used - 10, "category": "systemPrompt"}},
            "skills": [],
            "contextFiles": [],
            "tools": [],
        },
    }


def _details(
    *,
    skills: list | None = None,
    context_files: list | None = None,
    tools: list | None = None,
) -> dict:
    return {
        "sections": {"skills": {"tokens": 10, "category": "skills"}},
        "skills": skills or [],
        "contextFiles": context_files or [],
        "tools": tools or [],
    }


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = Path(self.tmp.name) / "context.jsonl"
        self.old_env = os.environ.get("KEM_OBSERVE_CONTEXT_LEDGER")
        os.environ["KEM_OBSERVE_CONTEXT_LEDGER"] = str(self.ledger)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        if self.old_env is None:
            os.environ.pop("KEM_OBSERVE_CONTEXT_LEDGER", None)
        else:
            os.environ["KEM_OBSERVE_CONTEXT_LEDGER"] = self.old_env

    def write_rows(self, *rows: dict, trailing_bad: bool = False):
        lines = [json.dumps(row) for row in rows]
        if trailing_bad:
            lines.append("{not-json")
        self.ledger.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    def test_missing_ledger_errors_and_reader_creates_nothing(self):
        missing = Path(self.tmp.name) / "absent" / "context.jsonl"
        os.environ["KEM_OBSERVE_CONTEXT_LEDGER"] = str(missing)
        with self.assertRaises(context.ContextError) as ctx:
            context.run("last")
        self.assertIn(str(missing), str(ctx.exception))
        self.assertFalse(missing.exists())
        self.assertFalse(missing.parent.exists())

    def test_empty_ledger_errors(self):
        self.ledger.write_text("", encoding="utf-8")
        with self.assertRaises(context.ContextError) as ctx:
            context.run("history")
        self.assertIn("empty", str(ctx.exception))
        self.ledger.write_text("\n\n", encoding="utf-8")
        with self.assertRaises(context.ContextError):
            context.run("last")

    def test_corrupt_line_includes_path_and_line_number(self):
        valid = _row("2026-12-22T10:00:00.000Z", "ses-a", 100)
        self.write_rows(valid, trailing_bad=True)
        with self.assertRaises(context.ContextError) as ctx:
            context.run("last")
        self.assertIn(f"{self.ledger}:2", str(ctx.exception))

        self.ledger.write_text("[1, 2]\n", encoding="utf-8")
        with self.assertRaises(context.ContextError) as ctx:
            context.run("last")
        self.assertIn(f"{self.ledger}:1", str(ctx.exception))

    def test_last_unfiltered_picks_newest_overall_and_reports_null_session(self):
        older = _row("2026-12-22T10:00:00.000Z", "ses-a", 100)
        newest = _row("2026-12-22T10:05:00.000Z", "ses-b", 200)
        self.write_rows(older, newest)
        result = context.run("last")
        self.assertTrue(result["ok"])
        self.assertEqual(result["action"], "last")
        self.assertEqual(result["ledger"], str(self.ledger))
        self.assertIsNone(result["session"])
        self.assertEqual(result["record"], newest)
        self.assertIn("categories", result["record"])
        self.assertIn("details", result["record"])

    def test_last_session_filter_and_unknown_session(self):
        a1 = _row("2026-12-22T10:00:00.000Z", "ses-a", 100)
        b1 = _row("2026-12-22T10:05:00.000Z", "ses-b", 200)
        a2 = _row("2026-12-22T10:01:00.000Z", "ses-a", 150)
        self.write_rows(a1, b1, a2)
        result = context.run("last", "ses-a")
        self.assertEqual(result["session"], "ses-a")
        self.assertEqual(result["record"], a2)
        with self.assertRaises(context.ContextError) as ctx:
            context.run("last", "ses-missing")
        self.assertIn("unknown session", str(ctx.exception))

    def test_history_unfiltered_newest_first_limit_and_summary_shape(self):
        rows = [
            _row(f"2026-12-22T10:0{i}:00.000Z", f"ses-{i % 2}", 100 + i)
            for i in range(4)
        ]
        self.write_rows(*rows)
        result = context.run("history", limit=3)
        self.assertTrue(result["ok"])
        self.assertEqual(result["action"], "history")
        self.assertEqual(result["ledger"], str(self.ledger))
        self.assertIsNone(result["session"])
        self.assertEqual(result["limit"], 3)
        self.assertEqual(result["count"], 3)
        self.assertEqual(
            [row["sessionId"] for row in result["rows"]],
            ["ses-1", "ses-0", "ses-1"],
        )
        expected_keys = {
            "ts",
            "sessionId",
            "provider",
            "model",
            "usedTokens",
            "contextWindow",
            "percent",
            "freeTokens",
            "categories",
        }
        for row in result["rows"]:
            self.assertEqual(set(row), expected_keys)
            self.assertNotIn("details", row)

        filtered = context.run("history", "ses-0", limit=10)
        self.assertEqual(filtered["session"], "ses-0")
        self.assertEqual(len(filtered["rows"]), 2)
        self.assertTrue(all(row["sessionId"] == "ses-0" for row in filtered["rows"]))

    def test_history_limit_one_truncates_newest_only(self):
        self.write_rows(
            _row("2026-12-22T10:00:00.000Z", "ses-a", 100),
            _row("2026-12-22T10:01:00.000Z", "ses-a", 150),
        )
        result = context.run("history", limit=1)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["rows"][0]["usedTokens"], 150)

    def test_diff_uses_newest_rows_session_and_reports_deltas_and_changes(self):
        older = _row(
            "2026-12-22T10:00:00.000Z",
            "ses-a",
            100,
            categories={
                "systemPrompt": 60,
                "skills": 40,
                "userRules": 0,
                "systemTools": 0,
            },
            details=_details(
                skills=[{"name": "alpha", "tokens": 10}, {"name": "beta", "tokens": 5}],
                context_files=[{"path": "/repo/AGENTS.md", "tokens": 20}],
                tools=[
                    {"name": "read", "tokens": 15, "bucket": "systemTools"},
                    {"name": "old", "tokens": 4, "bucket": "systemTools"},
                ],
            ),
        )
        newer = _row(
            "2026-12-22T10:05:00.000Z",
            "ses-a",
            150,
            categories={
                "systemPrompt": 110,
                "skills": 30,
                "userRules": 10,
                "systemTools": 0,
            },
            details=_details(
                skills=[{"name": "alpha", "tokens": 20}, {"name": "gamma", "tokens": 7}],
                context_files=[
                    {"path": "/repo/AGENTS.md", "tokens": 25},
                    {"path": "/repo/CONTEXT.md", "tokens": 8},
                ],
                tools=[
                    {"name": "read", "tokens": 15, "bucket": "systemTools"},
                    {"name": "mcp__srv__x", "tokens": 9, "bucket": "mcpTools"},
                ],
            ),
        )
        self.write_rows(older, newer)
        result = context.run("diff")
        self.assertTrue(result["ok"])
        self.assertEqual(result["action"], "diff")
        self.assertEqual(result["ledger"], str(self.ledger))
        self.assertEqual(result["session"], "ses-a")
        self.assertEqual(result["deltas"]["systemPrompt"], 50)
        self.assertEqual(result["deltas"]["skills"], -10)
        self.assertEqual(result["deltas"]["userRules"], 10)
        self.assertEqual(result["deltas"]["assistant"], 0)
        self.assertEqual(
            set(result["from"]),
            {
                "ts",
                "sessionId",
                "provider",
                "model",
                "usedTokens",
                "contextWindow",
                "percent",
                "freeTokens",
            },
        )
        self.assertEqual(result["from"]["ts"], older["ts"])
        self.assertEqual(result["from"]["usedTokens"], 100)
        self.assertEqual(result["to"]["ts"], newer["ts"])
        self.assertEqual(result["to"]["usedTokens"], 150)
        self.assertEqual(
            result["changed"]["skills"],
            [
                {"name": "alpha", "delta": 10, "status": "changed"},
                {"name": "beta", "delta": -5, "status": "removed"},
                {"name": "gamma", "delta": 7, "status": "added"},
            ],
        )
        self.assertEqual(
            result["changed"]["contextFiles"],
            [
                {"path": "/repo/AGENTS.md", "delta": 5, "status": "changed"},
                {"path": "/repo/CONTEXT.md", "delta": 8, "status": "added"},
            ],
        )
        self.assertEqual(
            result["changed"]["tools"],
            [
                {"name": "mcp__srv__x", "delta": 9, "status": "added"},
                {"name": "old", "delta": -4, "status": "removed"},
            ],
        )

    def test_diff_without_session_uses_newest_rows_session(self):
        a1 = _row("2026-12-22T10:00:00.000Z", "ses-a", 100)
        a2 = _row("2026-12-22T10:01:00.000Z", "ses-a", 110)
        b1 = _row("2026-12-22T10:05:00.000Z", "ses-b", 200)
        self.write_rows(a1, a2, b1)
        with self.assertRaises(context.ContextError):
            context.run("diff")
        result = context.run("diff", "ses-a")
        self.assertEqual(result["session"], "ses-a")
        self.assertEqual(result["from"]["usedTokens"], 100)
        self.assertEqual(result["to"]["usedTokens"], 110)

        self.write_rows(a1, a2)
        result = context.run("diff")
        self.assertEqual(result["session"], "ses-a")
        self.assertEqual(result["to"]["usedTokens"], 110)

    def test_diff_requires_two_rows_and_reports_error(self):
        self.write_rows(_row("2026-12-22T10:00:00.000Z", "ses-a", 100))
        with self.assertRaises(context.ContextError) as ctx:
            context.run("diff")
        self.assertEqual(getattr(ctx.exception, "exit_code", 1), 1)
        self.assertIn("at least two rows", str(ctx.exception))

    def test_details_shape_and_filter(self):
        older = _row("2026-12-22T10:00:00.000Z", "ses-a", 100)
        newest = _row(
            "2026-12-22T10:05:00.000Z",
            "ses-b",
            200,
            details=_details(
                skills=[{"name": "alpha", "tokens": 7}],
                context_files=[{"path": "/repo/AGENTS.md", "tokens": 9}],
                tools=[{"name": "mcp__srv__x", "tokens": 3, "bucket": "mcpTools"}],
            ),
        )
        self.write_rows(older, newest)
        result = context.run("details")
        self.assertTrue(result["ok"])
        self.assertEqual(result["action"], "details")
        self.assertEqual(result["ledger"], str(self.ledger))
        self.assertIsNone(result["session"])
        self.assertEqual(
            set(result["record"]),
            {
                "ts",
                "sessionId",
                "usedTokens",
                "contextWindow",
                "percent",
                "freeTokens",
                "details",
            },
        )
        self.assertEqual(result["record"]["sessionId"], "ses-b")
        self.assertEqual(result["record"]["details"], newest["details"])
        filtered = context.run("details", "ses-a")
        self.assertEqual(filtered["session"], "ses-a")
        self.assertEqual(filtered["record"]["ts"], older["ts"])

    def test_ledger_path_env_and_default_home(self):
        configured = os.path.join(self.tmp.name, "nested", "context.jsonl")
        os.environ["KEM_OBSERVE_CONTEXT_LEDGER"] = configured
        self.assertEqual(context.ledger_path(), Path(configured))
        os.environ["KEM_OBSERVE_CONTEXT_LEDGER"] = "~/custom/context.jsonl"
        self.assertEqual(context.ledger_path(), Path.home() / "custom" / "context.jsonl")
        os.environ.pop("KEM_OBSERVE_CONTEXT_LEDGER", None)
        with patch.dict(os.environ, {"HOME": self.tmp.name}):
            self.assertEqual(
                context.ledger_path(),
                Path(self.tmp.name)
                / ".local"
                / "share"
                / "kem-observe"
                / "langfuse"
                / "context.jsonl",
            )

    def test_bad_action_session_limit_raise_usage_error(self):
        self.write_rows(_row("2026-12-22T10:00:00.000Z", "ses-a", 100))
        for kwargs in (
            {"action": "bogus"},
            {"action": "last", "session": ""},
            {"action": "last", "session": "bad id"},
            {"action": "history", "limit": 0},
            {"action": "history", "limit": -1},
            {"action": "history", "limit": "abc"},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(context.ContextUsageError) as ctx:
                    context.run(**kwargs)
                self.assertEqual(ctx.exception.exit_code, 2)


if __name__ == "__main__":
    unittest.main()
