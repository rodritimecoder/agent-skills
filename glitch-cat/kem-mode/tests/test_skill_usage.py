"""Control probes for the kem-mode usage counter (skill_usage.py).

Run: python3 glitch-cat/kem-mode/tests/test_skill_usage.py -v

The fixtures mirror the live shapes: a sqlite ``session_part`` table with a
``session_part('tool')`` row whose ``data`` is a ``skill`` tool call keyed by
``state.input.id`` and an epoch-**milliseconds** ``time_created``, plus an
injections jsonl with one ``[kem mode]`` line. The fake skill row carries
``state.status == "error"`` on purpose: an activation counts as an attempt, so
the census must not filter on the status. Plain unittest — pytest is not
installed here — driven through subprocess so the exit codes are asserted.
"""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / "scripts" / "skill_usage.py"

FIXTURE_SKILL = "fixture-skill"
OTHER_SKILL = "other-skill"

# Midday, so a local/UTC date conversion cannot move the row across midnight.
ROW_DAY = "2026-05-04"
OLD_DAY = "2026-03-01"

SCHEMA = """
CREATE TABLE session_part (
    message_id TEXT,
    session_id TEXT,
    ordinal INTEGER,
    type TEXT,
    call_id TEXT,
    time_created INTEGER,
    time_updated INTEGER,
    data TEXT
)
"""


def tool_row(payload: str, day: str) -> tuple:
    stamp = int(datetime.fromisoformat(f"{day}T12:00:00").timestamp() * 1000)
    return (
        "msg-1",
        "ses-1",
        0,
        "tool",
        "call-1",
        stamp,
        stamp,
        payload,
    )


def skill_payload(skill_id: str, status: str = "error") -> str:
    return json.dumps(
        {
            "type": "tool",
            "id": "chatcmpl-tool-fixture",
            "name": "skill",
            "executed": False,
            "state": {"status": status, "input": {"id": skill_id}},
        }
    )


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


def count_for(stdout: str, skill_id: str) -> int:
    """Read the integer count out of the rendered skills table."""
    for line in stdout.splitlines():
        fields = line.split()
        if len(fields) >= 3 and fields[0] == skill_id:
            return int(fields[1])
    raise AssertionError(f"{skill_id} not in report:\n{stdout}")


class SkillUsageTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = self.tmp / "opencode.db"
        self.log = self.tmp / "injections.jsonl"

        connection = sqlite3.connect(self.db)
        connection.execute(SCHEMA)
        connection.executemany(
            "INSERT INTO session_part VALUES (?,?,?,?,?,?,?,?)",
            [
                # A skill activation that failed to load — still an activation.
                tool_row(skill_payload(FIXTURE_SKILL, "error"), ROW_DAY),
                tool_row(skill_payload(OTHER_SKILL, "completed"), OLD_DAY),
                # A different tool call: must never be counted as a skill.
                tool_row(
                    json.dumps({"type": "tool", "name": "read", "state": {"input": {}}}),
                    ROW_DAY,
                ),
                # Truncated JSON shaped like a skill row: skipped, never fatal.
                tool_row('{"type":"tool","name":"skill","state":', ROW_DAY),
            ],
        )
        connection.commit()
        connection.close()

        self.log.write_text(
            json.dumps(
                {
                    "ts": "2026-05-04T12:00:00Z",
                    "sessionless": True,
                    "marker": "[kem mode]",
                }
            )
            + "\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_report(self, *args: str) -> subprocess.CompletedProcess:
        return run("--db", str(self.db), "--log", str(self.log), *args)

    # --- both sections render ---------------------------------------------

    def test_both_sections_render(self) -> None:
        result = self.run_report()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("skills", result.stdout)
        self.assertIn("kem-mode injections", result.stdout)
        self.assertEqual(count_for(result.stdout, FIXTURE_SKILL), 1)
        self.assertEqual(count_for(result.stdout, OTHER_SKILL), 1)
        self.assertIn("2026-05-04", result.stdout)

    def test_skill_gate_is_visible_at_zero(self) -> None:
        # kem-mode has never fired: it must appear as an explicit 0 row.
        result = self.run_report()
        self.assertEqual(count_for(result.stdout, "kem-mode"), 0)

    def test_unparseable_row_is_skipped_not_fatal(self) -> None:
        result = self.run_report()
        self.assertEqual(result.returncode, 0, result.stderr)
        # Three parseable rows total, only two of them skill activations.
        self.assertEqual(count_for(result.stdout, FIXTURE_SKILL), 1)

    # --- filters ------------------------------------------------------------

    def test_skill_filter_shows_only_that_id(self) -> None:
        result = self.run_report("--skill", FIXTURE_SKILL)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(count_for(result.stdout, FIXTURE_SKILL), 1)
        self.assertNotIn(OTHER_SKILL, result.stdout)
        skills_section = result.stdout.split("kem-mode injections", 1)[0]
        self.assertNotIn("kem-mode", skills_section)

    def test_skill_filter_absent_id_reports_zero(self) -> None:
        result = self.run_report("--skill", "never-loaded")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(count_for(result.stdout, "never-loaded"), 0)

    def test_since_cuts_old_activations(self) -> None:
        kept = self.run_report("--since", "2026-05-01")
        self.assertEqual(count_for(kept.stdout, FIXTURE_SKILL), 1)
        self.assertEqual(count_for(kept.stdout, OTHER_SKILL), 0)

        cut = self.run_report("--since", "2026-06-01")
        self.assertEqual(cut.returncode, 0, cut.stderr)
        self.assertEqual(count_for(cut.stdout, FIXTURE_SKILL), 0)
        self.assertEqual(count_for(cut.stdout, OTHER_SKILL), 0)

    def test_since_also_cuts_injections(self) -> None:
        self.assertEqual(
            self.run_report("--since", "2026-05-01", "--expect-injection").returncode,
            0,
        )
        self.assertEqual(
            self.run_report("--since", "2026-06-01", "--expect-injection").returncode,
            1,
        )

    # --- the two gates ------------------------------------------------------

    def test_expect_fixture_skill_passes(self) -> None:
        result = self.run_report("--expect", FIXTURE_SKILL)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_expect_kem_mode_fails(self) -> None:
        result = self.run_report("--expect", "kem-mode")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL", result.stdout)

    def test_expect_injection_passes_with_log(self) -> None:
        result = self.run_report("--expect-injection")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_expect_injection_fails_with_empty_log(self) -> None:
        self.log.write_text("", encoding="utf-8")
        result = self.run_report("--expect-injection")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL", result.stdout)

    # --- missing inputs are clean zeros, not crashes -------------------------

    def test_missing_db_is_clean_zero(self) -> None:
        missing = self.tmp / "no-such.db"
        result = run("--db", str(missing), "--log", str(self.log))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not found", result.stdout)
        self.assertEqual(count_for(result.stdout, "kem-mode"), 0)

    def test_missing_db_still_fails_an_expect_gate(self) -> None:
        missing = self.tmp / "no-such.db"
        result = run("--db", str(missing), "--log", str(self.log), "--expect", "kem-mode")
        self.assertEqual(result.returncode, 1)

    def test_missing_log_is_clean_zero(self) -> None:
        missing = self.tmp / "no-such.jsonl"
        result = run("--db", str(self.db), "--log", str(missing))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not found", result.stdout)
        self.assertIn("kem-mode injections", result.stdout)
        self.assertNotIn("expect", result.stdout)

    def test_missing_log_fails_injection_gate(self) -> None:
        missing = self.tmp / "no-such.jsonl"
        result = run("--db", str(self.db), "--log", str(missing), "--expect-injection")
        self.assertEqual(result.returncode, 1)

    # --- machine-readable contract ------------------------------------------

    def test_json_contract(self) -> None:
        result = self.run_report("--json", "--since", "2026-05-01")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["ok"])
        self.assertEqual(report["since"], "2026-05-01")
        self.assertEqual(report["skills"][FIXTURE_SKILL]["count"], 1)
        self.assertEqual(report["skills"][FIXTURE_SKILL]["last_seen"], ROW_DAY)
        self.assertEqual(report["skills"]["kem-mode"]["count"], 0)
        self.assertEqual(report["skills"]["kem-mode"]["last_seen"], "never")
        self.assertEqual(report["injections"]["count"], 1)
        self.assertTrue(report["db"]["found"])
        self.assertTrue(report["log"]["found"])

    def test_json_gate_failure_sets_ok_false(self) -> None:
        result = self.run_report("--json", "--expect", "kem-mode")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertFalse(report["ok"])
        self.assertFalse(report["expect"]["ok"])
        self.assertEqual(report["expect"]["count"], 0)

    # --- the database handle is read-only by construction --------------------

    def test_open_helper_refuses_writes(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("skill_usage", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)

        connection = module.open_read_only(self.db)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                connection.execute("DELETE FROM session_part")
        finally:
            connection.close()

    # --- exit code 2 is usage, not a verdict ---------------------------------

    def test_usage_error_for_bad_date(self) -> None:
        result = self.run_report("--since", "last tuesday")
        self.assertEqual(result.returncode, 2)

    def test_usage_error_for_unknown_flag(self) -> None:
        self.assertEqual(self.run_report("--nope").returncode, 2)

    def test_usage_error_for_empty_expect(self) -> None:
        self.assertEqual(self.run_report("--expect", "  ").returncode, 2)

    # --- per-harness filtering & breakdown ---------------------------------

    def test_usage_error_for_empty_harness(self) -> None:
        self.assertEqual(self.run_report("--harness", "  ").returncode, 2)

    def test_harness_breakdown_and_gate(self) -> None:
        # Initially log has only a legacy untagged row -> unspecified.
        only_opencode_and_legacy = self.log.read_text(encoding="utf-8") + (
            json.dumps(
                {"ts": "2026-05-05T12:00:00Z", "marker": "[kem mode]", "harness": "opencode"}
            )
            + "\n"
        )
        self.log.write_text(only_opencode_and_legacy, encoding="utf-8")

        fail_agy = self.run_report("--harness", "antigravity", "--expect-injection")
        self.assertEqual(fail_agy.returncode, 1)
        self.assertIn("expect-injection (antigravity): FAIL", fail_agy.stdout)

        # Add an antigravity injection receipt and verify mixed breakdown.
        self.log.write_text(
            only_opencode_and_legacy
            + json.dumps(
                {
                    "ts": "2026-05-06T12:00:00Z",
                    "marker": "[kem mode]",
                    "harness": "antigravity",
                    "session": "ses-1",
                    "kind": "preamble",
                }
            )
            + "\n",
            encoding="utf-8",
        )

        pass_agy = self.run_report("--harness", "antigravity", "--expect-injection")
        self.assertEqual(pass_agy.returncode, 0, pass_agy.stdout + pass_agy.stderr)
        self.assertIn("expect-injection (antigravity): OK — 1 injection(s)", pass_agy.stdout)
        self.assertIn("by harness", pass_agy.stdout)

        json_res = self.run_report("--json", "--harness", "antigravity")
        self.assertEqual(json_res.returncode, 0, json_res.stderr)
        report = json.loads(json_res.stdout)
        self.assertEqual(report["harness"], "antigravity")
        self.assertEqual(report["injections"]["count"], 1)
        self.assertEqual(report["injections"]["last_seen"], "2026-05-06")
        self.assertEqual(report["injections"]["by_harness"]["unspecified"]["count"], 1)
        self.assertEqual(report["injections"]["by_harness"]["opencode"]["count"], 1)
        self.assertEqual(report["injections"]["by_harness"]["antigravity"]["count"], 1)

    def test_by_kind_breakdown_in_text_and_json(self) -> None:
        rows = [
            {"ts": "2026-05-06T12:00:00Z", "marker": "[kem mode]", "harness": "antigravity", "kind": "preamble"},
            {"ts": "2026-05-06T12:01:00Z", "marker": "[kem mode]", "harness": "antigravity", "kind": "skill:verification"},
            {"ts": "2026-05-06T12:02:00Z", "marker": "[kem mode]", "harness": "antigravity", "kind": "guard:deny"},
            {"ts": "2026-05-06T12:03:00Z", "marker": "[kem mode]", "harness": "opencode", "kind": "principle:code-decides"},
        ]
        self.log.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

        text_res = self.run_report("--harness", "antigravity")
        self.assertEqual(text_res.returncode, 0, text_res.stderr)
        self.assertIn("by kind", text_res.stdout)
        self.assertIn("skill:verification", text_res.stdout)
        self.assertIn("guard:deny", text_res.stdout)
        self.assertNotIn("principle:code-decides", text_res.stdout)

        json_res = self.run_report("--json", "--harness", "antigravity")
        self.assertEqual(json_res.returncode, 0, json_res.stderr)
        by_kind = json.loads(json_res.stdout)["injections"]["by_kind"]
        self.assertEqual(by_kind["preamble"]["count"], 1)
        self.assertEqual(by_kind["skill:verification"]["count"], 1)
        self.assertEqual(by_kind["guard:deny"]["count"], 1)
        self.assertNotIn("principle:code-decides", by_kind)


if __name__ == "__main__":
    unittest.main(verbosity=2)
