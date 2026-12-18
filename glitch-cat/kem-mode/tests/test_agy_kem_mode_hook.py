#!/usr/bin/env python3
"""Unit and hooks.json e2e tests for Antigravity kem-mode PreInvocation & PreToolUse hooks.

Run: python3 glitch-cat/kem-mode/tests/test_agy_kem_mode_hook.py -v
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
HOOK_DIR = SKILL_DIR / "hooks"
sys.path.insert(0, str(HOOK_DIR))

import agy_kem_mode_hook as hook  # noqa: E402

HOOKS_JSON = Path("~/.gemini/config/hooks.json").expanduser()

ENV_KEYS = (
    "KEM_MODE_LOG",
    "KEM_MODE_STATE_DIR",
    "KEM_MODE_OFF",
    "KEM_MODE_GUARD_OFF",
    "GUARD_BIN",
    "KEM_MODE_SKILLS_ROOT",
)


class AgyKemModeHookTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-kem-mode-test-"))
        self.log_file = self.tmp / "injections.jsonl"
        self.state_dir = self.tmp / "agy_sessions"

        self._saved_env = {key: os.environ.get(key) for key in ENV_KEYS}
        os.environ["KEM_MODE_LOG"] = str(self.log_file)
        os.environ["KEM_MODE_STATE_DIR"] = str(self.state_dir)
        for key in ("KEM_MODE_OFF", "KEM_MODE_GUARD_OFF", "GUARD_BIN", "KEM_MODE_SKILLS_ROOT"):
            os.environ.pop(key, None)

    def tearDown(self) -> None:
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _read_log(self) -> list[dict]:
        if not self.log_file.exists():
            return []
        return [
            json.loads(line)
            for line in self.log_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    # --- 1. First PreInvocation preamble shape & protojson ----------------

    def test_first_pre_invocation_injects_valid_protojson_preamble(self) -> None:
        res = hook.handle_pre_invocation(
            {
                "conversationId": "ses-agy-1",
                "invocationNum": 0,
                "lastUserInput": "check the vault index",
            }
        )
        self.assertEqual(res.get("terminationBehavior"), "")
        steps = res.get("injectSteps")
        self.assertIsInstance(steps, list)
        self.assertEqual(len(steps), 1)
        sys_msg = steps[0].get("systemMessage")
        self.assertIsInstance(sys_msg, dict)
        text = sys_msg.get("systemMessage", "")

        self.assertTrue(text.startswith("[kem mode]"), text)
        self.assertIn("principle: <slug> — changed: <decision>", text)
        self.assertIn(
            "~/src/my-agent-skills/glitch-cat/kem-mode/principles/<slug>.md", text
        )
        self.assertLessEqual(len(text.splitlines()), 4)

    # --- 2. Repeat PreInvocation deduplicates ----------------------------

    def test_repeat_pre_invocation_skips_and_logs_once(self) -> None:
        session_id = "ses-agy-dedupe"
        first = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 0,
                "lastUserInput": "hello",
            }
        )
        self.assertIn("injectSteps", first)

        second = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 1,
                "lastUserInput": "hello",
            }
        )
        self.assertNotIn("injectSteps", second)
        self.assertEqual(second.get("terminationBehavior"), "")
        self.assertEqual(len(self._read_log()), 1)

    # --- 3. Compaction, 25+ invocations, and restart re-inject ------------

    def test_compaction_interval_and_restart_reinject(self) -> None:
        session_id = "ses-agy-reinject"
        transcript = self.tmp / "transcript.jsonl"
        transcript.write_text("x" * 300, encoding="utf-8")

        res0 = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 0,
                "transcriptPath": str(transcript),
                "lastUserInput": "step 0",
            }
        )
        self.assertIn("injectSteps", res0)

        for inv in (1, 12, 24):
            res = hook.handle_pre_invocation(
                {
                    "conversationId": session_id,
                    "invocationNum": inv,
                    "transcriptPath": str(transcript),
                    "lastUserInput": f"step {inv}",
                }
            )
            self.assertNotIn("injectSteps", res)

        res25 = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 25,
                "transcriptPath": str(transcript),
                "lastUserInput": "step 25",
            }
        )
        self.assertIn("injectSteps", res25)

        transcript.write_text("y" * 80, encoding="utf-8")
        res_compact = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 26,
                "transcriptPath": str(transcript),
                "lastUserInput": "after compact",
            }
        )
        self.assertIn("injectSteps", res_compact)

        res_restart = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 1,
                "transcriptPath": str(transcript),
                "lastUserInput": "new run",
            }
        )
        self.assertIn("injectSteps", res_restart)
        self.assertEqual(len(self._read_log()), 4)

    # --- 4. Corrupt / empty state file recovers cleanly -------------------

    def test_corrupt_or_empty_state_file_recovers(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        for idx, raw in enumerate(("", "{broken json", "[]", '"string"')):
            session_id = f"ses-corrupt-{idx}"
            (self.state_dir / f"{session_id}.json").write_text(raw, encoding="utf-8")
            res = hook.handle_pre_invocation(
                {
                    "conversationId": session_id,
                    "invocationNum": 3,
                    "lastUserInput": "recover",
                }
            )
            self.assertIn("injectSteps", res)
            recovered = json.loads(
                (self.state_dir / f"{session_id}.json").read_text(encoding="utf-8")
            )
            self.assertEqual(recovered["invocation"], 3)

    # --- 5. /kem-mode command detection & turn deduplication --------------

    def test_kem_mode_command_triggers_contract_and_ignores_mid_sentence(self) -> None:
        session_id = "ses-agy-cmd"
        res_pre = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 0,
                "initialNumSteps": 0,
                "lastUserInput": "regular start",
            }
        )
        self.assertIn("injectSteps", res_pre)

        res_mid = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 1,
                "initialNumSteps": 2,
                "lastUserInput": "please document /kem-mode in the readme",
            }
        )
        self.assertNotIn("injectSteps", res_mid)

        res_cmd = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 2,
                "initialNumSteps": 4,
                "lastUserInput": "/kem-mode audit the sync script",
            }
        )
        self.assertIn("injectSteps", res_cmd)
        cmd_text = res_cmd["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn(
            "read ~/src/my-agent-skills/glitch-cat/kem-mode/SKILL.md", cmd_text
        )

        res_cmd_repeat = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 3,
                "initialNumSteps": 4,
                "lastUserInput": "/kem-mode audit the sync script",
            }
        )
        self.assertNotIn("injectSteps", res_cmd_repeat)

        wrapped = (
            "<USER_REQUEST>\n"
            "<t3_code_instructions>ignore /kem-mode here</t3_code_instructions>\n"
            "<user_request>\n/kem-mode verify hooks\n</user_request>\n"
            "</USER_REQUEST>"
        )
        res_wrapped = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 4,
                "initialNumSteps": 10,
                "lastUserInput": wrapped,
            }
        )
        self.assertIn("injectSteps", res_wrapped)
        self.assertIn(
            "read ~/src/my-agent-skills/glitch-cat/kem-mode/SKILL.md",
            res_wrapped["injectSteps"][0]["systemMessage"]["systemMessage"],
        )

        handoff = (
            "<USER_REQUEST>\nContext handoff...\n\nUser message:\n"
            "/kem-mode check citations\n</USER_REQUEST>"
        )
        res_handoff = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 5,
                "initialNumSteps": 15,
                "lastUserInput": handoff,
            }
        )
        self.assertIn("injectSteps", res_handoff)

        wrapped_mid = (
            "<USER_REQUEST>\n"
            "<user_request>\nexplain what /kem-mode does\n</user_request>\n"
            "</USER_REQUEST>"
        )
        res_wrapped_mid = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 6,
                "initialNumSteps": 20,
                "lastUserInput": wrapped_mid,
            }
        )
        self.assertNotIn("injectSteps", res_wrapped_mid)

    # --- 6. JIT name-to-context injection & negative controls -------------

    def test_jit_injects_named_principles_and_skills_with_cues(self) -> None:
        session_id = "ses-agy-jit"
        # Seed preamble first so subsequent turns isolate JIT steps cleanly.
        self.assertIn(
            "injectSteps",
            hook.handle_pre_invocation(
                {"conversationId": session_id, "invocationNum": 0, "initialNumSteps": 0, "lastUserInput": "hi"}
            ),
        )

        # Negative controls: everyday prose & historical handoff mentions must NOT inject.
        neg = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 1,
                "initialNumSteps": 2,
                "lastUserInput": (
                    "<USER_REQUEST>\n"
                    "<t3_code_instructions>mentions apiv-loop and code-decides</t3_code_instructions>\n"
                    "<user_request>\n"
                    "Context handoff...\nHistorical turn mentioned apiv-loop and code-decides.\n\n"
                    "User message:\n"
                    "debug the memory leak and email verification bug\n"
                    "</user_request>\n</USER_REQUEST>"
                ),
            }
        )
        self.assertNotIn("injectSteps", neg)

        # Positive JIT: principle slug + hyphenated skill + single-word skill cue.
        pos = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 2,
                "initialNumSteps": 4,
                "lastUserInput": "apply code-decides with apiv-loop and use verification plus `memory`",
            }
        )
        steps = pos.get("injectSteps", [])
        # Capped at MAX_JIT_ITEMS = 3 even though 4 targets matched!
        self.assertEqual(len(steps), 3)
        texts = [s["systemMessage"]["systemMessage"] for s in steps]
        self.assertTrue(texts[0].startswith("[kem mode:principle:code-decides]\n"))
        self.assertTrue(texts[1].startswith("[kem mode:skill:apiv-loop]\n"))
        self.assertIn("launch a fresh lead from the plan", texts[1])
        self.assertNotIn("[truncated", texts[1])
        self.assertTrue(texts[2].startswith("[kem mode:skill:verification]\n"))

        # Same turn tool-loop invocation (same initialNumSteps) must NOT re-inject JIT.
        repeat = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 3,
                "initialNumSteps": 4,
                "lastUserInput": "apply code-decides with apiv-loop and use verification plus `memory`",
            }
        )
        self.assertNotIn("injectSteps", repeat)

        # New turn (larger initialNumSteps) with backticked `memory` injects it cleanly.
        pos_mem = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 4,
                "initialNumSteps": 8,
                "lastUserInput": "save this in `memory`",
            }
        )
        mem_steps = pos_mem.get("injectSteps", [])
        self.assertEqual(len(mem_steps), 1)
        self.assertTrue(mem_steps[0]["systemMessage"]["systemMessage"].startswith("[kem mode:skill:memory]\n"))

        rows = self._read_log()
        kinds = [r["kind"] for r in rows]
        self.assertEqual(
            kinds,
            [
                "preamble",
                "principle:code-decides",
                "skill:apiv-loop",
                "skill:verification",
                "skill:memory",
            ],
        )

    def test_jit_matches_space_separated_words_for_a_principle_slug(self) -> None:
        session_id = "ses-agy-jit-principle-space"
        self.assertIn(
            "injectSteps",
            hook.handle_pre_invocation(
                {"conversationId": session_id, "invocationNum": 0, "initialNumSteps": 0, "lastUserInput": "hi"}
            ),
        )

        neg = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 1,
                "initialNumSteps": 2,
                "lastUserInput": "no_code_comments and my-no-code-comments writeup",
            }
        )
        self.assertNotIn("injectSteps", neg)

        pos = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 2,
                "initialNumSteps": 4,
                "lastUserInput": "lets follow no code comments on this one",
            }
        )
        steps = pos.get("injectSteps", [])
        self.assertEqual(len(steps), 1)
        self.assertTrue(
            steps[0]["systemMessage"]["systemMessage"].startswith(
                "[kem mode:principle:no-code-comments]\n"
            )
        )

    def test_jit_matches_space_separated_hyphenated_skill_with_full_body(self) -> None:
        session_id = "ses-agy-jit-space"
        self.assertIn(
            "injectSteps",
            hook.handle_pre_invocation(
                {"conversationId": session_id, "invocationNum": 0, "initialNumSteps": 0, "lastUserInput": "hi"}
            ),
        )

        neg = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 1,
                "initialNumSteps": 2,
                "lastUserInput": "run apiv_loop.py or my-apiv-loop",
            }
        )
        self.assertNotIn("injectSteps", neg)

        pos = hook.handle_pre_invocation(
            {
                "conversationId": session_id,
                "invocationNum": 2,
                "initialNumSteps": 4,
                "lastUserInput": "ok lets use APIV loop to build that",
            }
        )
        steps = pos.get("injectSteps", [])
        self.assertEqual(len(steps), 1)
        text = steps[0]["systemMessage"]["systemMessage"]
        self.assertTrue(text.startswith("[kem mode:skill:apiv-loop]\n"))
        self.assertIn("launch a fresh lead from the plan", text)
        self.assertNotIn("[truncated", text)

    # --- 7. PreToolUse guard-hooks gate -----------------------------------

    def test_pre_tool_use_guard_hooks_and_fail_closed(self) -> None:
        # Non-shell tool allowed without invoking guard.
        non_shell = hook.handle_pre_tool_use(
            {
                "conversationId": "ses-guard",
                "toolCall": {"name": "read_file", "args": {"Path": "/tmp/foo.txt"}},
            }
        )
        self.assertEqual(non_shell, {"decision": "allow"})
        self.assertEqual(self._read_log(), [])

        # Safe shell command allowed cleanly with 0 log rows.
        safe = hook.handle_pre_tool_use(
            {
                "conversationId": "ses-guard",
                "toolCall": {"name": "run_command", "args": {"CommandLine": "echo hello"}},
            }
        )
        self.assertEqual(safe, {"decision": "allow"})
        self.assertEqual(self._read_log(), [])

        # Destructive command denied & logged.
        danger = hook.handle_pre_tool_use(
            {
                "conversationId": "ses-guard",
                "toolCall": {"name": "run_command", "args": {"CommandLine": "rm -rf /"}},
            }
        )
        self.assertEqual(danger["decision"], "deny")
        self.assertIn("Denied by kem-mode/guard-hooks", danger["reason"])

        # Leading `-h` must not trick clap into printing help and returning 0.
        dash_h_safe = hook.handle_pre_tool_use(
            {
                "conversationId": "ses-guard",
                "toolCall": {"name": "run_command", "args": {"CommandLine": "-h"}},
            }
        )
        self.assertEqual(dash_h_safe["decision"], "allow")

        dash_h_attack = hook.handle_pre_tool_use(
            {
                "conversationId": "ses-guard",
                "toolCall": {"name": "run_command", "args": {"CommandLine": "-h; rm -rf /"}},
            }
        )
        self.assertEqual(dash_h_attack["decision"], "deny")

        # Missing GUARD_BIN fails closed.
        os.environ["GUARD_BIN"] = str(self.tmp / "missing-guard-hooks")
        missing = hook.handle_pre_tool_use(
            {
                "conversationId": "ses-guard",
                "toolCall": {"name": "bash", "args": {"command": "echo hi"}},
            }
        )
        self.assertEqual(missing["decision"], "deny")
        self.assertIn("guard-hooks unavailable", missing["reason"])

        # KEM_MODE_GUARD_OFF=1 disables only the guard.
        os.environ["KEM_MODE_GUARD_OFF"] = "1"
        bypass = hook.handle_pre_tool_use(
            {
                "conversationId": "ses-guard",
                "toolCall": {"name": "run_command", "args": {"CommandLine": "rm -rf /"}},
            }
        )
        self.assertEqual(bypass, {"decision": "allow"})

        kinds = [r["kind"] for r in self._read_log()]
        self.assertEqual(kinds, ["guard:deny", "guard:deny", "guard:unavailable"])

    # --- 8. KEM_MODE_OFF=1 kill switch ------------------------------------

    def test_kill_switch_disables_all_hooks_and_logging(self) -> None:
        os.environ["KEM_MODE_OFF"] = "1"
        res1 = hook.handle_pre_invocation(
            {"conversationId": "ses-off-1", "invocationNum": 0, "lastUserInput": "use verification"}
        )
        res2 = hook.handle_pre_invocation(
            {
                "conversationId": "ses-off-2",
                "invocationNum": 0,
                "lastUserInput": "/kem-mode fix it",
            }
        )
        res3 = hook.handle_pre_tool_use(
            {
                "conversationId": "ses-off-2",
                "toolCall": {"name": "run_command", "args": {"CommandLine": "rm -rf /"}},
            }
        )
        self.assertEqual(res1, {"terminationBehavior": ""})
        self.assertEqual(res2, {"terminationBehavior": ""})
        self.assertEqual(res3, {"decision": "allow"})
        self.assertEqual(self._read_log(), [])

    # --- 9. Receipt schema & provenance -----------------------------------

    def test_receipt_rows_have_iso_ts_marker_harness_session_and_kind(self) -> None:
        hook.handle_pre_invocation(
            {"conversationId": "ses-log-1", "invocationNum": 0, "lastUserInput": "hi"}
        )
        hook.handle_pre_invocation(
            {
                "conversationId": "ses-log-1",
                "invocationNum": 1,
                "initialNumSteps": 4,
                "lastUserInput": "/kem-mode run check",
            }
        )
        rows = self._read_log()
        self.assertEqual(len(rows), 2)
        for row, expected_kind in zip(rows, ("preamble", "command")):
            self.assertEqual(row["marker"], "[kem mode]")
            self.assertEqual(row["harness"], "antigravity")
            self.assertEqual(row["session"], "ses-log-1")
            self.assertEqual(row["kind"], expected_kind)
            parsed_ts = datetime.fromisoformat(row["ts"])
            self.assertIsNotNone(parsed_ts.tzinfo)

    # --- 10. End-to-end execution via ~/.gemini/config/hooks.json ----------

    @unittest.skipUnless(HOOKS_JSON.is_file(), f"live hooks config absent: {HOOKS_JSON}")
    def test_hooks_json_commands_e2e_subprocess(self) -> None:
        self.assertTrue(HOOKS_JSON.is_file(), f"missing {HOOKS_JSON}")
        config = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
        self.assertIn("kem-mode", config)

        pre_inv = config["kem-mode"].get("PreInvocation", [])
        self.assertEqual(len(pre_inv), 1)
        pre_inv_cmd = pre_inv[0]["command"]

        inv_payload = json.dumps(
            {
                "conversationId": "ses-e2e-subprocess",
                "invocationNum": 0,
                "hookEventName": "PreInvocation",
                "lastUserInput": "apply code-decides",
            }
        )
        proc_inv = subprocess.run(
            ["/bin/sh", "-c", pre_inv_cmd],
            input=inv_payload,
            capture_output=True,
            text=True,
            env=os.environ.copy(),
            cwd=str(HOOKS_JSON.parent),
        )
        self.assertEqual(proc_inv.returncode, 0, proc_inv.stderr)
        out_inv = json.loads(proc_inv.stdout)
        self.assertEqual(len(out_inv["injectSteps"]), 2)
        self.assertTrue(out_inv["injectSteps"][0]["systemMessage"]["systemMessage"].startswith("[kem mode]"))
        self.assertTrue(
            out_inv["injectSteps"][1]["systemMessage"]["systemMessage"].startswith(
                "[kem mode:principle:code-decides]"
            )
        )

        pre_tool = config["kem-mode"].get("PreToolUse", [])
        self.assertEqual(len(pre_tool), 1)
        pre_tool_cmd = pre_tool[0]["hooks"][0]["command"]

        tool_safe = subprocess.run(
            ["/bin/sh", "-c", pre_tool_cmd],
            input=json.dumps(
                {
                    "conversationId": "ses-e2e-subprocess",
                    "hookEventName": "PreToolUse",
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "echo ok"}},
                }
            ),
            capture_output=True,
            text=True,
            env=os.environ.copy(),
            cwd=str(HOOKS_JSON.parent),
        )
        self.assertEqual(tool_safe.returncode, 0, tool_safe.stderr)
        self.assertEqual(json.loads(tool_safe.stdout)["decision"], "allow")

        tool_danger = subprocess.run(
            ["/bin/sh", "-c", pre_tool_cmd],
            input=json.dumps(
                {
                    "conversationId": "ses-e2e-subprocess",
                    "hookEventName": "PreToolUse",
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "rm -rf /"}},
                }
            ),
            capture_output=True,
            text=True,
            env=os.environ.copy(),
            cwd=str(HOOKS_JSON.parent),
        )
        self.assertEqual(tool_danger.returncode, 0, tool_danger.stderr)
        self.assertEqual(json.loads(tool_danger.stdout)["decision"], "deny")

        rows = self._read_log()
        self.assertEqual(
            [r["kind"] for r in rows],
            ["preamble", "principle:code-decides", "guard:deny"],
        )
        self.assertTrue(all(r["harness"] == "antigravity" for r in rows))


if __name__ == "__main__":
    unittest.main()
