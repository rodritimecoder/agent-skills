"""Control probes for skill_fix.py (audit / apply / self-test).

Run: python3 -m unittest discover -s glitch-cat/kem-skill-fix/tests -p 'test_skill_fix.py' -v

Plain unittest driven through subprocess so exit codes are asserted,
mirroring test_tag_steps.py.
"""

import copy
import hashlib
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / "scripts" / "skill_fix.py"
TAG_STEPS = SKILL_DIR.parent / "kem-mode" / "scripts" / "tag_steps.py"
if str(SKILL_DIR / "scripts") not in sys.path:
    sys.path.insert(0, str(SKILL_DIR / "scripts"))

SHIM_TRACE = r'''#!/usr/bin/env python3
import json, sys
args = sys.argv[1:]
if "status" in args:
    print(json.dumps({"ok": True, "data": {"deployment": {"healthy": True}}}))
    raise SystemExit(0)
if "last" in args:
    trace = {"traceId": "trace-shim-1",
             "uiUrl": "http://127.0.0.1:3000/project/local/traces/trace-shim-1",
             "sessionId": "ses_shim", "tokens": 42, "durationMs": 7,
             "errors": 0, "toolCount": 1}
    print(json.dumps({"ok": True, "data": {"trace": trace}}))
    raise SystemExit(0)
raise SystemExit(2)
'''


def make_shim_bin(
    base_dir=None,
    *,
    run_exit: int = 0,
    audit_exit: int = 0,
    run_payload=None,
    audit_payload=None,
) -> Path:
    """Write a `verify-app` shim into a temp `shimbin/` dir; return that dir.

    Mirrors make_shim_bin() in test_skill_fix_verify.py: the shim dispatches
    on argv[1] ("run" / "audit") with canned exits/payloads, so no test ever
    invokes the real verify-app CLI. Inject via SKILL_FIX_VERIFY_APP.
    """
    if base_dir is None:
        root = Path(tempfile.mkdtemp(prefix="skill_fix_verify_shim_"))
        shimbin = root / "shimbin"
    else:
        root = Path(base_dir)
        shimbin = root if root.name == "shimbin" else root / "shimbin"
    shimbin.mkdir(parents=True, exist_ok=True)
    if audit_payload is None:
        audit_payload = {
            "stages": [{"stage": "build", "checked_by": "separate_reviewer"}],
            "sdlc": {"verify": {"checked_by": "separate_reviewer"}},
            "self_checked": [],
            "exit": audit_exit,
        }
    if run_payload is None:
        run_payload = {"exit": run_exit, "status": "pass"}

    def as_text(payload) -> str:
        return payload if isinstance(payload, str) else json.dumps(payload)

    script = (
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"RUN_EXIT = {int(run_exit)!r}\n"
        f"AUDIT_EXIT = {int(audit_exit)!r}\n"
        f"RUN_TEXT = {as_text(run_payload)!r}\n"
        f"AUDIT_TEXT = {as_text(audit_payload)!r}\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "if cmd == 'run':\n"
        "    print(RUN_TEXT)\n"
        "    raise SystemExit(RUN_EXIT)\n"
        "elif cmd == 'audit':\n"
        "    print(AUDIT_TEXT)\n"
        "    raise SystemExit(AUDIT_EXIT)\n"
        "else:\n"
        "    print('shim: unknown subcommand ' + cmd, file=sys.stderr)\n"
        "    raise SystemExit(2)\n"
    )
    shim = shimbin / "verify-app"
    shim.write_text(script, encoding="utf-8")
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return shimbin


def run(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
    )


class SkillFixTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        scripts = self.tmp / "scripts"
        scripts.mkdir()
        (scripts / "run_partition.py").write_text(
            '#!/usr/bin/env python3\n"""dummy partitioner"""\nimport sys\n'
            'if "--self-test" in sys.argv:\n    print("ok")\n    raise SystemExit(0)\n',
            encoding="utf-8",
        )
        (scripts / "other.py").write_text(
            '#!/usr/bin/env python3\n"""dummy referenced script"""\nprint("other")\n',
            encoding="utf-8",
        )
        self.skill = self.tmp / "SKILL.md"
        self.skill.write_text(
            "---\nname: fixture\ndescription: fixture skill\n---\n\n"
            "# Fixture\n\n## Steps\n\n"
            "- [P] Run the partition tool to split the suite\n"
            "- Assess the result carefully\n"
            "- [D] Run `scripts/other.py` now\n\n"
            "## Notes\n\n"
            "- See `scripts/missing.py` for the old helper.\n",
            encoding="utf-8",
        )
        self._old_verify_app = os.environ.get("SKILL_FIX_VERIFY_APP")
        self.shim_bin = make_shim_bin(self.tmp)
        os.environ["SKILL_FIX_VERIFY_APP"] = str(self.shim_bin / "verify-app")
        self._old_hook_audit = os.environ.get("SKILL_FIX_HOOK_AUDIT")
        self.hook_shim = self.tmp / "hook_audit_shim.py"
        self.hook_shim.write_text(
            "#!/usr/bin/env python3\n"
            "import json\n"
            "print(json.dumps({'root': 'shim', 'ok': True, 'inventory': {}, 'conflicts': []}))\n",
            encoding="utf-8",
        )
        self.hook_shim.chmod(self.hook_shim.stat().st_mode | stat.S_IXUSR)
        os.environ["SKILL_FIX_HOOK_AUDIT"] = str(self.hook_shim)

    def tearDown(self) -> None:
        if self._old_verify_app is None:
            os.environ.pop("SKILL_FIX_VERIFY_APP", None)
        else:
            os.environ["SKILL_FIX_VERIFY_APP"] = self._old_verify_app
        if self._old_hook_audit is None:
            os.environ.pop("SKILL_FIX_HOOK_AUDIT", None)
        else:
            os.environ["SKILL_FIX_HOOK_AUDIT"] = self._old_hook_audit
        self._tmp.cleanup()

    def audit_json(self, *extra: str) -> dict:
        proc = run("audit", str(self.skill), "--json", "--no-verify", "--no-trace", *extra)
        return json.loads(proc.stdout)

    def write_decisions(self, payload: dict) -> Path:
        decisions = self.tmp / "decisions.json"
        decisions.write_text(json.dumps(payload), encoding="utf-8")
        return decisions

    def candidate_for(self, normalized: str) -> str:
        return hashlib.sha1(normalized.encode()).hexdigest()[:12]

    def test_self_test_passes(self) -> None:
        proc = run("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("23/23 cases passed", proc.stdout)

    def test_audit_writes_state_sidecar_and_handover(self) -> None:
        self.audit_json()
        sidecar = self.tmp / ".skill-fix-state.json"
        self.assertTrue(sidecar.is_file())
        proc = run("state", str(self.skill))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("## Next Move", proc.stdout)
        self.assertIn("untagged:11", proc.stdout)

    def test_no_state_flag_writes_nothing(self) -> None:
        run("audit", str(self.skill), "--no-verify", "--no-state", "--no-trace")
        self.assertFalse((self.tmp / ".skill-fix-state.json").exists())

    def test_state_without_ledger_errors(self) -> None:
        proc = run("state", str(self.skill))
        self.assertEqual(proc.returncode, 2)

    def test_audit_detects_untagged_and_candidate(self) -> None:
        report = self.audit_json()["reports"][0]
        self.assertEqual(len(report["pass1"]["untagged"]), 1)
        cands = report["pass1"]["script_candidates"]
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0]["script"], "run_partition.py")
        stale = {(r["kind"], r["ref"]) for r in report["pass3"]["stale_refs"]}
        self.assertIn(("script-token", "scripts/missing.py"), stale)

    def test_stale_refs_resolution_classes(self) -> None:
        (self.tmp / ".git").mkdir()
        (self.tmp / "launchers").mkdir()
        (self.tmp / "launchers" / "x.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        refs_dir = self.tmp / "refs"
        refs_dir.mkdir()
        tilde_line = ""
        tilde_bin = Path.home() / ".local" / "bin" / "ocr"
        if tilde_bin.exists():
            tilde_line = "- Tilde `~/.local/bin/ocr` installed.\n"
        skill = refs_dir / "SKILL.md"
        skill.write_text(
            "---\nname: refs\ndescription: ref-resolution fixture\n---\n\n"
            "# Refs\n\n"
            "- Root-relative `launchers/x.sh` exists at repo root.\n"
            "- Link [tool](scripts/run_partition.py) exists via root.\n"
            "- Link [ghost](scripts/ghost.py) is genuinely missing.\n"
            "- Dir token `scripts/` exists.\n"
            "- Glob `*/bin/llama-server` is a pattern, not a path.\n"
            "- Bold **`scripts/run_partition.py`** exists.\n"
            + tilde_line,
            encoding="utf-8",
        )
        proc = run("audit", str(skill), "--json", "--no-verify", "--no-trace", "--no-state")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)["reports"][0]
        stale = {(r["kind"], r["ref"]) for r in report["pass3"]["stale_refs"]}
        self.assertEqual(
            stale,
            {("script-token", "scripts/ghost.py")},
            f"only the genuinely missing ref may be stale, got {sorted(stale)}",
        )

    def test_tier_schema_keys_present(self) -> None:
        report = self.audit_json()["reports"][0]
        for key in ("pass1", "pass2", "pass3"):
            self.assertIn(key, report)
        self.assertEqual(set(report["tiers"]), {"1A", "1B", "2A", "2B", "3A", "3B"})
        for key, tier in report["tiers"].items():
            self.assertEqual(set(tier), {"tier", "status", "evidence", "detail"}, key)
            self.assertEqual(tier["tier"], key)
            self.assertIn(tier["status"], {"pass", "fail", "unconfigured", "gap"})
        self.assertEqual(report["tiers"]["1A"]["status"], "unconfigured")
        self.assertEqual(report["tiers"]["1A"]["detail"], "disabled by --no-trace")
        self.assertEqual(
            report["tiers"]["1B"]["status"],
            "fail" if report["pass1"]["errors"] else "pass",
        )
        self.assertEqual(
            report["tiers"]["3B"]["status"],
            "fail" if report["pass3"]["stale_refs"] else "pass",
        )
        self.assertEqual(report["tiers"]["3A"]["status"], "pass")
        self.assertEqual(report["tiers"]["3A"]["evidence"]["ok"], True)
        self.assertEqual(report["tiers"]["3A"]["evidence"]["conflicts"], 0)
        self.assertEqual(report["tiers"]["3A"]["detail"], "hook_audit: no conflicts")
        self.assertEqual(report["tiers"]["2A"]["status"], "pass", report["tiers"]["2A"])
        self.assertEqual(report["tiers"]["2B"]["status"], "gap", report["tiers"]["2B"])
        packet = report["check_packet"]
        self.assertEqual(packet["spec"], str(self.skill))
        self.assertEqual(len(packet["sha256"]), 64)
        self.assertEqual(packet["builder_session"], os.environ.get("OPENCODE_SESSION_ID") or "")
        state = json.loads((self.tmp / ".skill-fix-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["facts"]["check_packet"]["value"], packet)
        proc = run("audit", str(self.skill), "--no-verify", "--no-trace")
        self.assertEqual(proc.returncode, 1 if report["pass1"]["errors"] else 0, proc.stdout + proc.stderr)
        for key in ("1B", "1A", "2B", "2A", "3B", "3A"):
            self.assertIn(f"tier {key}:", proc.stdout)

    def test_audit_records_trace_link_in_ledger(self) -> None:
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        shim = bin_dir / "kem-observe"
        shim.write_text(SHIM_TRACE, encoding="utf-8")
        shim.chmod(shim.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
        proc = run(
            "audit",
            str(self.skill),
            "--json",
            "--no-verify",
            env={
                "SKILL_FIX_KEM_OBSERVE": str(shim),
                "OPENCODE_SESSION_ID": "ses_shim",
            },
        )
        payload = json.loads(proc.stdout)
        tier_1a = payload["reports"][0]["tiers"]["1A"]
        self.assertEqual(tier_1a["status"], "pass", tier_1a)
        self.assertEqual(tier_1a["evidence"]["traceId"], "trace-shim-1")
        state = json.loads((self.tmp / ".skill-fix-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["rounds"][-1]["trace"]["traceId"], "trace-shim-1")
        self.assertEqual(state["rounds"][-1]["trace"]["sessionId"], "ses_shim")

    def test_apply_dry_run_writes_nothing(self) -> None:
        decisions = self.tmp / "decisions.json"
        decisions.write_text(json.dumps({"tags": {"11": "P"}}), encoding="utf-8")
        before = self.skill.read_text(encoding="utf-8")
        proc = run("apply", str(self.skill), "--decisions", str(decisions))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.skill.read_text(encoding="utf-8"), before)
        self.assertIn("[P] Assess the result", proc.stdout)

    def test_apply_write_flips_to_tagcheck_clean(self) -> None:
        decisions = self.tmp / "decisions.json"
        decisions.write_text(json.dumps({"tags": {"11": "P"}}), encoding="utf-8")
        proc = run("apply", str(self.skill), "--decisions", str(decisions), "--write")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        check = subprocess.run(
            [sys.executable, str(TAG_STEPS), "check", str(self.skill)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_bad_decision_aborts_unchanged(self) -> None:
        decisions = self.tmp / "decisions.json"
        decisions.write_text(json.dumps({"tags": {"11": "D"}}), encoding="utf-8")
        before = self.skill.read_text(encoding="utf-8")
        proc = run("apply", str(self.skill), "--decisions", str(decisions), "--write")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(self.skill.read_text(encoding="utf-8"), before)

    def test_strict_tiers_exit_code(self) -> None:
        clean_dir = self.tmp / "clean"
        clean_dir.mkdir()
        clean = clean_dir / "SKILL.md"
        clean.write_text(
            "---\nname: clean\ndescription: clean fixture\n---\n\n"
            "# Clean\n\n## Steps\n\n"
            "- [P] Assess the result carefully\n"
            "- [P] Print the final summary\n",
            encoding="utf-8",
        )
        shim_bin = make_shim_bin(
            self.tmp / "strictcase",
            audit_payload={
                "stages": [{"stage": "verify", "checked_by": "nothing"}],
                "sdlc": {},
                "self_checked": [],
                "exit": 4,
            },
            audit_exit=4,
        )
        env = {"SKILL_FIX_VERIFY_APP": str(shim_bin / "verify-app")}
        proc = run("audit", str(clean), "--json", "--no-trace", "--no-state", env=env)
        payload = json.loads(proc.stdout)
        self.assertEqual(
            payload["reports"][0]["tiers"]["2A"]["status"], "gap", payload["reports"][0]["tiers"]
        )
        self.assertEqual(payload["reports"][0]["pass1"]["errors"], [])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        proc = run(
            "audit", str(clean), "--json", "--no-trace", "--no-state", "--strict-tiers", env=env
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)

    def test_audit_2a_fail_records_self_checked_task(self) -> None:
        shim_bin = make_shim_bin(
            self.tmp / "selfchecked",
            audit_payload={
                "stages": [{"stage": "build", "checked_by": "agent"}],
                "sdlc": {},
                "self_checked": ["build"],
                "exit": 0,
            },
            audit_exit=0,
        )
        proc = run(
            "audit",
            str(self.skill),
            "--json",
            "--no-verify",
            "--no-trace",
            env={"SKILL_FIX_VERIFY_APP": str(shim_bin / "verify-app")},
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["reports"][0]["tiers"]["2A"]["status"], "fail")
        state = json.loads((self.tmp / ".skill-fix-state.json").read_text(encoding="utf-8"))
        self.assertIn("self-checked:build", {t["key"] for t in state["tasks_open"]})

    def test_apply_checker_equal_builder_aborts(self) -> None:
        proc = run(
            "audit",
            str(self.skill),
            "--json",
            "--no-verify",
            "--no-trace",
            env={"OPENCODE_SESSION_ID": "ses_builder"},
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        state = json.loads((self.tmp / ".skill-fix-state.json").read_text(encoding="utf-8"))
        self.assertEqual(
            state["facts"]["check_packet"]["value"]["builder_session"], "ses_builder"
        )
        decisions = self.tmp / "decisions.json"
        decisions.write_text(
            json.dumps({"tags": {"11": "P"}, "checker_session": "ses_builder"}),
            encoding="utf-8",
        )
        before = self.skill.read_text(encoding="utf-8")
        proc = run(
            "apply",
            str(self.skill),
            "--decisions",
            str(decisions),
            "--write",
            env={"OPENCODE_SESSION_ID": "ses_other"},
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(self.skill.read_text(encoding="utf-8"), before)
        state = json.loads((self.tmp / ".skill-fix-state.json").read_text(encoding="utf-8"))
        self.assertTrue(
            any(
                e.get("event") == "apply-aborted" and "checker" in e.get("detail", "")
                for e in state["failure_log"]
            ),
            state["failure_log"],
        )

    def test_apply_checker_distinct_builder_succeeds(self) -> None:
        run(
            "audit",
            str(self.skill),
            "--json",
            "--no-verify",
            "--no-trace",
            env={"OPENCODE_SESSION_ID": "ses_builder"},
        )
        decisions = self.tmp / "decisions.json"
        decisions.write_text(
            json.dumps({"tags": {"11": "P"}, "checker_session": "ses_checker"}),
            encoding="utf-8",
        )
        proc = run(
            "apply",
            str(self.skill),
            "--decisions",
            str(decisions),
            "--write",
            env={"OPENCODE_SESSION_ID": "ses_builder"},
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("[P] Assess the result", self.skill.read_text(encoding="utf-8"))

    def test_apply_checker_fallback_env_builder_aborts(self) -> None:
        decisions = self.tmp / "decisions.json"
        decisions.write_text(
            json.dumps({"tags": {"11": "P"}, "checker_session": "ses_builder"}),
            encoding="utf-8",
        )
        before = self.skill.read_text(encoding="utf-8")
        proc = run(
            "apply",
            str(self.skill),
            "--decisions",
            str(decisions),
            "--write",
            env={"OPENCODE_SESSION_ID": "ses_builder"},
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(self.skill.read_text(encoding="utf-8"), before)
        state = json.loads((self.tmp / ".skill-fix-state.json").read_text(encoding="utf-8"))
        self.assertTrue(
            any(
                e.get("event") == "apply-aborted" and "checker" in e.get("detail", "")
                for e in state["failure_log"]
            ),
            state["failure_log"],
        )

    def test_audit_3a_conflicts_via_env_shim_fails(self) -> None:
        shim = self.tmp / "hook_conflicts.py"
        shim.write_text(
            "#!/usr/bin/env python3\n"
            "import json\n"
            "print(json.dumps({'ok': False, 'conflicts': [{'id': 'config-missing'}]}))\n"
            "raise SystemExit(1)\n",
            encoding="utf-8",
        )
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
        proc = run(
            "audit", str(self.skill), "--json", "--no-verify", "--no-trace",
            env={"SKILL_FIX_HOOK_AUDIT": str(shim)},
        )
        tier = json.loads(proc.stdout)["reports"][0]["tiers"]["3A"]
        self.assertEqual(tier["status"], "fail", tier)
        self.assertEqual(tier["evidence"]["ok"], False)
        self.assertEqual(tier["evidence"]["conflicts"], 1)
        self.assertEqual(tier["evidence"]["conflict_names"], ["config-missing"])

    def test_audit_3a_via_guard_root_script(self) -> None:
        guard = self.tmp / "guardroot"
        script = guard / "scripts" / "hook_audit.py"
        script.parent.mkdir(parents=True)
        script.write_text(
            "#!/usr/bin/env python3\n"
            "import json\n"
            "print(json.dumps({'ok': True, 'conflicts': []}))\n",
            encoding="utf-8",
        )
        proc = run(
            "audit", str(self.skill), "--json", "--no-verify", "--no-trace",
            "--guard-root", str(guard),
            env={"SKILL_FIX_HOOK_AUDIT": ""},
        )
        tier = json.loads(proc.stdout)["reports"][0]["tiers"]["3A"]
        self.assertEqual(tier["status"], "pass", tier)
        self.assertEqual(tier["evidence"]["conflicts"], 0)

    def test_audit_3a_unconfigured_empty_guard_root_and_3b_pass_on_clean(self) -> None:
        empty_guard = self.tmp / "emptyguard"
        empty_guard.mkdir()
        clean_dir = self.tmp / "clean3b"
        clean_dir.mkdir()
        clean = clean_dir / "SKILL.md"
        clean.write_text(
            "---\nname: clean\ndescription: clean fixture\n---\n\n"
            "# Clean\n\n## Steps\n\n"
            "- [P] Assess the result carefully\n"
            "- [P] Print the final summary\n",
            encoding="utf-8",
        )
        proc = run(
            "audit", str(clean), "--json", "--no-verify", "--no-trace", "--no-state",
            "--guard-root", str(empty_guard),
            env={"SKILL_FIX_HOOK_AUDIT": ""},
        )
        tiers = json.loads(proc.stdout)["reports"][0]["tiers"]
        self.assertEqual(tiers["3A"]["status"], "unconfigured", tiers["3A"])
        self.assertEqual(tiers["3B"]["status"], "pass", tiers["3B"])
        self.assertEqual(tiers["3B"]["evidence"]["stale_refs"], 0)

    def test_apply_prune_dry_run_writes_nothing(self) -> None:
        decisions = self.write_decisions(
            {"prune": {"16": {"expect": "scripts/missing.py", "action": "delete"}}}
        )
        before = self.skill.read_text(encoding="utf-8")
        proc = run("apply", str(self.skill), "--decisions", str(decisions))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.skill.read_text(encoding="utf-8"), before)
        self.assertIn("missing.py", proc.stdout)
        self.assertIn("dry-run", proc.stdout)

    def test_apply_prune_write_deletes_descending(self) -> None:
        decisions = self.write_decisions(
            {
                "prune": {
                    "12": {"expect": "scripts/other.py", "action": "delete"},
                    "16": {"expect": "scripts/missing.py", "action": "delete"},
                }
            }
        )
        proc = run("apply", str(self.skill), "--decisions", str(decisions), "--write")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        text = self.skill.read_text(encoding="utf-8")
        self.assertNotIn("scripts/other.py", text)
        self.assertNotIn("scripts/missing.py", text)
        self.assertIn("Run the partition tool", text)
        self.assertIn("Assess the result carefully", text)

    def test_apply_prune_drift_aborts_unchanged(self) -> None:
        decisions = self.write_decisions(
            {"prune": {"16": {"expect": "scripts/not-there.py", "action": "delete"}}}
        )
        before = self.skill.read_text(encoding="utf-8")
        proc = run("apply", str(self.skill), "--decisions", str(decisions), "--write")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(self.skill.read_text(encoding="utf-8"), before)

    def test_apply_prune_fenced_line_refused(self) -> None:
        fence_dir = self.tmp / "fence"
        fence_dir.mkdir()
        fence_skill = fence_dir / "SKILL.md"
        fence_skill.write_text(
            "---\nname: fence\ndescription: fence fixture\n---\n\n"
            "# Fence\n\n## Steps\n\n"
            "- [P] Assess the fenced fixture carefully now\n\n"
            "```\n"
            "- [P] Run the fenced helper script now please\n"
            "```\n",
            encoding="utf-8",
        )
        decisions = self.write_decisions(
            {"prune": {"13": {"expect": "fenced helper", "action": "delete"}}}
        )
        before = fence_skill.read_text(encoding="utf-8")
        proc = run("apply", str(fence_skill), "--decisions", str(decisions), "--write")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(fence_skill.read_text(encoding="utf-8"), before)

    def test_apply_tags_and_prune_together(self) -> None:
        decisions = self.write_decisions(
            {
                "tags": {"11": "P"},
                "prune": {"16": {"expect": "scripts/missing.py", "action": "delete"}},
            }
        )
        proc = run("apply", str(self.skill), "--decisions", str(decisions), "--write")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        text = self.skill.read_text(encoding="utf-8")
        self.assertIn("- [P] Assess the result carefully", text)
        self.assertNotIn("scripts/missing.py", text)
        check = subprocess.run(
            [sys.executable, str(TAG_STEPS), "check", str(self.skill)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_apply_tags_prune_overlap_aborts(self) -> None:
        decisions = self.write_decisions(
            {
                "tags": {"16": "P"},
                "prune": {"16": {"expect": "scripts/missing.py", "action": "delete"}},
            }
        )
        before = self.skill.read_text(encoding="utf-8")
        proc = run("apply", str(self.skill), "--decisions", str(decisions), "--write")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(self.skill.read_text(encoding="utf-8"), before)

    def test_apply_empty_decisions_exit2(self) -> None:
        before = self.skill.read_text(encoding="utf-8")
        for payload in ({}, {"tags": {}}, {"prune": {}, "hook_candidates": {}}):
            decisions = self.write_decisions(payload)
            proc = run("apply", str(self.skill), "--decisions", str(decisions), "--write")
            self.assertEqual(proc.returncode, 2, payload)
        self.assertEqual(self.skill.read_text(encoding="utf-8"), before)

    def test_apply_hook_candidate_records_ledger_only(self) -> None:
        norm = "run the partition tool to split the suite"
        cid = self.candidate_for(norm)
        decisions = self.write_decisions({"hook_candidates": {cid: "run the partition tool"}})
        before = self.skill.read_text(encoding="utf-8")
        proc = run("apply", str(self.skill), "--decisions", str(decisions), "--write")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.skill.read_text(encoding="utf-8"), before)
        state = json.loads((self.tmp / ".skill-fix-state.json").read_text(encoding="utf-8"))
        entries = [d for d in state["decisions"] if d.get("kind") == "hook_candidate"]
        self.assertEqual(len(entries), 1, state["decisions"])
        self.assertEqual(entries[0]["id"], cid)
        self.assertEqual(set(entries[0]), {"kind", "id", "round"})

    def test_apply_hook_candidate_dry_run_records_nothing(self) -> None:
        cid = self.candidate_for("run the partition tool to split the suite")
        decisions = self.write_decisions({"hook_candidates": {cid: "run the partition tool"}})
        before = self.skill.read_text(encoding="utf-8")
        proc = run("apply", str(self.skill), "--decisions", str(decisions))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.skill.read_text(encoding="utf-8"), before)
        self.assertFalse((self.tmp / ".skill-fix-state.json").exists())

    def test_apply_hook_candidate_invalid_and_short_prefix_abort(self) -> None:
        cid = self.candidate_for("run the partition tool to split the suite")
        before = self.skill.read_text(encoding="utf-8")
        for payload in (
            {"hook_candidates": {"000000000000": "run the partition tool"}},
            {"hook_candidates": {cid: "run the"}},
            {"hook_candidates": {cid: "completely different text here now"}},
        ):
            decisions = self.write_decisions(payload)
            proc = run("apply", str(self.skill), "--decisions", str(decisions), "--write")
            self.assertEqual(proc.returncode, 1, payload)
            self.assertEqual(self.skill.read_text(encoding="utf-8"), before)

    def test_duplicate_lines_id_and_record_duplicates_tasks(self) -> None:
        norm = "run the partition tool to split the suite"
        cid = self.candidate_for(norm)
        other_dir = self.tmp / "other"
        other_dir.mkdir()
        other = other_dir / "SKILL.md"
        other.write_text(
            "---\nname: other\ndescription: other fixture\n---\n\n"
            "# Other\n\n## Steps\n\n"
            "- [P] Run the partition tool to split the suite\n"
            "- [P] Review the unique other outcome carefully and completely now\n",
            encoding="utf-8",
        )
        third_dir = self.tmp / "third"
        third_dir.mkdir()
        third = third_dir / "SKILL.md"
        third.write_text(
            "---\nname: third\ndescription: third fixture\n---\n\n"
            "# Third\n\n## Steps\n\n"
            "- [P] Summarise the harbour ledger figures for the quarterly review meeting\n",
            encoding="utf-8",
        )
        proc = run(
            "audit", str(self.skill), str(other), str(third),
            "--json", "--no-verify", "--no-trace",
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        dups = payload["duplicate_lines"]
        self.assertEqual(len(dups), 1, dups)
        self.assertEqual(dups[0]["id"], cid)
        self.assertEqual(dups[0]["text"], norm)
        self.assertEqual({s["file"] for s in dups[0]["sites"]}, {str(self.skill), str(other)})
        for involved in (self.skill, other):
            state = json.loads(
                (involved.resolve().parent / ".skill-fix-state.json").read_text(encoding="utf-8")
            )
            self.assertIn(f"dup:{cid}", {t["key"] for t in state["tasks_open"]}, state["tasks_open"])
        third_state = json.loads(
            (third.resolve().parent / ".skill-fix-state.json").read_text(encoding="utf-8")
        )
        self.assertNotIn(f"dup:{cid}", {t["key"] for t in third_state["tasks_open"]})
        spec = importlib.util.spec_from_file_location("skill_fix_direct", SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        fake_state = {
            "skill": str(self.skill),
            "tasks_open": [],
            "tasks_completed": [],
            "decisions": [],
            "facts": {},
            "rounds": [],
            "next_round": 1,
            "failure_log": [],
        }
        self.assertEqual(module.record_duplicates(fake_state, dups), 1)
        self.assertEqual(module.record_duplicates(fake_state, dups), 0)
        self.assertEqual([t["key"] for t in fake_state["tasks_open"]], [f"dup:{cid}"])

    def test_audit_file_no_trace_beats_override_and_cache_deepcopies(self) -> None:
        import skill_fix as sf
        import skill_fix_verify as sfv
        (self.tmp / ".verify").mkdir()
        pf = self.tmp / ".verify" / "pass.json"
        pf.write_text("{}", encoding="utf-8")
        skill = self.tmp / "sub" / "SKILL.md"
        skill.parent.mkdir()
        skill.write_text("---\nname: s\ndescription: d\n---\n\n# S\n", encoding="utf-8")
        fake_1a = {"tier": "1A", "status": "pass", "evidence": {"traceId": "t1"}, "detail": "ok"}
        rep = sf.audit_file(
            skill,
            strict=False,
            verify=False,
            no_trace=True,
            tier_1a_override=fake_1a,
            verify_app_cmd=[],
            hook_audit_cmd=[],
        )
        self.assertEqual(rep["tiers"]["1A"]["status"], "unconfigured")
        cache: dict = {
            pf.resolve(): ("pass", "cached", {"tail": ["orig"]})
        }
        t1 = sfv.verify_tier(base=skill.parent, pass2_checks=[], verify_app_cmd=[], git_top=self.tmp, verify_run_cache=cache)
        t1["evidence"]["sources"]["verify_run"]["tail"].append("mutated")
        t2 = sfv.verify_tier(base=skill.parent, pass2_checks=[], verify_app_cmd=[], git_top=self.tmp, verify_run_cache=cache)
        self.assertEqual(t2["evidence"]["sources"]["verify_run"]["tail"], ["orig"])

    def test_audit_batch_isolates_unreadable_skill(self) -> None:
        import skill_fix as sf
        self.assertEqual(sf.audit_batch([], no_trace=True, verify=False, record_state=False), [])
        good = self.tmp / "good" / "SKILL.md"
        bad = self.tmp / "bad" / "SKILL.md"
        good.parent.mkdir()
        bad.parent.mkdir()
        good.write_text(
            "---\nname: good\ndescription: good skill\n---\n\n# Good\n\n## Step map (D/P/H)\n\n- [P] Inspect\n",
            encoding="utf-8",
        )
        bad.write_bytes(b"\xff\xfe\x00\x01")
        reports = sf.audit_batch([good, bad], no_trace=True, verify=False, record_state=False)
        self.assertEqual(len(reports), 2)
        self.assertEqual(reports[0]["file"], str(good))
        self.assertNotIn("error", reports[0])
        self.assertEqual(reports[0]["pass1"]["errors"], [])
        self.assertEqual(set(reports[0]["tiers"]), set(sf.TIER_KEYS))
        self.assertEqual(reports[1]["file"], str(bad))
        self.assertEqual(reports[1]["exit"], 1)
        self.assertIn("error", reports[1])
        self.assertEqual(reports[1]["pass1"], {"errors": []})
        self.assertEqual(reports[1]["tiers"], {})
        self.assertEqual(reports[1]["_text_lines"], [])
        self.assertFalse((good.parent / ".skill-fix-state.json").exists())
        self.assertFalse((bad.parent / ".skill-fix-state.json").exists())

    def test_audit_batch_multi_file_parity_and_order(self) -> None:
        import skill_fix as sf
        (self.tmp / ".git").mkdir()
        (self.tmp / ".verify").mkdir()
        (self.tmp / ".verify" / "pass.json").write_text("{}", encoding="utf-8")
        skills = []
        for name in ("gamma", "beta", "alpha"):
            p = self.tmp / name / "SKILL.md"
            p.parent.mkdir()
            p.write_text(
                f"---\nname: {name}\ndescription: {name} skill\n---\n\n"
                f"# {name}\n\n## Step map (D/P/H)\n\n"
                f"- [P] Review the shared checklist across all fixture skills carefully\n"
                f"- [P] Inspect {name} output\n",
                encoding="utf-8",
            )
            skills.append(p)

        def normalize(rep: dict) -> dict:
            out = copy.deepcopy(rep)
            tiers = out.get("tiers", {})
            verify_src = (
                tiers.get("2B", {})
                .get("evidence", {})
                .get("sources", {})
                .get("verify_run")
            )
            if isinstance(verify_src, dict):
                verify_src.pop("seconds", None)
            tier_2a_ev = tiers.get("2A", {}).get("evidence")
            if isinstance(tier_2a_ev, dict):
                tier_2a_ev.pop("seconds", None)
            return out

        batch_reports = sf.audit_batch(skills, no_trace=True, verify=False, record_state=False)
        serial_reports = [
            sf.audit_file(p, strict=False, verify=False, no_trace=True)
            for p in skills
        ]
        self.assertEqual([r["file"] for r in batch_reports], [str(p) for p in skills])
        for b, s in zip(batch_reports, serial_reports):
            self.assertEqual(normalize(b), normalize(s))
        self.assertIsNot(batch_reports[0]["tiers"]["1A"], batch_reports[1]["tiers"]["1A"])
        self.assertIsNot(batch_reports[0]["tiers"]["3A"], batch_reports[1]["tiers"]["3A"])
        batch_reports[0]["tiers"]["2B"]["evidence"]["sources"]["verify_run"]["tail"].append("mutated")
        self.assertNotIn(
            "mutated",
            batch_reports[1]["tiers"]["2B"]["evidence"]["sources"]["verify_run"]["tail"],
        )

    def test_audit_cli_missing_path_exit_2_and_unreadable_exit_1(self) -> None:
        good = self.tmp / "good" / "SKILL.md"
        bad = self.tmp / "bad" / "SKILL.md"
        missing = self.tmp / "missing" / "SKILL.md"
        good.parent.mkdir()
        bad.parent.mkdir()
        good.write_text(
            "---\nname: good\ndescription: good skill\n---\n\n# Good\n\n## Step map (D/P/H)\n\n"
            "- [P] Inspect the clean fixture output carefully and thoroughly\n",
            encoding="utf-8",
        )
        bad.write_bytes(b"\xff\xfe\x00\x01")
        proc_missing = run("audit", str(good), str(missing), "--no-trace", "--no-verify")
        self.assertEqual(proc_missing.returncode, 2, proc_missing.stdout + proc_missing.stderr)
        self.assertFalse((good.parent / ".skill-fix-state.json").exists())

        proc_nostate = run("audit", str(good), str(bad), "--no-trace", "--no-verify", "--no-state")
        self.assertEqual(proc_nostate.returncode, 1, proc_nostate.stdout + proc_nostate.stderr)
        self.assertIn("ERROR", proc_nostate.stdout)
        self.assertFalse((good.parent / ".skill-fix-state.json").exists())
        self.assertFalse((bad.parent / ".skill-fix-state.json").exists())

        proc_bad = run("audit", str(good), str(bad), "--json", "--no-trace", "--no-verify")
        self.assertEqual(proc_bad.returncode, 1, proc_bad.stdout + proc_bad.stderr)
        payload = json.loads(proc_bad.stdout)
        self.assertEqual(len(payload["reports"]), 2)
        self.assertEqual(payload["duplicate_lines"], [])
        self.assertNotIn("error", payload["reports"][0])
        self.assertEqual(payload["reports"][1]["exit"], 1)
        self.assertIn("error", payload["reports"][1])
        self.assertEqual(payload["reports"][1]["pass1"], {"errors": []})
        self.assertEqual(payload["reports"][1]["tiers"], {})
        self.assertTrue((good.parent / ".skill-fix-state.json").is_file())
        self.assertFalse((bad.parent / ".skill-fix-state.json").exists())

    def test_error_report_guards(self) -> None:
        import skill_fix as sf
        err_rep = {
            "file": str(self.tmp / "bad" / "SKILL.md"),
            "exit": 1,
            "error": "decode error",
            "pass1": {"errors": []},
            "tiers": {},
            "_text_lines": [],
        }
        state = {
            "skill": str(self.tmp / "bad" / "SKILL.md"),
            "next_round": 1,
            "rounds": [],
            "facts": {},
            "decisions": [],
            "tasks_open": [],
            "tasks_completed": [],
            "failure_log": [],
        }
        before = copy.deepcopy(state)
        self.assertEqual(sf.record_audit(state, err_rep), 0)
        self.assertEqual(state, before)
        valid_a = {
            "file": str(self.tmp / "a" / "SKILL.md"),
            "pass1": {"steps": 1, "tags": {"D": 0, "P": 1, "H": 0}, "errors": [], "untagged": [], "script_candidates": [], "unreferenced_scripts": []},
            "pass2": {"checks": []},
            "pass3": {"stale_refs": []},
            "tiers": {},
            "_text_lines": ["- [P] Shared long checklist line across valid reports only"],
        }
        valid_b = {**valid_a, "file": str(self.tmp / "b" / "SKILL.md")}
        dups = sf.duplicate_lines([valid_a, err_rep, valid_b])
        self.assertEqual(len(dups), 1)
        self.assertEqual({s["file"] for s in dups[0]["sites"]}, {valid_a["file"], valid_b["file"]})
        buf = io.StringIO()
        with redirect_stdout(buf):
            sf.print_summary([err_rep, valid_a], dups)
        out = buf.getvalue()
        self.assertIn(f"skill_fix: ERROR {err_rep['file']}", out)
        self.assertIn(f"skill_fix: OK {valid_a['file']}", out)


if __name__ == "__main__":
    unittest.main()
