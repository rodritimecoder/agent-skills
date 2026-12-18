"""Control probes for skill_fix_verify.py (tiers 2B/2A, packet, freshness).

Run: python3 -m unittest discover -s glitch-cat/kem-skill-fix/tests -p 'test_skill_fix_verify.py' -v

All verify-app invocations go through PATH-friendly shims written by
make_shim_bin() into a temp shimbin/ dir — never the real verify-app CLI.
"""

import hashlib
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import skill_fix_verify as sfv  # noqa: E402


def make_shim_bin(
    base_dir=None,
    *,
    run_exit: int = 0,
    audit_exit: int = 0,
    run_payload=None,
    audit_payload=None,
    exits: dict | None = None,
    payloads: dict | None = None,
    **kwargs,
) -> Path:
    """Write a `verify-app` shim into a temp `shimbin/` dir; return that dir.

    Later tasks depend on this named helper. Call forms supported:
    make_shim_bin() / make_shim_bin(tmp_path) / keyword exit+payload
    overrides (run_exit/audit_exit, audit_payload, or the aliases
    run_code/audit_code/exit_code, audit_json/run_json in kwargs).

    The shim dispatches on argv[1]: "run" -> run_payload/run_exit,
    "audit" -> audit_payload/audit_exit. Payloads may be dicts (printed
    as JSON), strings (printed verbatim), or None (sensible defaults).
    """
    if "run_code" in kwargs:
        run_exit = int(kwargs.pop("run_code"))
    if "audit_code" in kwargs:
        audit_exit = int(kwargs.pop("audit_code"))
    if "exit_code" in kwargs:
        run_exit = audit_exit = int(kwargs.pop("exit_code"))
    if "audit_json" in kwargs and audit_payload is None:
        audit_payload = kwargs.pop("audit_json")
    if "run_json" in kwargs and run_payload is None:
        run_payload = kwargs.pop("run_json")
    if "run_output" in kwargs and run_payload is None:
        run_payload = kwargs.pop("run_output")
    if "audit_output" in kwargs and audit_payload is None:
        audit_payload = kwargs.pop("audit_output")
    if "run_stdout" in kwargs and run_payload is None:
        run_payload = kwargs.pop("run_stdout")
    if "audit_stdout" in kwargs and audit_payload is None:
        audit_payload = kwargs.pop("audit_stdout")
    if exits:
        run_exit = int(exits.get("run", run_exit))
        audit_exit = int(exits.get("audit", audit_exit))
    if payloads:
        if run_payload is None:
            run_payload = payloads.get("run")
        if audit_payload is None:
            audit_payload = payloads.get("audit")
    if kwargs:
        raise TypeError(f"make_shim_bin: unexpected kwargs {sorted(kwargs)}")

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


class SkillFixVerifyTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.base = self.tmp / "skill"
        self.base.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def cmd_for(self, shimbin: Path) -> list[str]:
        return [str(shimbin / "verify-app")]

    def add_pass_file(self, name: str = "pass.json") -> Path:
        verify_dir = self.base / ".verify"
        verify_dir.mkdir(parents=True, exist_ok=True)
        p = verify_dir / name
        p.write_text(json.dumps({"suite": "fixture"}), encoding="utf-8")
        return p


    def test_make_shim_bin_writes_executable_in_shimbin(self) -> None:
        shimbin = make_shim_bin(self.tmp)
        self.assertEqual(shimbin.name, "shimbin")
        shim = shimbin / "verify-app"
        self.assertTrue(shim.is_file())
        self.assertTrue(os.access(shim, os.X_OK))


    def test_pass_file_exit0_is_pass(self) -> None:
        self.add_pass_file()
        shimbin = make_shim_bin(self.tmp, run_exit=0)
        result = sfv.verify_tier(
            base=self.base, pass2_checks=[], verify_app_cmd=self.cmd_for(shimbin)
        )
        self.assertEqual(result["tier"], "2B")
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual(result["evidence"]["pass_file_exit"], 0)

    def test_pass_file_exit1_is_fail(self) -> None:
        self.add_pass_file()
        shimbin = make_shim_bin(self.tmp, run_exit=1)
        result = sfv.verify_tier(
            base=self.base, pass2_checks=[], verify_app_cmd=self.cmd_for(shimbin)
        )
        self.assertEqual(result["status"], "fail", result)

    def test_pass_file_exit3_is_unconfigured(self) -> None:
        self.add_pass_file()
        shimbin = make_shim_bin(self.tmp, run_exit=3)
        result = sfv.verify_tier(
            base=self.base, pass2_checks=[], verify_app_cmd=self.cmd_for(shimbin)
        )
        self.assertEqual(result["status"], "unconfigured", result)

    def test_pass_file_exit4_is_unconfigured(self) -> None:
        self.add_pass_file()
        shimbin = make_shim_bin(self.tmp, run_exit=4)
        result = sfv.verify_tier(
            base=self.base, pass2_checks=[], verify_app_cmd=self.cmd_for(shimbin)
        )
        self.assertEqual(result["status"], "unconfigured", result)


    def test_no_pass_file_pass2_green_is_pass(self) -> None:
        shimbin = make_shim_bin(self.tmp, run_exit=1)
        result = sfv.verify_tier(
            base=self.base,
            pass2_checks=[{"name": "a", "ok": True}, {"name": "b", "ok": None}],
            verify_app_cmd=self.cmd_for(shimbin),
        )
        self.assertEqual(result["status"], "pass", result)

    def test_no_pass_file_all_skipped_is_gap(self) -> None:
        shimbin = make_shim_bin(self.tmp)
        result = sfv.verify_tier(
            base=self.base,
            pass2_checks=[{"name": "a", "ok": None}, {"name": "b", "ok": None}],
            verify_app_cmd=self.cmd_for(shimbin),
        )
        self.assertEqual(result["status"], "gap", result)

    def test_no_pass_file_mixed_green_and_fail_is_fail(self) -> None:
        shimbin = make_shim_bin(self.tmp)
        result = sfv.verify_tier(
            base=self.base,
            pass2_checks=[{"name": "a", "ok": True}, {"name": "b", "ok": False}],
            verify_app_cmd=self.cmd_for(shimbin),
        )
        self.assertEqual(result["status"], "fail", result)

    def test_pass_file_exit0_with_pass2_fail_is_fail_by_precedence(self) -> None:
        self.add_pass_file()
        shimbin = make_shim_bin(self.tmp, run_exit=0)
        result = sfv.verify_tier(
            base=self.base,
            pass2_checks=[{"name": "a", "ok": False}],
            verify_app_cmd=self.cmd_for(shimbin),
        )
        self.assertEqual(result["status"], "fail", result)


    def test_fresh_self_checked_is_fail(self) -> None:
        payload = {
            "stages": [{"stage": "build", "checked_by": "code"}],
            "sdlc": {"verify": {"checked_by": "self_only"}},
            "self_checked": ["build"],
            "exit": 0,
        }
        shimbin = make_shim_bin(self.tmp, audit_payload=payload, audit_exit=0)
        result = sfv.fresh_tier(repo=self.tmp, verify_app_cmd=self.cmd_for(shimbin))
        self.assertEqual(result["tier"], "2A")
        self.assertEqual(result["status"], "fail", result)
        self.assertIn("build", result["detail"])

    def test_fresh_agent_checked_by_is_fail(self) -> None:
        payload = {
            "stages": [{"stage": "review", "checked_by": "agent"}],
            "sdlc": {},
            "self_checked": [],
            "exit": 0,
        }
        shimbin = make_shim_bin(self.tmp, audit_payload=payload, audit_exit=0)
        result = sfv.fresh_tier(repo=self.tmp, verify_app_cmd=self.cmd_for(shimbin))
        self.assertEqual(result["status"], "fail", result)
        self.assertIn("review", result["detail"])

    def test_fresh_nothing_checked_by_is_gap_naming_stage(self) -> None:
        payload = {
            "stages": [
                {"stage": "build", "checked_by": "code"},
                {"stage": "plan", "checked_by": "nothing"},
            ],
            "sdlc": {"verify": {"checked_by": "separate_reviewer"}},
            "self_checked": [],
            "exit": 4,
        }
        shimbin = make_shim_bin(self.tmp, audit_payload=payload, audit_exit=4)
        result = sfv.fresh_tier(repo=self.tmp, verify_app_cmd=self.cmd_for(shimbin))
        self.assertEqual(result["status"], "gap", result)
        self.assertIn("plan", result["detail"])

    def test_fresh_nothing_out_of_scope_is_pass(self) -> None:
        payload = {
            "stages": [
                {"stage": "plan", "checked_by": "separate_reviewer"},
                {"stage": "review", "checked_by": "code"},
                {"stage": "learn", "checked_by": "nothing"},
                {"stage": "live", "checked_by": "nothing"},
            ],
            "sdlc": {"verify": {"checked_by": "separate_reviewer"}},
            "self_checked": [],
            "exit": 4,
        }
        shimbin = make_shim_bin(self.tmp, audit_payload=payload, audit_exit=4)
        result = sfv.fresh_tier(repo=self.tmp, verify_app_cmd=self.cmd_for(shimbin))
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual(result["evidence"]["nothing_in_scope"], [])
        self.assertEqual(set(result["evidence"]["nothing_out_of_scope"]), {"learn", "live"})

    def _in_scope_nothing_payload(self) -> dict:
        return {
            "stages": [
                {"stage": "plan", "checked_by": "nothing"},
                {"stage": "review", "checked_by": "nothing"},
            ],
            "sdlc": {"verify": {"checked_by": "nothing"}},
            "self_checked": [],
            "exit": 4,
        }

    def _packet(self, spec: Path, **overrides) -> dict:
        packet = {
            "checker_session": "ses_checker",
            "builder_session": "ses_builder",
            "spec": str(spec),
            "sha256": hashlib.sha256(Path(spec).read_bytes()).hexdigest(),
            "verdict": "pass",
        }
        packet.update(overrides)
        return packet

    def _fresh_with_packet(self, packet: dict, spec: Path) -> dict:
        shimbin = make_shim_bin(
            self.tmp, audit_payload=self._in_scope_nothing_payload(), audit_exit=4
        )
        return sfv.fresh_tier(
            repo=self.tmp,
            verify_app_cmd=self.cmd_for(shimbin),
            builder_session="ses_builder",
            fresh_verdict=packet,
            spec_path=spec,
        )

    def test_fresh_packet_pass_satisfies_in_scope_gap(self) -> None:
        spec = self.tmp / "SKILL.md"
        spec.write_text("# fixture\n", encoding="utf-8")
        result = self._fresh_with_packet(self._packet(spec), spec)
        self.assertEqual(result["status"], "pass", result)
        self.assertTrue(result["evidence"]["fresh_packet"]["valid"])

    def test_fresh_packet_same_session_does_not_pass(self) -> None:
        spec = self.tmp / "SKILL.md"
        spec.write_text("# fixture\n", encoding="utf-8")
        result = self._fresh_with_packet(self._packet(spec, checker_session="ses_builder"), spec)
        self.assertEqual(result["status"], "gap", result)
        self.assertIn("distinct", result["evidence"]["fresh_packet"]["reason"])

    def test_fresh_packet_sha_mismatch_does_not_pass(self) -> None:
        spec = self.tmp / "SKILL.md"
        spec.write_text("# fixture\n", encoding="utf-8")
        stale = hashlib.sha256(b"older bytes\n").hexdigest()
        result = self._fresh_with_packet(self._packet(spec, sha256=stale), spec)
        self.assertEqual(result["status"], "gap", result)
        self.assertIn("sha256", result["evidence"]["fresh_packet"]["reason"])

    def test_fresh_packet_fail_verdict_fails_tier(self) -> None:
        spec = self.tmp / "SKILL.md"
        spec.write_text("# fixture\n", encoding="utf-8")
        result = self._fresh_with_packet(self._packet(spec, verdict="fail"), spec)
        self.assertEqual(result["status"], "fail", result)
        self.assertIn("fresh judge verdict fail", result["detail"])

    def test_load_fresh_verdict_tolerates_bad_json(self) -> None:
        bad = self.tmp / "verdict.json"
        bad.write_text("not json\n", encoding="utf-8")
        self.assertIsNone(sfv.load_fresh_verdict(bad))
        good = self.tmp / "verdict-good.json"
        good.write_text('{"verdict": "pass"}\n', encoding="utf-8")
        self.assertEqual(sfv.load_fresh_verdict(good), {"verdict": "pass"})

    def test_fresh_separate_reviewer_everywhere_is_pass(self) -> None:
        payload = {
            "stages": [
                {"stage": "plan", "checked_by": "separate_reviewer"},
                {"stage": "review", "checked_by": "separate_reviewer"},
            ],
            "sdlc": {
                "align": {"checked_by": "human"},
                "verify": {"checked_by": "separate_reviewer"},
            },
            "self_checked": [],
            "exit": 0,
        }
        shimbin = make_shim_bin(self.tmp, audit_payload=payload, audit_exit=0)
        result = sfv.fresh_tier(repo=self.tmp, verify_app_cmd=self.cmd_for(shimbin))
        self.assertEqual(result["status"], "pass", result)

    def test_fresh_audit_exit4_with_json_still_parses(self) -> None:
        payload = {
            "stages": [{"stage": "build", "checked_by": "separate_reviewer"}],
            "sdlc": {"verify": {"checked_by": "separate_reviewer"}},
            "self_checked": [],
            "exit": 4,
        }
        shimbin = make_shim_bin(self.tmp, audit_payload=payload, audit_exit=4)
        result = sfv.fresh_tier(repo=self.tmp, verify_app_cmd=self.cmd_for(shimbin))
        self.assertNotEqual(result["status"], "unconfigured", result)
        self.assertEqual(result["status"], "pass", result)

    def test_fresh_unparseable_is_unconfigured(self) -> None:
        shimbin = make_shim_bin(self.tmp, audit_payload="not json", audit_exit=0)
        result = sfv.fresh_tier(repo=self.tmp, verify_app_cmd=self.cmd_for(shimbin))
        self.assertEqual(result["status"], "unconfigured", result)

    def test_fresh_missing_binary_is_unconfigured(self) -> None:
        result = sfv.fresh_tier(
            repo=self.tmp, verify_app_cmd=[str(self.tmp / "no-such-verify-app")]
        )
        self.assertEqual(result["status"], "unconfigured", result)


    def test_check_packet_hashes_spec(self) -> None:
        spec = self.tmp / "spec.md"
        content = b"pinned spec bytes\n"
        spec.write_bytes(content)
        packet = sfv.check_packet(spec, "ses_builder")
        self.assertEqual(packet["spec"], str(spec))
        self.assertEqual(packet["sha256"], hashlib.sha256(content).hexdigest())
        self.assertEqual(packet["builder_session"], "ses_builder")

    def test_validate_fresh(self) -> None:
        self.assertFalse(sfv.validate_fresh("ses_a", "ses_a"))
        self.assertTrue(sfv.validate_fresh("ses_a", "ses_b"))
        self.assertFalse(sfv.validate_fresh("ses_a", ""))
        self.assertFalse(sfv.validate_fresh("ses_a", None))


if __name__ == "__main__":
    unittest.main()
