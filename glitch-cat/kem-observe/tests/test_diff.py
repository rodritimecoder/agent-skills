from __future__ import annotations

import copy
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

REPO = Path(__file__).resolve().parents[3]
TOOLS_PATH = REPO / "glitch-cat" / "kem-observe" / "_tools"


def _load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS_PATH / filename)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


deploy = _load_module("kem_observe_deploy_for_diff", "deploy.py")
diff = _load_module("kem_observe_diff", "diff.py")


def _generation(row_id: str, start: str, total: int | None = None, name: str | None = None) -> dict:
    row: dict = {"id": row_id, "type": "GENERATION", "startTime": start}
    if name is not None:
        row["name"] = name
    if total is not None:
        row["usageDetails"] = {"total": total}
    return row


def _tool(
    row_id: str,
    start: str,
    name: str | None = None,
    level: str | None = None,
    payload: dict | None = None,
) -> dict:
    row: dict = {"id": row_id, "type": "TOOL", "startTime": start}
    if name is not None:
        row["name"] = name
    if level is not None:
        row["level"] = level
    if payload is not None:
        row["input"] = json.dumps(payload)
    return row


class AlignStepsTest(unittest.TestCase):
    def _run(self, shell_payload: dict) -> list[dict]:
        return [
            {
                "id": "root-1",
                "traceId": "trace-run",
                "type": "SPAN",
                "name": "opencode.turn",
                "isRootObservation": True,
                "startTime": "2026-11-25T11:58:00.000Z",
                "endTime": "2026-11-25T11:58:40.000Z",
            },
            _generation("gen-1", "2026-11-25T11:58:01.000Z", total=100),
            _tool("tool-shell", "2026-11-25T11:58:05.000Z", name="shell", level="ERROR", payload=shell_payload),
            _generation("gen-2", "2026-11-25T11:58:10.000Z", total=50),
        ]

    def test_key_equal_runs_have_no_divergence(self) -> None:
        result = diff.align_steps(
            self._run({"command": "ls"}),
            self._run({"command": "pwd"}),
        )
        self.assertEqual(set(result), {"steps", "firstDivergence", "deltas", "basis"})
        self.assertEqual(
            result["basis"],
            {
                "keyFields": ["type", "name"],
                "toolInputsCompared": False,
                "resynchronisation": True,
                "missingNameDefaults": {
                    "GENERATION": "opencode.generation",
                    "TOOL": "unknown",
                },
            },
        )
        self.assertIsNone(result["firstDivergence"])
        self.assertEqual([step["status"] for step in result["steps"]], ["equal", "equal", "equal"])
        self.assertEqual(
            result["steps"][0]["key"],
            {"type": "GENERATION", "name": "opencode.generation"},
        )
        self.assertEqual(
            result["deltas"],
            {
                "tokens": {"a": 150, "b": 150, "delta": 0},
                "tools": {"a": 1, "b": 1, "delta": 0},
                "errors": {"a": 1, "b": 1, "delta": 0},
            },
        )

    def test_inserted_tool_step_diverges_at_that_index(self) -> None:
        rows_a = [
            _generation("gen-1", "2026-11-25T11:58:01.000Z", total=100),
            _tool("tool-shell", "2026-11-25T11:58:05.000Z", name="shell"),
            _generation("gen-2", "2026-11-25T11:58:10.000Z", total=200),
        ]
        rows_b = [
            _generation("gen-1", "2026-11-25T11:58:01.000Z", total=100),
            _tool("tool-shell", "2026-11-25T11:58:05.000Z", name="shell"),
            _tool("tool-extra", "2026-11-25T11:58:07.000Z", name="extra"),
            _generation("gen-2", "2026-11-25T11:58:10.000Z", total=200),
        ]
        result = diff.align_steps(rows_a, rows_b)
        self.assertEqual(
            [step["status"] for step in result["steps"]],
            ["equal", "equal", "insert", "equal"],
        )
        self.assertEqual(
            result["steps"][2],
            {
                "index": 2,
                "status": "insert",
                "aIndex": None,
                "bIndex": 2,
                "key": {"type": "TOOL", "name": "extra"},
            },
        )
        self.assertEqual(
            result["steps"][3],
            {
                "index": 3,
                "status": "equal",
                "aIndex": 2,
                "bIndex": 3,
                "key": {"type": "GENERATION", "name": "opencode.generation"},
            },
        )
        self.assertEqual(
            result["firstDivergence"],
            {
                "stepIndex": 2,
                "a": None,
                "b": {"type": "TOOL", "name": "extra"},
            },
        )
        self.assertEqual(
            result["deltas"],
            {
                "tokens": {"a": 300, "b": 300, "delta": 0},
                "tools": {"a": 1, "b": 2, "delta": 1},
                "errors": {"a": 0, "b": 0, "delta": 0},
            },
        )

    def test_generation_without_name_defaults_to_opencode_generation(self) -> None:
        result = diff.align_steps(
            [_generation("gen-1", "2026-11-25T11:58:01.000Z", total=10)],
            [_generation("gen-1", "2026-11-25T11:58:01.000Z", total=10, name="opencode.generation")],
        )
        self.assertIsNone(result["firstDivergence"])
        self.assertEqual(result["steps"][0]["status"], "equal")
        self.assertEqual(
            result["steps"][0]["key"],
            {"type": "GENERATION", "name": "opencode.generation"},
        )

    def test_tool_without_name_defaults_to_unknown(self) -> None:
        result = diff.align_steps(
            [_tool("tool-1", "2026-11-25T11:58:01.000Z")],
            [_tool("tool-1", "2026-11-25T11:58:01.000Z", name="unknown")],
        )
        self.assertIsNone(result["firstDivergence"])
        self.assertEqual(result["steps"][0]["status"], "equal")
        self.assertEqual(result["steps"][0]["key"], {"type": "TOOL", "name": "unknown"})

    def test_swapped_steps_resynchronise_via_opcodes(self) -> None:
        rows_a = [
            _generation("gen-1", "2026-11-25T11:58:01.000Z", total=10),
            _tool("tool-shell", "2026-11-25T11:58:05.000Z", name="shell"),
        ]
        rows_b = [
            _tool("tool-shell", "2026-11-25T11:58:01.000Z", name="shell"),
            _generation("gen-1", "2026-11-25T11:58:05.000Z", total=10),
        ]
        result = diff.align_steps(rows_a, rows_b)
        self.assertEqual(
            result["steps"],
            [
                {
                    "index": 0,
                    "status": "insert",
                    "aIndex": None,
                    "bIndex": 0,
                    "key": {"type": "TOOL", "name": "shell"},
                },
                {
                    "index": 1,
                    "status": "equal",
                    "aIndex": 0,
                    "bIndex": 1,
                    "key": {"type": "GENERATION", "name": "opencode.generation"},
                },
                {
                    "index": 2,
                    "status": "delete",
                    "aIndex": 1,
                    "bIndex": None,
                    "key": {"type": "TOOL", "name": "shell"},
                },
            ],
        )
        self.assertEqual(
            result["firstDivergence"],
            {
                "stepIndex": 0,
                "a": None,
                "b": {"type": "TOOL", "name": "shell"},
            },
        )

    def test_replace_opcode_decomposes_to_diverge_plus_excess(self) -> None:
        rows_a = [
            _generation("gen-1", "2026-11-25T11:58:01.000Z", total=10),
            _tool("tool-shell", "2026-11-25T11:58:05.000Z", name="shell"),
            _generation("gen-2", "2026-11-25T11:58:10.000Z", total=10),
        ]
        rows_b = [
            _generation("gen-1", "2026-11-25T11:58:01.000Z", total=10),
            _tool("tool-bash", "2026-11-25T11:58:05.000Z", name="bash"),
            _tool("tool-extra", "2026-11-25T11:58:07.000Z", name="extra"),
            _generation("gen-2", "2026-11-25T11:58:10.000Z", total=10),
        ]
        result = diff.align_steps(rows_a, rows_b)
        self.assertEqual(
            [step["status"] for step in result["steps"]],
            ["equal", "diverge", "insert", "equal"],
        )
        self.assertEqual(
            result["steps"][1],
            {
                "index": 1,
                "status": "diverge",
                "aIndex": 1,
                "bIndex": 1,
                "key": {
                    "a": {"type": "TOOL", "name": "shell"},
                    "b": {"type": "TOOL", "name": "bash"},
                },
            },
        )
        self.assertEqual(
            result["steps"][2],
            {
                "index": 2,
                "status": "insert",
                "aIndex": None,
                "bIndex": 2,
                "key": {"type": "TOOL", "name": "extra"},
            },
        )
        self.assertEqual(
            result["firstDivergence"],
            {
                "stepIndex": 1,
                "a": {"type": "TOOL", "name": "shell"},
                "b": {"type": "TOOL", "name": "bash"},
            },
        )
        excess_a = diff.align_steps(rows_b, rows_a)
        self.assertEqual(
            [step["status"] for step in excess_a["steps"]],
            ["equal", "diverge", "delete", "equal"],
        )
        self.assertEqual(
            excess_a["steps"][2],
            {
                "index": 2,
                "status": "delete",
                "aIndex": 2,
                "bIndex": None,
                "key": {"type": "TOOL", "name": "extra"},
            },
        )

    def test_trailing_a_only_step_is_a_delete(self) -> None:
        rows_a = [
            _generation("gen-1", "2026-11-25T11:58:01.000Z", total=10),
            _tool("tool-shell", "2026-11-25T11:58:05.000Z", name="shell"),
        ]
        rows_b = [_generation("gen-1", "2026-11-25T11:58:01.000Z", total=10)]
        result = diff.align_steps(rows_a, rows_b)
        self.assertEqual(result["steps"][1]["status"], "delete")
        self.assertEqual(result["steps"][1]["aIndex"], 1)
        self.assertIsNone(result["steps"][1]["bIndex"])
        self.assertEqual(
            result["firstDivergence"],
            {
                "stepIndex": 1,
                "a": {"type": "TOOL", "name": "shell"},
                "b": None,
            },
        )
        self.assertEqual(result["deltas"]["tools"], {"a": 1, "b": 0, "delta": -1})

    def test_differing_tool_inputs_do_not_diverge(self) -> None:
        result = diff.align_steps(
            self._run({"command": "ls"}),
            self._run({"command": "pwd"}),
        )
        self.assertIsNone(result["firstDivergence"])
        self.assertEqual([step["status"] for step in result["steps"]], ["equal", "equal", "equal"])
        self.assertIs(result["basis"]["toolInputsCompared"], False)
        self.assertEqual(
            result["basis"],
            {
                "keyFields": ["type", "name"],
                "toolInputsCompared": False,
                "resynchronisation": True,
                "missingNameDefaults": {
                    "GENERATION": "opencode.generation",
                    "TOOL": diff.TOOL_DEFAULT_NAME,
                },
            },
        )

    def test_generation_without_usage_tokens_are_none(self) -> None:
        result = diff.align_steps(
            [_generation("gen-1", "2026-11-25T11:58:01.000Z")],
            [_generation("gen-1", "2026-11-25T11:58:01.000Z", total=100)],
        )
        self.assertEqual(result["deltas"]["tokens"], {"a": None, "b": 100, "delta": None})
        both_unknown = diff.align_steps(
            [_generation("gen-1", "2026-11-25T11:58:01.000Z")],
            [_generation("gen-1", "2026-11-25T11:58:01.000Z")],
        )
        self.assertEqual(both_unknown["deltas"]["tokens"], {"a": None, "b": None, "delta": None})

    def test_mixed_known_and_unknown_generation_tokens_are_none_for_that_side(self) -> None:
        result = diff.align_steps(
            [
                _generation("gen-1", "2026-11-25T11:58:01.000Z", total=100),
                _generation("gen-2", "2026-11-25T11:58:10.000Z"),
            ],
            [
                _generation("gen-1", "2026-11-25T11:58:01.000Z", total=50),
                _generation("gen-2", "2026-11-25T11:58:10.000Z", total=50),
            ],
        )
        self.assertEqual(result["deltas"]["tokens"], {"a": None, "b": 100, "delta": None})

    def test_no_generation_steps_tokens_are_none(self) -> None:
        result = diff.align_steps(
            [_tool("tool-1", "2026-11-25T11:58:01.000Z", name="shell")],
            [_tool("tool-1", "2026-11-25T11:58:01.000Z", name="shell")],
        )
        self.assertEqual(result["deltas"]["tokens"], {"a": None, "b": None, "delta": None})
        self.assertEqual(result["deltas"]["tools"], {"a": 1, "b": 1, "delta": 0})
        self.assertEqual(result["deltas"]["errors"], {"a": 0, "b": 0, "delta": 0})

    def test_generation_usage_parts_sum_when_total_absent(self) -> None:
        parts_row = {
            "id": "gen-1",
            "type": "GENERATION",
            "startTime": "2026-11-25T11:58:01.000Z",
            "usageDetails": {"prompt": 30, "completion": 20},
        }
        result = diff.align_steps(
            [parts_row],
            [_generation("gen-1", "2026-11-25T11:58:01.000Z", total=50)],
        )
        self.assertEqual(result["deltas"]["tokens"], {"a": 50, "b": 50, "delta": 0})


class DeployHelpersTest(unittest.TestCase):
    def _trace_rows(self) -> tuple[dict, list[dict]]:
        root = {
            "id": "root-1",
            "traceId": "trace-x",
            "name": "opencode.turn",
            "type": "SPAN",
            "isRootObservation": True,
            "startTime": "2026-11-25T11:58:00.000Z",
            "endTime": "2026-11-25T11:58:40.000Z",
        }
        rows = [
            root,
            _generation("gen-pre", "2026-11-25T11:58:01.000Z", total=10),
            _tool("tool-skill-1", "2026-11-25T11:58:05.000Z", name="skill", payload={"id": "browser"}),
            _generation("gen-browser-1", "2026-11-25T11:58:10.000Z", total=100),
            _tool("tool-skill-2", "2026-11-25T11:58:20.000Z", name="skill", payload={"id": "browser"}),
            _generation("gen-browser-2", "2026-11-25T11:58:25.000Z", total=50),
        ]
        return root, rows

    def test_fetch_trace_rows_returns_root_and_paginated_rows(self) -> None:
        root, rows = self._trace_rows()
        seen: list[dict] = []

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            seen.append(parse_qs(urlsplit(url).query))
            return {"data": rows}

        with (
            patch.object(
                deploy,
                "credentials",
                return_value={"publicKey": "pk-test", "secretKey": "sk-test"},
            ),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            fetched_root, fetched_rows = deploy.fetch_trace_rows("trace-x")
        self.assertEqual(seen[0].get("traceId"), ["trace-x"])
        self.assertEqual(fetched_root["id"], "root-1")
        self.assertEqual(fetched_root["startTime"], "2026-11-25T11:58:00.000Z")
        self.assertEqual([row["id"] for row in fetched_rows], [row["id"] for row in rows])

    def test_fetch_trace_rows_raises_when_no_root(self) -> None:
        rows = [_generation("gen-1", "2026-11-25T11:58:01.000Z", total=10)]

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            return {"data": rows}

        with (
            patch.object(
                deploy,
                "credentials",
                return_value={"publicKey": "pk-test", "secretKey": "sk-test"},
            ),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            with self.assertRaises(deploy.DeploymentError):
                deploy.fetch_trace_rows("trace-x")

    def test_scoped_rows_returns_first_matching_episode_members(self) -> None:
        root, rows = self._trace_rows()
        scoped = deploy.scoped_rows(root, rows, "browser")
        self.assertEqual([row["id"] for row in scoped], ["tool-skill-1", "gen-browser-1"])
        self.assertNotIn("root-1", [row["id"] for row in scoped])

    def test_scoped_rows_raises_when_skill_absent(self) -> None:
        root, rows = self._trace_rows()
        with self.assertRaises(deploy.DeploymentError):
            deploy.scoped_rows(root, rows, "absent-skill")

    def test_scoped_rows_feed_align_steps_without_root(self) -> None:
        root, rows = self._trace_rows()
        scoped = deploy.scoped_rows(root, rows, "browser")
        result = diff.align_steps(scoped, copy.deepcopy(scoped))
        self.assertIsNone(result["firstDivergence"])
        self.assertEqual([step["status"] for step in result["steps"]], ["equal", "equal"])
        self.assertEqual(result["deltas"]["tokens"], {"a": 100, "b": 100, "delta": 0})


if __name__ == "__main__":
    unittest.main()
