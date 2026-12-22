#!/usr/bin/env python3
"""Mechanical CLI contract tests; all deployment/OpenCode modules are fakes."""

from __future__ import annotations

import copy
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
SCRIPT = SKILL / "_tools" / "kem_observe.py"
SPEC = importlib.util.spec_from_file_location("kem_observe_cli", SCRIPT)
CLI = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(CLI)


class FakeDeploy:
    def __init__(self, calls, results=None, exceptions=None):
        self.calls = calls
        self.results = results or {}
        self.exceptions = exceptions or {}
        self.trace_fixtures = {}
        self.scoped_fixtures = {}
        self.segment_fixtures = {}

    def _call(self, name, *args, **kwargs):
        self.calls.append(("deploy", name, args, kwargs))
        if name in self.exceptions:
            raise self.exceptions[name]
        return self.results.get(name, {"ok": True})

    def preflight(self):
        return self._call("preflight")

    def ensure_deployment(self):
        return self._call("ensure_deployment")

    def up(self):
        return self._call("up")

    def down(self):
        return self._call("down")

    def status(self):
        return self._call("status")

    def doctor(self):
        return self._call("doctor")

    def credentials(self):
        return self._call("credentials")

    def verify_observations(self, nonce, since):
        return self._call("verify_observations", nonce, since)

    def latest_trace(self, since, session=None, harness=None):
        if harness is None:
            return self._call("latest_trace", since, session)
        return self._call("latest_trace", since, session, harness=harness)

    def episodes(self, since, skill=None, trace_id=None, harness=None):
        if harness is None:
            return self._call("episodes", since, skill, trace_id)
        return self._call("episodes", since, skill, trace_id, harness=harness)

    def record_score(
        self, trace_id, name, value, comment="", skill=None, observation_id=None, allow_duplicate=True
    ):
        return self._call(
            "record_score",
            trace_id,
            name,
            value,
            comment,
            skill,
            observation_id,
            allow_duplicate=allow_duplicate,
        )

    def fetch_trace_rows(self, trace_id):
        self.calls.append(("deploy", "fetch_trace_rows", (trace_id,), {}))
        if "fetch_trace_rows" in self.exceptions:
            raise self.exceptions["fetch_trace_rows"]
        return self.trace_fixtures[trace_id]

    def scoped_rows(self, root, rows, skill):
        self.calls.append(("deploy", "scoped_rows", (root, rows, skill), {}))
        if "scoped_rows" in self.exceptions:
            raise self.exceptions["scoped_rows"]
        fixture = self.scoped_fixtures[(root.get("traceId") if isinstance(root, dict) else None, skill)]
        if isinstance(fixture, Exception):
            raise fixture
        return fixture

    def _segment_episodes(self, root, rows):
        self.calls.append(("deploy", "_segment_episodes", (root, rows), {}))
        if "_segment_episodes" in self.exceptions:
            raise self.exceptions["_segment_episodes"]
        trace_id = root.get("traceId") if isinstance(root, dict) else None
        return self.segment_fixtures.get(trace_id, [])


class FakeOpenCode:
    def __init__(self, calls, results=None, exceptions=None):
        self.calls = calls
        self.results = results or {}
        self.exceptions = exceptions or {}

    def _call(self, name, *args, **kwargs):
        self.calls.append(("opencode", name, args, kwargs))
        if name in self.exceptions:
            raise self.exceptions[name]
        return self.results.get(name, {"ok": True})

    def configure(self, credentials, **kwargs):
        return self._call("configure", credentials, **kwargs)

    def enable(self, force=False):
        return self._call("enable", force=force)

    def disable(self):
        return self._call("disable")

    def status(self):
        return self._call("status")


class FakeSkillNotRegisteredError(Exception):
    exit_code = 3

    def __init__(self, message="skill is not registered"):
        super().__init__(message)
        self.exit_code = 3


class FakeEvaluate:
    def __init__(self, calls, registry=None, result=None, exceptions=None):
        self.calls = calls
        self.registry = (
            registry
            if registry is not None
            else {
                "browser": {
                    "command": ["python3", "-m", "unittest"],
                    "cwd": ".",
                    "timeoutSeconds": 30,
                    "scoreName": "verification",
                }
            }
        )
        self.result = result
        self.exceptions = exceptions or {}

    def load_registry(self):
        self.calls.append(("evaluate", "load_registry", (), {}))
        if "load_registry" in self.exceptions:
            raise self.exceptions["load_registry"]
        return self.registry

    def run_check(self, skill, registry):
        self.calls.append(("evaluate", "run_check", (skill, registry), {}))
        if "run_check" in self.exceptions:
            raise self.exceptions["run_check"]
        if not isinstance(registry, dict) or skill not in registry:
            raise FakeSkillNotRegisteredError(f"skill is not registered: {skill}")
        if self.result is not None:
            return copy.deepcopy(self.result)
        entry = registry[skill] if isinstance(registry[skill], dict) else {}
        return {
            "value": 1.0,
            "comment": "check: fake :: ok",
            "detail": "exit 0",
            "command": entry.get("command", []),
            "cwd": entry.get("cwd", "."),
            "timeoutSeconds": entry.get("timeoutSeconds", 300),
            "scoreName": entry.get("scoreName", "verification"),
        }


class FakeDiff:
    def __init__(self, calls, result=None, exceptions=None):
        self.calls = calls
        self.result = result
        self.exceptions = exceptions or {}

    def align_steps(self, rows_a, rows_b):
        self.calls.append(("diff", "align_steps", (rows_a, rows_b), {}))
        if "align_steps" in self.exceptions:
            raise self.exceptions["align_steps"]
        if self.result is not None:
            return copy.deepcopy(self.result)
        return {
            "steps": [],
            "firstDivergence": None,
            "deltas": {
                "tokens": {"a": 0, "b": 0, "delta": 0},
                "tools": {"a": 0, "b": 0, "delta": 0},
                "errors": {"a": 0, "b": 0, "delta": 0},
            },
        }


def _context_row(ts, session, used, *, skills=None, tools=None):
    return {
        "schema": 1,
        "ts": ts,
        "sessionId": session,
        "provider": "local-rp-big",
        "model": "muse-glimmer-1.5-30b",
        "contextWindow": 1000,
        "usedTokens": used,
        "usedBasis": "provider_input_plus_cache",
        "percent": round(used / 1000 * 100, 1),
        "freeTokens": 1000 - used,
        "usage": {
            "input": used,
            "output": 0,
            "cacheRead": 0,
            "cacheWrite": 0,
            "totalTokens": used,
        },
        "categories": {
            "toolResults": 0,
            "assistant": 0,
            "systemTools": 0,
            "skills": 20 if skills else 0,
            "systemPrompt": used - (20 if skills else 0),
            "userRules": 0,
            "mcpTools": 0,
            "userInput": 0,
            "checkpoint": 0,
        },
        "details": {
            "sections": {"preamble": {"tokens": used, "category": "systemPrompt"}},
            "skills": skills or [],
            "contextFiles": [],
            "tools": tools or [],
        },
    }


class CliTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.deploy = FakeDeploy(self.calls)
        self.opencode = FakeOpenCode(self.calls)
        self.evaluate_fake = FakeEvaluate(self.calls)
        self.diff_fake = FakeDiff(self.calls)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old_ledger_env = os.environ.get("KEM_OBSERVE_CONTEXT_LEDGER")
        self.ledger_path = os.path.join(self.tmp.name, "context.jsonl")
        os.environ["KEM_OBSERVE_CONTEXT_LEDGER"] = self.ledger_path
        self.addCleanup(self._restore_ledger_env)

    def _restore_ledger_env(self):
        if self.old_ledger_env is None:
            os.environ.pop("KEM_OBSERVE_CONTEXT_LEDGER", None)
        else:
            os.environ["KEM_OBSERVE_CONTEXT_LEDGER"] = self.old_ledger_env

    def write_context_ledger(self, *rows):
        with open(self.ledger_path, "w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row) + "\n")

    def run_cli(self, argv, **overrides):
        stdout = io.StringIO()
        stderr = io.StringIO()
        kwargs = {
            "deploy": self.deploy,
            "opencode": self.opencode,
            "evaluate": self.evaluate_fake,
            "diff": self.diff_fake,
            "run_prompt": lambda prompt: {"ok": True, "prompt": prompt},
            "open_url": lambda url: True,
            "stdout": stdout,
            "stderr": stderr,
        }
        kwargs.update(overrides)
        code = CLI.main(argv, **kwargs)
        return code, stdout.getvalue(), stderr.getvalue()

    @staticmethod
    def names(calls):
        return [f"{owner}.{name}" for owner, name, _, _ in calls]

    def _install_traces(self):
        root_a = {
            "id": "root-a",
            "traceId": "trace-a",
            "type": "SPAN",
            "name": "opencode.turn",
            "isRootObservation": True,
            "startTime": "2026-11-25T11:58:00.000Z",
            "endTime": "2026-11-25T11:58:40.000Z",
        }
        rows_a = [
            root_a,
            {
                "id": "gen-a1",
                "type": "GENERATION",
                "name": "opencode.generation",
                "startTime": "2026-11-25T11:58:01.000Z",
                "endTime": "2026-11-25T11:58:03.000Z",
                "usageDetails": {"total": 100},
            },
            {
                "id": "tool-a1",
                "type": "TOOL",
                "name": "shell",
                "startTime": "2026-11-25T11:58:05.000Z",
                "endTime": "2026-11-25T11:58:06.000Z",
            },
            {
                "id": "gen-a2",
                "type": "GENERATION",
                "name": "opencode.generation",
                "startTime": "2026-11-25T11:58:10.000Z",
                "endTime": "2026-11-25T11:58:12.000Z",
                "usageDetails": {"total": 50},
            },
        ]
        root_b = {
            "id": "root-b",
            "traceId": "trace-b",
            "type": "SPAN",
            "name": "opencode.turn",
            "isRootObservation": True,
            "startTime": "2026-11-25T12:00:00.000Z",
            "endTime": "2026-11-25T12:00:30.000Z",
        }
        rows_b = [
            root_b,
            {
                "id": "gen-b1",
                "type": "GENERATION",
                "name": "opencode.generation",
                "startTime": "2026-11-25T12:00:01.000Z",
                "endTime": "2026-11-25T12:00:02.000Z",
                "usageDetails": {"total": 120},
            },
            {
                "id": "tool-b1",
                "type": "TOOL",
                "name": "shell",
                "startTime": "2026-11-25T12:00:05.000Z",
                "endTime": "2026-11-25T12:00:06.000Z",
            },
            {
                "id": "tool-b2",
                "type": "TOOL",
                "name": "extra",
                "startTime": "2026-11-25T12:00:07.000Z",
                "endTime": "2026-11-25T12:00:08.000Z",
            },
        ]
        self.deploy.trace_fixtures = {
            "trace-a": (root_a, rows_a),
            "trace-b": (root_b, rows_b),
        }
        return root_a, rows_a, root_b, rows_b

    def test_help_lists_every_command_without_loading_sibling_modules(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for command in (
            "setup", "up", "down", "status", "doctor", "open", "last", "episodes", "score", "diff", "evaluate", "context", "verify", "disable", "enable"
        ):
            self.assertIn(command, proc.stdout)

    def test_episodes_help_discloses_injected_matching_and_skill_scan_limit(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "episodes", "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = " ".join(proc.stdout.split())
        for phrase in (
            "[kem mode:skill:<id>]",
            "turn-level",
            "anchorKind skill-injected-turn",
            "injected is not invoked",
            "200 newest traces",
        ):
            self.assertIn(phrase, text)

    def test_entrypoint_is_executable_python_with_shebang(self):
        mode = SCRIPT.stat().st_mode
        self.assertTrue(mode & stat.S_IXUSR)
        self.assertEqual(SCRIPT.read_text(encoding="utf-8").splitlines()[0], "#!/usr/bin/env python3")

    def test_global_json_flag_works_before_and_after_command(self):
        for argv in (["--json", "up"], ["up", "--json"]):
            with self.subTest(argv=argv):
                code, out, _ = self.run_cli(argv)
                self.assertEqual(code, 0)
                envelope = json.loads(out)
                self.assertTrue(envelope["ok"])
                self.assertEqual(envelope["command"], "up")
                self.assertEqual(envelope["exit"], 0)

    def test_usage_errors_exit_two_and_flags_are_command_scoped(self):
        for argv in (
            [],
            ["bogus"],
            ["enable", "--allow-env-override"],
            ["down", "--force"],
            ["verify", "--nonce", "bad nonce", "--json"],
            ["verify", "--nonce", "", "--json"],
            ["verify", "--since", "not-a-time", "--json"],
        ):
            with self.subTest(argv=argv):
                if argv in (
                    ["verify", "--nonce", "bad nonce", "--json"],
                    ["verify", "--nonce", "", "--json"],
                    ["verify", "--since", "not-a-time", "--json"],
                ):
                    code, out, _ = self.run_cli(argv)
                    self.assertEqual(code, 2)
                    self.assertEqual(json.loads(out)["exit"], 2)
                else:
                    proc = subprocess.run(
                        [sys.executable, str(SCRIPT), *argv],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(proc.returncode, 2, proc.stderr)

    def test_setup_composes_preflight_deploy_start_credentials_configure_and_doctor(self):
        credentials = {"publicKey": "pk-test", "secretKey": "sk-test"}
        self.deploy.results["credentials"] = credentials
        code, out, _ = self.run_cli(["setup", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(
            self.names(self.calls),
            [
                "deploy.preflight",
                "deploy.ensure_deployment",
                "deploy.up",
                "deploy.credentials",
                "opencode.configure",
                "deploy.doctor",
                "opencode.status",
            ],
        )
        configure = self.calls[4]
        self.assertEqual(configure[2], (credentials,))
        self.assertEqual(
            configure[3],
            {"force": False, "allow_env_override": False},
        )
        self.assertEqual(
            [step["step"] for step in json.loads(out)["data"]["steps"]],
            ["preflight", "ensure_deployment", "up", "credentials", "enable", "doctor"],
        )
        self.assertNotIn("sk-test", out)

    def test_setup_env_override_uses_configure_and_passes_force(self):
        credentials = {"publicKey": "pk-test", "secretKey": "sk-test"}
        self.deploy.results["credentials"] = credentials
        self.deploy.results["preflight"] = {
            "ok": False,
            "checks": {},
            "warnings": [],
            "errors": [CLI.LANGFUSE_DUAL_KEY_CONFLICT],
        }
        code, out, _ = self.run_cli(
            ["setup", "--allow-env-override", "--force", "--json"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.names(self.calls),
            [
                "deploy.preflight",
                "deploy.ensure_deployment",
                "deploy.up",
                "deploy.credentials",
                "opencode.configure",
                "deploy.doctor",
                "opencode.status",
            ],
        )
        configure = self.calls[4]
        self.assertEqual(configure[2], (credentials,))
        self.assertEqual(configure[3], {"force": True, "allow_env_override": True})
        envelope = json.loads(out)
        self.assertTrue(envelope["data"]["steps"][0]["result"]["envOverrideAllowed"])
        self.assertEqual(
            envelope["data"]["steps"][0]["result"]["allowedConflicts"],
            [CLI.LANGFUSE_DUAL_KEY_CONFLICT],
        )
        self.assertNotIn("sk-test", out)

    def test_setup_env_override_remains_fail_closed_without_flag(self):
        self.deploy.results["preflight"] = {
            "ok": False,
            "errors": [CLI.LANGFUSE_DUAL_KEY_CONFLICT],
        }
        code, out, _ = self.run_cli(["setup", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(self.names(self.calls), ["deploy.preflight"])
        self.assertEqual(json.loads(out)["data"]["failedStep"], "preflight")

    def test_setup_env_override_does_not_mask_unrelated_preflight_failure(self):
        self.deploy.results["preflight"] = {
            "ok": False,
            "errors": [
                CLI.LANGFUSE_DUAL_KEY_CONFLICT,
                "podman compose prerequisite is missing or unsupported",
            ],
        }
        code, out, _ = self.run_cli(["setup", "--allow-env-override", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(self.names(self.calls), ["deploy.preflight"])
        self.assertEqual(json.loads(out)["data"]["failedStep"], "preflight")

    def test_setup_stops_at_first_failure_and_returns_module_exit_code(self):
        self.deploy.results["preflight"] = {
            "ok": False,
            "status": "unconfigured",
            "error": "podman compose missing",
        }
        code, out, _ = self.run_cli(["setup", "--json"])
        self.assertEqual(code, 3)
        self.assertEqual(self.names(self.calls), ["deploy.preflight"])
        envelope = json.loads(out)
        self.assertEqual(envelope["data"]["failedStep"], "preflight")
        self.assertFalse(envelope["ok"])

    def test_up_down_disable_dispatch_without_cross_command_work(self):
        cases = (
            (["up"], "deploy.up", {}),
            (["down"], "deploy.down", {}),
            (["disable"], "opencode.disable", {}),
        )
        for argv, expected, kwargs in cases:
            with self.subTest(argv=argv):
                self.calls.clear()
                code, _, _ = self.run_cli(argv)
                self.assertEqual(code, 0)
                self.assertEqual(self.names(self.calls), [expected])
                self.assertEqual(self.calls[0][3], kwargs)

    def test_enable_recovers_deployment_credentials_and_configures(self):
        credentials = {"publicKey": "pk-test", "secretKey": "sk-test"}
        self.deploy.results["credentials"] = credentials
        for force in (False, True):
            with self.subTest(force=force):
                self.calls.clear()
                argv = ["enable", "--json"]
                if force:
                    argv.append("--force")
                code, out, _ = self.run_cli(argv)
                self.assertEqual(code, 0)
                self.assertEqual(self.names(self.calls), [
                    "deploy.credentials",
                    "opencode.configure",
                ])
                self.assertEqual(self.calls[1][2], (credentials,))
                self.assertEqual(self.calls[1][3], {"force": force})
                self.assertNotIn("sk-test", out)

    def test_status_and_doctor_include_opencode_configuration(self):
        for command in ("status", "doctor"):
            with self.subTest(command=command):
                self.calls.clear()
                code, out, _ = self.run_cli([command, "--json"])
                self.assertEqual(code, 0)
                expected = [
                    f"deploy.{command}",
                    "opencode.status",
                ]
                self.assertEqual(self.names(self.calls), expected)
                self.assertEqual(set(json.loads(out)["data"]), {"deployment", "opencode"})

    def test_open_uses_loopback_stock_ui_and_refuses_unhealthy_service(self):
        opened = []
        self.deploy.results["status"] = {"ok": True, "healthy": True}
        code, out, _ = self.run_cli(
            ["open", "--json"], open_url=lambda url: opened.append(url) or True
        )
        self.assertEqual(code, 0)
        self.assertEqual(opened, [CLI.UI_URL])
        self.assertEqual(json.loads(out)["data"]["url"], "http://127.0.0.1:3000")

        opened.clear()
        self.deploy.results["status"] = {"ok": True, "healthy": False}
        code, out, _ = self.run_cli(
            ["open", "--json"], open_url=lambda url: opened.append(url) or True
        )
        self.assertEqual(code, 1)
        self.assertEqual(opened, [])
        self.assertFalse(json.loads(out)["ok"])

    def test_last_returns_newest_turn_with_timeline_url(self):
        url = "http://127.0.0.1:3000/project/local/traces/trace-last?view=timeline"
        self.deploy.results["latest_trace"] = {
            "ok": True,
            "trace": {
                "traceId": "trace-last",
                "label": "Audit my kem observe skill",
                "startTime": "2026-11-25T06:32:40.394Z",
                "durationMs": 40710,
                "tokens": 50000,
                "sessionId": "ses_test",
                "uiUrl": url,
            },
        }
        code, out, _ = self.run_cli(
            ["last", "--since", "2026-11-01T00:00:00Z", "--json"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.calls,
            [("deploy", "latest_trace", ("2026-11-01T00:00:00Z", None), {})],
        )
        trace = json.loads(out)["data"]["trace"]
        self.assertEqual(trace["traceId"], "trace-last")
        self.assertEqual(trace["uiUrl"], url)

    def test_last_with_session_forwards_the_session_filter(self):
        self.deploy.results["latest_trace"] = {
            "ok": True,
            "session": "ses_lead",
            "trace": {
                "traceId": "trace-lead",
                "sessionId": "ses_lead",
                "startTime": "2026-11-25T06:32:40.394Z",
                "uiUrl": "http://127.0.0.1:3000/project/local/traces/trace-lead?view=timeline",
            },
        }
        code, out, _ = self.run_cli(
            ["last", "--since", "2026-11-01T00:00:00Z", "--session", "ses_lead", "--json"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.calls,
            [("deploy", "latest_trace", ("2026-11-01T00:00:00Z", "ses_lead"), {})],
        )
        self.assertEqual(json.loads(out)["data"]["trace"]["traceId"], "trace-lead")

    def test_last_with_unmatched_session_reports_failure(self):
        self.deploy.results["latest_trace"] = {
            "ok": False,
            "session": "ses_missing",
            "reason": "no opencode.turn trace found for session ses_missing in the lookback window",
        }
        code, out, _ = self.run_cli(["last", "--session", "ses_missing", "--json"])
        self.assertNotEqual(code, 0)
        self.assertFalse(json.loads(out)["ok"])
        self.assertIn("ses_missing", out)

    def test_last_rejects_a_non_plain_session_id(self):
        code, out, _ = self.run_cli(["last", "--session", "bad\nid", "--json"])
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(out)["ok"])
        self.assertEqual(self.calls, [])

    def test_open_session_and_trace_are_mutually_exclusive(self):
        code, out, _ = self.run_cli(
            ["open", "--session", "ses_lead", "--trace", "trace-9", "--json"]
        )
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(out)["ok"])
        self.assertEqual(self.calls, [])

    def test_open_session_opens_that_sessions_newest_trace(self):
        url = "http://127.0.0.1:3000/project/local/traces/trace-lead?view=timeline"
        self.deploy.results["status"] = {"ok": True, "healthy": True}
        self.deploy.results["latest_trace"] = {
            "ok": True,
            "session": "ses_lead",
            "trace": {"traceId": "trace-lead", "uiUrl": url},
        }
        opened = []
        code, out, _ = self.run_cli(
            ["open", "--session", "ses_lead", "--json"],
            open_url=lambda target: opened.append(target) or True,
        )
        self.assertEqual(code, 0)
        self.assertEqual(opened, [url])
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[1][1], "latest_trace")
        self.assertEqual(self.calls[1][2][1], "ses_lead")

    def test_episodes_dispatches_skill_trace_and_since_filters(self):
        self.deploy.results["episodes"] = {
            "ok": True,
            "skill": "browser",
            "episodes": [{"skill": "browser", "anchor": "skill-tool"}],
        }
        code, out, _ = self.run_cli(
            [
                "episodes",
                "--since", "2026-11-01T00:00:00Z",
                "--skill", "browser",
                "--trace", "trace-1",
                "--json",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.calls,
            [("deploy", "episodes", ("2026-11-01T00:00:00Z", "browser", "trace-1"), {})],
        )
        self.assertEqual(json.loads(out)["data"]["episodes"][0]["skill"], "browser")

    def test_episodes_rejects_bad_skill_id(self):
        code, out, _ = self.run_cli(["episodes", "--skill", "bad skill", "--json"])
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(out)["ok"])
        self.assertEqual(self.calls, [])

    def test_score_dispatches_caller_supplied_value(self):
        self.deploy.results["record_score"] = {
            "ok": True,
            "score": {"id": "score-1", "name": "verification", "value": 1.0},
        }
        code, out, _ = self.run_cli(
            [
                "score", "--trace", "trace-1", "--name", "verification",
                "--value", "1", "--comment", "test suite passed",
                "--skill", "browser", "--json",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.calls,
            [("deploy", "record_score", ("trace-1", "verification", 1.0, "test suite passed", "browser", None), {"allow_duplicate": True})],
        )
        self.assertEqual(json.loads(out)["data"]["score"]["id"], "score-1")

    def test_score_rejects_nonfinite_value_before_dispatch(self):
        code, _, _ = self.run_cli(
            [
                "score", "--trace", "trace-1", "--name", "verification",
                "--value", "nan", "--comment", "check ran", "--json",
            ]
        )
        self.assertEqual(code, 2)
        self.assertEqual(self.calls, [])

    def test_diff_whole_trace_excludes_root_and_adds_duration_delta(self):
        _root_a, rows_a, _root_b, rows_b = self._install_traces()
        self.diff_fake.result = {
            "steps": [
                {
                    "index": 0,
                    "status": "equal",
                    "aIndex": 0,
                    "bIndex": 0,
                    "key": {"type": "GENERATION", "name": "opencode.generation"},
                }
            ],
            "firstDivergence": None,
            "deltas": {
                "tokens": {"a": 150, "b": 120, "delta": -30},
                "tools": {"a": 1, "b": 2, "delta": 1},
                "errors": {"a": 0, "b": 0, "delta": 0},
            },
        }
        code, out, _ = self.run_cli(
            ["diff", "--trace", "trace-a", "--trace", "trace-b", "--json"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.names(self.calls),
            ["deploy.fetch_trace_rows", "deploy.fetch_trace_rows", "diff.align_steps"],
        )
        self.assertEqual(self.calls[0][2], ("trace-a",))
        self.assertEqual(self.calls[1][2], ("trace-b",))
        self.assertEqual(self.calls[2][2], (rows_a[1:], rows_b[1:]))
        data = json.loads(out)["data"]
        self.assertTrue(data["ok"])
        self.assertEqual(
            data["traces"],
            [
                {"traceId": "trace-a", "durationMs": 40000, "durationBasis": "root"},
                {"traceId": "trace-b", "durationMs": 30000, "durationBasis": "root"},
            ],
        )
        self.assertEqual(
            data["scope"],
            {
                "skill": None,
                "episodesFoundPerTrace": [None, None],
                "firstEpisodeOnly": False,
                "spanBasis": "whole trace",
            },
        )
        self.assertEqual(data["alignment"]["steps"], self.diff_fake.result["steps"])
        self.assertEqual(
            data["alignment"]["deltas"]["duration"],
            {"a": 40000, "b": 30000, "delta": -10000},
        )
        self.assertEqual(
            data["alignment"]["deltas"]["tokens"], {"a": 150, "b": 120, "delta": -30}
        )

    def test_diff_scoped_skill_counts_episodes_and_uses_scoped_duration(self):
        root_a, rows_a, root_b, rows_b = self._install_traces()
        scoped_a = [
            {
                "id": "tool-skill-a",
                "type": "TOOL",
                "name": "skill",
                "startTime": "2026-11-25T11:58:05.000Z",
                "endTime": "2026-11-25T11:58:09.000Z",
            },
            {
                "id": "gen-browser-a",
                "type": "GENERATION",
                "name": "opencode.generation",
                "startTime": "2026-11-25T11:58:10.000Z",
                "endTime": "2026-11-25T11:58:15.000Z",
                "usageDetails": {"total": 100},
            },
        ]
        scoped_b = [
            {
                "id": "gen-browser-b",
                "type": "GENERATION",
                "name": "opencode.generation",
                "startTime": "2026-11-25T12:00:05.000Z",
                "endTime": "2026-11-25T12:00:12.000Z",
                "usageDetails": {"total": 80},
            }
        ]
        self.deploy.segment_fixtures = {
            "trace-a": [{"skill": "browser"}, {"skill": None}, {"skill": "browser"}],
            "trace-b": [{"skill": "browser"}],
        }
        self.deploy.scoped_fixtures = {
            ("trace-a", "browser"): scoped_a,
            ("trace-b", "browser"): scoped_b,
        }
        code, out, _ = self.run_cli(
            [
                "diff", "--trace", "trace-a", "--trace", "trace-b",
                "--skill", "browser", "--json",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.names(self.calls),
            [
                "deploy.fetch_trace_rows",
                "deploy.fetch_trace_rows",
                "deploy._segment_episodes",
                "deploy._segment_episodes",
                "deploy.scoped_rows",
                "deploy.scoped_rows",
                "diff.align_steps",
            ],
        )
        self.assertEqual(self.calls[4][2], (root_a, rows_a, "browser"))
        self.assertEqual(self.calls[5][2], (root_b, rows_b, "browser"))
        self.assertEqual(self.calls[6][2], (scoped_a, scoped_b))
        data = json.loads(out)["data"]
        self.assertEqual(
            data["scope"],
            {
                "skill": "browser",
                "episodesFoundPerTrace": [2, 1],
                "firstEpisodeOnly": True,
                "spanBasis": "inferred anchor span (anchor to next anchor or turn end); "
                "includes trailing same-turn work after the skill step",
            },
        )
        self.assertEqual(
            data["traces"],
            [
                {
                    "traceId": "trace-a",
                    "durationMs": 10000,
                    "durationBasis": "scoped-rows",
                },
                {
                    "traceId": "trace-b",
                    "durationMs": 7000,
                    "durationBasis": "scoped-rows",
                },
            ],
        )
        self.assertEqual(
            data["alignment"]["deltas"]["duration"],
            {"a": 10000, "b": 7000, "delta": -3000},
        )

    def test_diff_absent_skill_is_error_envelope_without_alignment(self):
        self._install_traces()
        self.deploy.segment_fixtures = {
            "trace-a": [],
            "trace-b": [{"skill": "browser"}],
        }
        self.deploy.scoped_fixtures = {
            ("trace-a", "browser"): RuntimeError(
                "skill 'browser' not found in trace 'trace-a'"
            )
        }
        code, out, _ = self.run_cli(
            [
                "diff", "--trace", "trace-a", "--trace", "trace-b",
                "--skill", "browser", "--json",
            ]
        )
        self.assertEqual(code, 1)
        self.assertNotIn("diff.align_steps", self.names(self.calls))
        self.assertEqual(self.names(self.calls).count("deploy.scoped_rows"), 1)
        envelope = json.loads(out)
        self.assertFalse(envelope["ok"])
        self.assertEqual(envelope["exit"], 1)
        self.assertIn("not found in trace 'trace-a'", envelope["error"])
        self.assertFalse(envelope["data"]["ok"])
        self.assertIsNone(envelope["data"]["alignment"])
        self.assertEqual(
            envelope["data"]["scope"],
            {
                "skill": "browser",
                "episodesFoundPerTrace": [0, 1],
                "firstEpisodeOnly": True,
                "spanBasis": "inferred anchor span (anchor to next anchor or turn end); "
                "includes trailing same-turn work after the skill step",
            },
        )
        self.assertEqual(
            envelope["data"]["traces"],
            [
                {
                    "traceId": "trace-a",
                    "durationMs": None,
                    "durationBasis": "unavailable",
                },
                {
                    "traceId": "trace-b",
                    "durationMs": None,
                    "durationBasis": "unavailable",
                },
            ],
        )

    def test_diff_absent_skill_second_trace_keeps_earlier_scoped_duration(self):
        self._install_traces()
        scoped_a = [
            {
                "id": "gen-browser-a",
                "type": "GENERATION",
                "name": "opencode.generation",
                "startTime": "2026-11-25T11:58:10.000Z",
                "endTime": "2026-11-25T11:58:15.000Z",
                "usageDetails": {"total": 100},
            }
        ]
        self.deploy.segment_fixtures = {
            "trace-a": [{"skill": "browser"}],
            "trace-b": [],
        }
        self.deploy.scoped_fixtures = {
            ("trace-a", "browser"): scoped_a,
            ("trace-b", "browser"): RuntimeError(
                "skill 'browser' not found in trace 'trace-b'"
            ),
        }
        code, out, _ = self.run_cli(
            [
                "diff", "--trace", "trace-a", "--trace", "trace-b",
                "--skill", "browser", "--json",
            ]
        )
        self.assertEqual(code, 1)
        self.assertNotIn("diff.align_steps", self.names(self.calls))
        envelope = json.loads(out)
        self.assertFalse(envelope["data"]["ok"])
        self.assertIsNone(envelope["data"]["alignment"])
        self.assertEqual(
            envelope["data"]["scope"],
            {
                "skill": "browser",
                "episodesFoundPerTrace": [1, 0],
                "firstEpisodeOnly": True,
                "spanBasis": "inferred anchor span (anchor to next anchor or turn end); "
                "includes trailing same-turn work after the skill step",
            },
        )
        self.assertEqual(
            envelope["data"]["traces"],
            [
                {
                    "traceId": "trace-a",
                    "durationMs": 5000,
                    "durationBasis": "scoped-rows",
                },
                {
                    "traceId": "trace-b",
                    "durationMs": None,
                    "durationBasis": "unavailable",
                },
            ],
        )

    def test_diff_requires_exactly_two_valid_traces_and_valid_skill(self):
        self._install_traces()
        for argv in (
            ["diff", "--trace", "trace-a", "--json"],
            [
                "diff", "--trace", "trace-a", "--trace", "trace-b",
                "--trace", "trace-a", "--json",
            ],
            ["diff", "--trace", "bad trace", "--trace", "trace-b", "--json"],
            [
                "diff", "--trace", "trace-a", "--trace", "trace-b",
                "--skill", "bad skill", "--json",
            ],
        ):
            with self.subTest(argv=argv):
                self.calls.clear()
                code, out, _ = self.run_cli(argv)
                self.assertEqual(code, 2)
                self.assertFalse(json.loads(out)["ok"])
                self.assertEqual(self.calls, [])

    def test_diff_without_timestamps_uses_none_duration(self):
        root_a, rows_a, root_b, rows_b = self._install_traces()
        root_a = {key: value for key, value in root_a.items() if key != "endTime"}
        root_b = {key: value for key, value in root_b.items() if key != "endTime"}
        self.deploy.trace_fixtures = {
            "trace-a": (root_a, [root_a, *rows_a[1:]]),
            "trace-b": (root_b, [root_b, *rows_b[1:]]),
        }
        code, out, _ = self.run_cli(
            ["diff", "--trace", "trace-a", "--trace", "trace-b", "--json"]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)["data"]
        self.assertEqual(
            data["traces"],
            [
                {"traceId": "trace-a", "durationMs": None, "durationBasis": "root"},
                {"traceId": "trace-b", "durationMs": None, "durationBasis": "root"},
            ],
        )
        self.assertNotIn("duration", data["alignment"]["deltas"])

    def test_diff_scoped_rows_without_timestamps_uses_root_fallback(self):
        self._install_traces()
        scoped_a = [
            {
                "id": "gen-browser-a",
                "type": "GENERATION",
                "name": "opencode.generation",
                "usageDetails": {"total": 100},
            }
        ]
        scoped_b = [
            {
                "id": "gen-browser-b",
                "type": "GENERATION",
                "name": "opencode.generation",
                "usageDetails": {"total": 80},
            }
        ]
        self.deploy.segment_fixtures = {
            "trace-a": [{"skill": "browser"}],
            "trace-b": [{"skill": "browser"}],
        }
        self.deploy.scoped_fixtures = {
            ("trace-a", "browser"): scoped_a,
            ("trace-b", "browser"): scoped_b,
        }
        code, out, _ = self.run_cli(
            [
                "diff", "--trace", "trace-a", "--trace", "trace-b",
                "--skill", "browser", "--json",
            ]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)["data"]
        self.assertEqual(
            data["traces"],
            [
                {
                    "traceId": "trace-a",
                    "durationMs": 40000,
                    "durationBasis": "root-fallback",
                },
                {
                    "traceId": "trace-b",
                    "durationMs": 30000,
                    "durationBasis": "root-fallback",
                },
            ],
        )
        self.assertTrue(data["scope"]["firstEpisodeOnly"])
        self.assertEqual(
            data["scope"]["spanBasis"],
            "inferred anchor span (anchor to next anchor or turn end); "
            "includes trailing same-turn work after the skill step",
        )
        self.assertEqual(
            data["alignment"]["deltas"]["duration"],
            {"a": 40000, "b": 30000, "delta": -10000},
        )

    def test_evaluate_dispatches_run_check_and_records_score(self):
        self.deploy.results["record_score"] = {
            "ok": True,
            "score": {"id": "score-1", "name": "verification", "value": 1.0},
        }
        code, out, _ = self.run_cli(
            [
                "evaluate", "--skill", "browser", "--trace", "trace-1",
                "--observation", "obs-1", "--json",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.names(self.calls),
            ["evaluate.load_registry", "evaluate.run_check", "deploy.record_score"],
        )
        self.assertEqual(
            self.calls[1][2], ("browser", self.evaluate_fake.registry)
        )
        self.assertEqual(
            self.calls[2][2],
            ("trace-1", "verification", 1.0, "check: fake :: ok", "browser", "obs-1"),
        )
        self.assertEqual(self.calls[2][3], {"allow_duplicate": False})
        data = json.loads(out)["data"]
        self.assertEqual(data["score"]["id"], "score-1")
        self.assertEqual(
            data["check"],
            {
                "value": 1.0,
                "comment": "check: fake :: ok",
                "detail": "exit 0",
                "command": ["python3", "-m", "unittest"],
                "cwd": ".",
                "timeoutSeconds": 30,
                "scoreName": "verification",
            },
        )

    def test_evaluate_force_passes_allow_duplicate_true(self):
        self.deploy.results["record_score"] = {
            "ok": True,
            "score": {"id": "score-2", "name": "verification", "value": 1.0},
        }
        code, out, _ = self.run_cli(
            [
                "evaluate", "--skill", "browser", "--trace", "trace-1",
                "--force", "--json",
            ]
        )
        self.assertEqual(code, 0)
        record_calls = [call for call in self.calls if call[1] == "record_score"]
        self.assertEqual(len(record_calls), 1)
        self.assertEqual(record_calls[0][3], {"allow_duplicate": True})
        self.assertEqual(json.loads(out)["data"]["score"]["id"], "score-2")

    def test_evaluate_uses_registry_score_name_when_result_omits_it(self):
        self.evaluate_fake.registry = {
            "browser": {"command": ["check-x"], "scoreName": "browser-check"}
        }
        self.evaluate_fake.result = {
            "value": 0.0,
            "comment": "check: check-x (exit 1) :: ",
            "detail": "exit 1",
        }
        self.deploy.results["record_score"] = {
            "ok": True,
            "score": {"id": "score-3", "name": "browser-check", "value": 0.0},
        }
        code, out, _ = self.run_cli(
            ["evaluate", "--skill", "browser", "--trace", "trace-1", "--json"]
        )
        self.assertEqual(code, 0)
        record_calls = [call for call in self.calls if call[1] == "record_score"]
        self.assertEqual(record_calls[0][2][1], "browser-check")
        self.assertEqual(
            json.loads(out)["data"]["check"]["scoreName"], "browser-check"
        )

    def test_evaluate_defaults_score_name_to_verification(self):
        self.evaluate_fake.registry = {"browser": {"command": ["check-x"]}}
        self.evaluate_fake.result = {"value": 1.0, "comment": "check: check-x :: ok"}
        code, out, _ = self.run_cli(
            ["evaluate", "--skill", "browser", "--trace", "trace-1", "--json"]
        )
        self.assertEqual(code, 0)
        record_calls = [call for call in self.calls if call[1] == "record_score"]
        self.assertEqual(record_calls[0][2][1], "verification")
        self.assertEqual(
            json.loads(out)["data"]["check"]["scoreName"], "verification"
        )

    def test_evaluate_unknown_skill_exits_three_without_recording(self):
        self.evaluate_fake.registry = {"other": {"command": ["check-x"]}}
        code, out, _ = self.run_cli(
            ["evaluate", "--skill", "browser", "--trace", "trace-1", "--json"]
        )
        self.assertEqual(code, 3)
        self.assertEqual(
            self.names(self.calls),
            ["evaluate.load_registry", "evaluate.run_check"],
        )
        envelope = json.loads(out)
        self.assertFalse(envelope["ok"])
        self.assertEqual(envelope["exit"], 3)
        self.assertIn("skill is not registered: browser", envelope["error"])

    def test_evaluate_duplicate_refusal_surfaces_as_runtime_envelope(self):
        self.deploy.exceptions["record_score"] = RuntimeError(
            "duplicate score already recorded for traceId=trace-1"
        )
        code, out, _ = self.run_cli(
            ["evaluate", "--skill", "browser", "--trace", "trace-1", "--json"]
        )
        self.assertEqual(code, 1)
        record_calls = [call for call in self.calls if call[1] == "record_score"]
        self.assertEqual(len(record_calls), 1)
        self.assertEqual(record_calls[0][3], {"allow_duplicate": False})
        envelope = json.loads(out)
        self.assertFalse(envelope["ok"])
        self.assertIn("duplicate score", envelope["error"])

    def test_evaluate_rejects_bad_trace_before_loading_registry(self):
        code, out, _ = self.run_cli(
            ["evaluate", "--skill", "browser", "--trace", "bad trace", "--json"]
        )
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(out)["ok"])
        self.assertEqual(self.calls, [])

    def test_open_trace_opens_specific_trace_timeline(self):
        self.deploy.results["status"] = {"ok": True, "healthy": True}
        opened = []
        code, out, _ = self.run_cli(
            ["open", "--trace", "trace-9", "--json"],
            open_url=lambda target: opened.append(target) or True,
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            opened,
            ["http://127.0.0.1:3000/project/local/traces/trace-9?view=timeline"],
        )
        self.assertEqual(self.names(self.calls), ["deploy.status"])
        self.assertEqual(json.loads(out)["data"]["trace"]["traceId"], "trace-9")

    def test_open_last_and_trace_are_mutually_exclusive(self):
        code, out, _ = self.run_cli(["open", "--last", "--trace", "trace-9", "--json"])
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(out)["ok"])
        self.assertEqual(self.calls, [])

    def test_last_text_output_is_a_readable_timeline_pointer(self):
        url = "http://127.0.0.1:3000/project/local/traces/trace-last?view=timeline"
        self.deploy.results["latest_trace"] = {
            "ok": True,
            "trace": {
                "traceId": "trace-last",
                "label": "Audit my kem observe skill",
                "startTime": "2026-11-25T06:32:40.394Z",
                "durationMs": 40710,
                "tokens": 50000,
                "sessionId": "ses_test",
                "uiUrl": url,
            },
        }
        code, out, _ = self.run_cli(["last"])
        self.assertEqual(code, 0)
        self.assertIn("40.71s", out)
        self.assertIn("50,000 tokens", out)
        self.assertIn("Audit my kem observe skill", out)
        self.assertIn(url, out)

    def test_open_last_opens_the_trace_timeline_not_the_project_home(self):
        url = "http://127.0.0.1:3000/project/local/traces/trace-last?view=timeline"
        self.deploy.results["status"] = {"ok": True, "healthy": True}
        self.deploy.results["latest_trace"] = {
            "ok": True,
            "trace": {"traceId": "trace-last", "uiUrl": url},
        }
        opened = []
        code, out, _ = self.run_cli(
            ["open", "--last", "--json"],
            open_url=lambda target: opened.append(target) or True,
        )
        self.assertEqual(code, 0)
        self.assertEqual(opened, [url])
        data = json.loads(out)["data"]
        self.assertEqual(data["url"], url)
        self.assertEqual(data["trace"]["traceId"], "trace-last")

    def test_verify_runs_nonce_prompt_then_v2_proof_with_bounded_since(self):
        prompts = []
        self.deploy.results["verify_observations"] = {
            "ok": True,
            "traceIds": ["trace-1"],
            "uiUrls": ["http://127.0.0.1:3000/project/local/traces/trace-1"],
        }
        with mock.patch.object(CLI.time, "sleep") as sleep:
            code, out, _ = self.run_cli(
                [
                    "verify",
                    "--nonce",
                    "nonce_123",
                    "--since",
                    "2026-11-25T10:00:00Z",
                    "--json",
                ],
                run_prompt=lambda prompt: prompts.append(prompt) or {"ok": True},
            )
        self.assertEqual(code, 0)
        sleep.assert_not_called()
        self.assertEqual(prompts, ["Reply with exactly: kem-lf-verify-nonce_123"])
        self.assertEqual(self.names(self.calls), ["deploy.verify_observations"])
        self.assertEqual(
            self.calls[0][2],
            ("nonce_123", "2026-11-25T10:00:00Z"),
        )
        self.assertEqual(json.loads(out)["data"]["proof"]["traceIds"], ["trace-1"])

    def test_verify_retries_once_after_async_ingestion_without_repeating_prompt(self):
        prompts = []
        proofs = iter([
            {"ok": False, "error": "trace not ingested yet"},
            {"ok": True, "traceIds": ["trace-late"]},
        ])

        def verify_observations(nonce, since):
            self.calls.append(("deploy", "verify_observations", (nonce, since), {}))
            return next(proofs)

        self.deploy.verify_observations = verify_observations
        now = [0.0]

        def sleep(seconds):
            now[0] += seconds

        with mock.patch.object(CLI.time, "monotonic", side_effect=lambda: now[0]), mock.patch.object(
            CLI.time, "sleep", side_effect=sleep
        ) as sleep_mock:
            code, out, _ = self.run_cli(
                ["verify", "--nonce", "nonce_late", "--json"],
                run_prompt=lambda prompt: prompts.append(prompt) or {"ok": True},
            )
        self.assertEqual(code, 0)
        self.assertEqual(prompts, ["Reply with exactly: kem-lf-verify-nonce_late"])
        self.assertEqual(self.names(self.calls), [
            "deploy.verify_observations",
            "deploy.verify_observations",
        ])
        sleep_mock.assert_called_once_with(1)
        self.assertEqual(json.loads(out)["data"]["proof"]["traceIds"], ["trace-late"])

    def test_verify_timeout_preserves_last_proof_and_returns_runtime_exit(self):
        prompts = []
        last_proof = {"ok": False, "error": "trace still absent", "attempt": 30}
        self.deploy.results["verify_observations"] = last_proof
        now = [0.0]

        def sleep(seconds):
            now[0] += seconds

        with mock.patch.object(CLI.time, "monotonic", side_effect=lambda: now[0]), mock.patch.object(
            CLI.time, "sleep", side_effect=sleep
        ) as sleep_mock:
            code, out, _ = self.run_cli(
                ["verify", "--nonce", "nonce_timeout", "--json"],
                run_prompt=lambda prompt: prompts.append(prompt) or {"ok": True},
            )
        self.assertEqual(code, 1)
        self.assertEqual(prompts, ["Reply with exactly: kem-lf-verify-nonce_timeout"])
        proof_calls = [call for call in self.calls if call[1] == "verify_observations"]
        self.assertEqual(len(proof_calls), 30)
        self.assertEqual(sleep_mock.call_count, 30)
        envelope = json.loads(out)
        self.assertEqual(envelope["exit"], 1)
        self.assertEqual(envelope["data"]["attempts"], 30)
        self.assertEqual(envelope["data"]["lastProof"], last_proof)
        self.assertIn("timed out", envelope["error"])
        self.assertNotIn("Traceback", out)

    def test_verify_generates_nonce_and_default_since(self):
        code, out, _ = self.run_cli(["verify", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)["data"]
        self.assertRegex(data["nonce"], r"^[A-Za-z0-9_-]+$")
        self.assertTrue(data["since"].endswith("Z"))
        self.assertIn(data["nonce"], self.calls[0][2][0])

    def test_missing_opencode_binary_is_unconfigured_exit_three(self):
        def missing(_prompt):
            raise FileNotFoundError("opencode executable not found")

        code, out, _ = self.run_cli(["verify", "--json"], run_prompt=missing)
        self.assertEqual(code, 3)
        self.assertEqual(self.calls, [])
        self.assertEqual(json.loads(out)["exit"], 3)

    def test_runtime_exception_is_enveloped_without_traceback(self):
        self.deploy.exceptions["up"] = RuntimeError("compose failed")
        code, out, _ = self.run_cli(["up", "--json"])
        self.assertEqual(code, 1)
        envelope = json.loads(out)
        self.assertEqual(envelope["error"], "compose failed")
        self.assertNotIn("Traceback", out)

    def test_exception_exit_code_is_honored_without_traceback(self):
        class OpenCodeError(RuntimeError):
            exit_code = 3

        self.opencode.exceptions["configure"] = OpenCodeError("OpenCode tracing is unconfigured")
        code, out, _ = self.run_cli(["enable", "--json"])
        self.assertEqual(code, 3)
        envelope = json.loads(out)
        self.assertEqual(envelope["exit"], 3)
        self.assertEqual(envelope["error"], "OpenCode tracing is unconfigured")
        self.assertNotIn("Traceback", out)

    def test_json_and_text_output_redact_keys_and_environment_values(self):
        self.deploy.results["status"] = {
            "ok": True,
            "healthy": True,
            "publicKey": "pk-result",
            "nested": {"secretKey": "sk-result"},
            "message": "environment secret is sk-env; raw key sk-lf-raw123",
        }
        self.opencode.results["status"] = {
            "ok": True,
            "LANGFUSE_SECRET_KEY": "sk-env",
        }
        with mock.patch.dict(
            os.environ,
            {"LANGFUSE_PUBLIC_KEY": "pk-env", "LANGFUSE_SECRET_KEY": "sk-env"},
        ):
            code, out, _ = self.run_cli(["status", "--json"])
            self.assertEqual(code, 0)
            for secret in ("pk-result", "sk-result", "pk-env", "sk-env", "sk-lf-raw123"):
                self.assertNotIn(secret, out)
            self.assertIn("[REDACTED]", out)

            code, out, _ = self.run_cli(["status"])
            self.assertEqual(code, 0)
            for secret in ("pk-result", "sk-result", "pk-env", "sk-env", "sk-lf-raw123"):
                self.assertNotIn(secret, out)

    def test_diff_and_evaluate_missing_modules_exit_three(self):
        for argv in (
            ["diff", "--trace", "trace-a", "--trace", "trace-b", "--json"],
            ["evaluate", "--skill", "browser", "--trace", "trace-1", "--json"],
        ):
            with self.subTest(argv=argv):
                self.calls.clear()
                stdout = io.StringIO()
                with mock.patch.object(
                    CLI,
                    "_load_module",
                    side_effect=CLI.CliError(3, "missing module"),
                ):
                    code = CLI.main(
                        argv,
                        deploy=self.deploy,
                        opencode=self.opencode,
                        evaluate=None,
                        diff=None,
                        stdout=stdout,
                        stderr=io.StringIO(),
                    )
                self.assertEqual(code, 3)
                self.assertEqual(json.loads(stdout.getvalue())["exit"], 3)
                self.assertEqual(self.calls, [])

    def test_harness_flag_forwards_for_last_open_and_episodes(self):
        self.deploy.results["latest_trace"] = {
            "ok": True,
            "trace": {
                "traceId": "trace-pi",
                "uiUrl": "http://127.0.0.1:3000/project/local/traces/trace-pi?view=timeline",
            },
        }
        self.deploy.results["episodes"] = {"ok": True, "episodes": []}
        self.deploy.results["status"] = {"healthy": True, "ready": True, "status": "ok"}

        code, stdout, _ = self.run_cli(
            ["last", "--since", "2026-11-01T00:00:00Z", "--harness", "pi", "--json"]
        )
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(stdout)["ok"])
        self.assertEqual(
            self.calls[-1],
            ("deploy", "latest_trace", ("2026-11-01T00:00:00Z", None), {"harness": "pi"}),
        )

        code, _, _ = self.run_cli(["open", "--last", "--harness", "agy", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(self.calls[-1][1], "latest_trace")
        self.assertEqual(self.calls[-1][3], {"harness": "agy"})

        code, _, _ = self.run_cli(
            ["episodes", "--since", "2026-11-01T00:00:00Z", "--harness", "all", "--json"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.calls[-1],
            ("deploy", "episodes", ("2026-11-01T00:00:00Z", None, None), {"harness": "all"}),
        )

    def test_context_help_lists_actions_and_options(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "context", "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = " ".join(proc.stdout.split())
        for phrase in ("last", "history", "diff", "details", "--session", "--limit", "--json"):
            self.assertIn(phrase, text)

    def test_context_actions_return_json_shapes_on_temp_ledger(self):
        older = _context_row(
            "2026-12-22T10:00:00.000Z",
            "ses-a",
            100,
            skills=[{"name": "alpha", "tokens": 5}],
            tools=[{"name": "read", "tokens": 3, "bucket": "systemTools"}],
        )
        newer = _context_row(
            "2026-12-22T10:05:00.000Z",
            "ses-a",
            150,
            skills=[{"name": "alpha", "tokens": 9}],
            tools=[
                {"name": "read", "tokens": 3, "bucket": "systemTools"},
                {"name": "mcp__srv__x", "tokens": 4, "bucket": "mcpTools"},
            ],
        )
        self.write_context_ledger(older, newer)
        for argv in (
            ["context", "last", "--json"],
            ["--json", "context", "last"],
        ):
            with self.subTest(argv=argv):
                code, out, _ = self.run_cli(argv)
                self.assertEqual(code, 0)
                envelope = json.loads(out)
                self.assertTrue(envelope["ok"])
                self.assertEqual(envelope["command"], "context")
                self.assertEqual(envelope["exit"], 0)
                data = envelope["data"]
                self.assertTrue(data["ok"])
                self.assertEqual(data["action"], "last")
                self.assertEqual(data["ledger"], self.ledger_path)
                self.assertIsNone(data["session"])
                self.assertEqual(data["record"]["usedTokens"], 150)
                self.assertIn("categories", data["record"])
                self.assertIn("details", data["record"])
                self.assertEqual(self.calls, [])

        code, out, _ = self.run_cli(["context", "history", "--limit", "1", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)["data"]
        self.assertEqual(data["action"], "history")
        self.assertEqual(data["limit"], 1)
        self.assertEqual(data["count"], 1)
        self.assertIsNone(data["session"])
        self.assertEqual(data["rows"][0]["usedTokens"], 150)
        self.assertNotIn("details", data["rows"][0])

        code, out, _ = self.run_cli(["context", "details", "--session", "ses-a", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)["data"]
        self.assertEqual(data["action"], "details")
        self.assertEqual(data["session"], "ses-a")
        self.assertEqual(data["record"]["sessionId"], "ses-a")
        self.assertEqual(data["record"]["details"]["skills"][0]["tokens"], 9)

        code, out, _ = self.run_cli(["context", "diff", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)["data"]
        self.assertEqual(data["action"], "diff")
        self.assertEqual(data["session"], "ses-a")
        self.assertEqual(data["from"]["usedTokens"], 100)
        self.assertEqual(data["to"]["usedTokens"], 150)
        self.assertEqual(data["deltas"]["skills"], 0)
        self.assertEqual(
            data["changed"]["skills"],
            [{"name": "alpha", "delta": 4, "status": "changed"}],
        )
        self.assertEqual(
            data["changed"]["tools"],
            [{"name": "mcp__srv__x", "delta": 4, "status": "added"}],
        )
        self.assertEqual(self.calls, [])

    def test_context_bad_args_exit_two(self):
        self.write_context_ledger(_context_row("2026-12-22T10:00:00.000Z", "ses-a", 100))
        for argv in (
            ["context", "bogus", "--json"],
            ["context", "last", "--limit", "0", "--json"],
            ["context", "last", "--limit", "-1", "--json"],
            ["context", "last", "--limit", "abc", "--json"],
            ["context", "last", "--session", "", "--json"],
            ["context", "last", "--session", "bad id", "--json"],
        ):
            with self.subTest(argv=argv):
                code, out, _ = self.run_cli(argv)
                self.assertEqual(code, 2)
                envelope = json.loads(out)
                self.assertEqual(envelope["exit"], 2)
                self.assertFalse(envelope["ok"])
                self.assertEqual(self.calls, [])

    def test_context_missing_empty_corrupt_and_unknown_session_exit_one(self):
        code, out, _ = self.run_cli(["context", "last", "--json"])
        self.assertEqual(code, 1)
        self.assertIn(self.ledger_path, json.loads(out)["error"])

        Path(self.ledger_path).write_text("", encoding="utf-8")
        code, out, _ = self.run_cli(["context", "history", "--json"])
        self.assertEqual(code, 1)
        self.assertIn("empty", json.loads(out)["error"])

        Path(self.ledger_path).write_text(
            json.dumps(_context_row("2026-12-22T10:00:00.000Z", "ses-a", 100))
            + "\n{bad\n",
            encoding="utf-8",
        )
        code, out, _ = self.run_cli(["context", "last", "--json"])
        self.assertEqual(code, 1)
        self.assertIn(f"{self.ledger_path}:2", json.loads(out)["error"])

        self.write_context_ledger(_context_row("2026-12-22T10:00:00.000Z", "ses-a", 100))
        code, out, _ = self.run_cli(["context", "last", "--session", "ses-missing", "--json"])
        self.assertEqual(code, 1)
        self.assertIn("unknown session", json.loads(out)["error"])
        code, out, _ = self.run_cli(["context", "diff", "--json"])
        self.assertEqual(code, 1)
        self.assertIn("at least two rows", json.loads(out)["error"])

    def test_context_loads_no_deploy_or_opencode_module(self):
        self.write_context_ledger(_context_row("2026-12-22T10:00:00.000Z", "ses-a", 100))
        loaded = []

        def load_only_context(name):
            loaded.append(name)
            if name != "context":
                raise AssertionError(f"unexpected module load: {name}")
            return importlib.import_module(name)

        with mock.patch.object(CLI, "_load_module", side_effect=load_only_context):
            code, out, _ = self.run_cli(
                ["context", "last", "--json"], deploy=None, opencode=None
            )
        self.assertEqual(code, 0)
        self.assertEqual(loaded, ["context"])
        self.assertTrue(json.loads(out)["ok"])

    def test_context_injected_module_is_passed_validated_args(self):
        class FakeContext:
            def __init__(self, calls):
                self.calls = calls

            def run(self, action, session=None, limit=10):
                self.calls.append((action, session, limit))
                return {
                    "ok": True,
                    "action": action,
                    "ledger": "injected",
                    "session": session,
                    "record": {},
                }

        fake_calls = []
        code, out, _ = self.run_cli(
            ["context", "details", "--session", "ses-x", "--limit", "5", "--json"],
            context=FakeContext(fake_calls),
        )
        self.assertEqual(code, 0)
        self.assertEqual(fake_calls, [("details", "ses-x", 5)])
        self.assertEqual(json.loads(out)["data"]["ledger"], "injected")
        self.assertEqual(self.calls, [])

    def test_context_non_json_summary_is_readable(self):
        older = _context_row("2026-12-22T10:00:00.000Z", "ses-a", 100)
        newer = _context_row("2026-12-22T10:05:00.000Z", "ses-a", 150)
        self.write_context_ledger(older, newer)
        code, out, _ = self.run_cli(["context", "last"])
        self.assertEqual(code, 0)
        self.assertIn("context last", out)
        self.assertIn("150/1000", out)
        self.assertIn("systemPrompt", out)
        code, out, _ = self.run_cli(["context", "diff"])
        self.assertEqual(code, 0)
        self.assertIn("from 2026-12-22T10:00:00.000Z", out)
        self.assertIn("deltas:", out)

    def test_harness_flag_rejects_unknown_value(self):
        with self.assertRaises(SystemExit) as ctx:
            self.run_cli(["last", "--harness", "nope", "--json"])
        self.assertEqual(ctx.exception.code, 2)

    def test_missing_sibling_module_returns_json_exit_three(self):
        stdout = io.StringIO()
        with mock.patch.object(
            CLI,
            "_load_module",
            side_effect=CLI.CliError(3, "missing deploy module"),
        ):
            code = CLI.main(
                ["up", "--json"],
                deploy=None,
                opencode=None,
                stdout=stdout,
                stderr=io.StringIO(),
            )
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(stdout.getvalue())["exit"], 3)


if __name__ == "__main__":
    unittest.main()
