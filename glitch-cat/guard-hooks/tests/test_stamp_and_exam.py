"""Control probes for guard-hooks commit stamp (`check-stamp`) and exam lock (`check-exam`).

Run: python3 glitch-cat/guard-hooks/tests/test_stamp_and_exam.py -v
"""

import json
import os
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

GUARD_DIR = Path(__file__).resolve().parent.parent
BIN = GUARD_DIR / "bin" / "guard-hooks"


def run_gate(gate: str, argv: list[str], extra_env: dict[str, str] | None = None,
             cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["GUARD_AUDIT_LOG"] = "/tmp/opencode/gh-test-stamp-ledger.jsonl"
    if extra_env:
        env.update(extra_env)
    cmd = [str(BIN)] + argv if gate == "rust" else ["python3", "scripts/guard.py"] + argv
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        cwd=str(cwd or GUARD_DIR),
        env=env,
    )


class StampAndExamParityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gh-stamp-"))
        self.ledger = self.tmp / f"ledger-{uuid.uuid4().hex[:8]}.jsonl"
        self.state = self.tmp / f"state-{uuid.uuid4().hex[:8]}.json"

    def test_stamp_modes_and_escape_hatch(self):
        for gate in ("rust", "py"):
            with self.subTest(gate=gate):
                sess = f"sess-{gate}-{uuid.uuid4().hex[:6]}"
                base_env = {
                    "GUARD_AUDIT_LOG": str(self.ledger),
                    "GUARD_STAMP_STATE": str(self.state),
                    "GUARD_SESSION_ID": sess,
                }
                off_res = run_gate(gate, ["check-stamp", "--mode", "off", "--message", "wip", "--json"], base_env)
                self.assertEqual(off_res.returncode, 0, off_res.stderr)
                self.assertTrue(json.loads(off_res.stdout)["allowed"])

                obs_res = run_gate(gate, ["check-stamp", "--mode", "observe", "--message", "wip", "--json"], base_env)
                self.assertEqual(obs_res.returncode, 0, obs_res.stderr)
                obs_data = json.loads(obs_res.stdout)
                self.assertTrue(obs_data["allowed"])
                self.assertTrue(obs_data["observed_miss"])

                b1 = run_gate(gate, ["check-stamp", "--mode", "enforce", "--escape-after", "2", "--message", "wip", "--json"], base_env)
                self.assertEqual(b1.returncode, 1)
                self.assertFalse(json.loads(b1.stdout)["allowed"])

                b2 = run_gate(gate, ["check-stamp", "--mode", "enforce", "--escape-after", "2", "--message", "wip", "--json"], base_env)
                self.assertEqual(b2.returncode, 1)
                self.assertEqual(json.loads(b2.stdout)["blocks"], 2)

                esc = run_gate(gate, ["check-stamp", "--mode", "enforce", "--escape-after", "2", "--message", "wip", "--json"], base_env)
                self.assertEqual(esc.returncode, 0, esc.stdout)
                esc_data = json.loads(esc.stdout)
                self.assertTrue(esc_data["allowed"])
                self.assertTrue(esc_data["escaped"])

                ok_msg = "fix bug\n\nVerified-by: pytest -q\n# git comment\n"
                ok_res = run_gate(gate, ["check-stamp", "--mode", "enforce", "--message", ok_msg, "--json"], base_env)
                self.assertEqual(ok_res.returncode, 0)
                self.assertEqual(json.loads(ok_res.stdout)["verified_by"], "pytest -q")

                none_fail = run_gate(gate, ["check-stamp", "--mode", "enforce", "--message", "wip\n\nVerified-by: none", "--json"], base_env)
                self.assertEqual(none_fail.returncode, 1)

                none_ok = run_gate(gate, ["check-stamp", "--mode", "enforce", "--allow-none", "--message", "wip\n\nVerified-by: none", "--json"], base_env)
                self.assertEqual(none_ok.returncode, 0)

                merge_ok = run_gate(gate, ["check-stamp", "--mode", "enforce", "--message", "Merge branch 'main'", "--json"], base_env)
                self.assertEqual(merge_ok.returncode, 0)

    def test_stamp_file_flag_and_comment_stripping(self):
        msg_file = self.tmp / "COMMIT_EDITMSG"
        msg_file.write_text("chore: update\n# Verified-by: commented-out\n", encoding="utf-8")
        for gate in ("rust", "py"):
            with self.subTest(gate=gate):
                res = run_gate(gate, [
                    "check-stamp", "--mode", "enforce", "--escape-after", "0",
                    "--file", str(msg_file), "--json",
                ], {"GUARD_AUDIT_LOG": str(self.ledger), "GUARD_STAMP_STATE": str(self.state)})
                self.assertEqual(res.returncode, 1, res.stdout)

    def test_exam_lock_parity(self):
        for gate in ("rust", "py"):
            with self.subTest(gate=gate):
                env = {"GUARD_AUDIT_LOG": str(self.ledger)}
                unlocked = run_gate(gate, ["check-exam", "--file", ".verify/pass.json", "--json"], env)
                self.assertEqual(unlocked.returncode, 0)
                u_data = json.loads(unlocked.stdout)
                self.assertTrue(u_data["allowed"])
                self.assertFalse(u_data["locked"])
                self.assertEqual(u_data["matched"], [".verify/pass.json"])

                locked_hit = run_gate(gate, ["check-exam", "--enforce", "--file", ".verify/pass.json", "--file", "REVIEW.md", "--json"], env)
                self.assertEqual(locked_hit.returncode, 1)
                l_data = json.loads(locked_hit.stdout)
                self.assertFalse(l_data["allowed"])
                self.assertTrue(l_data["locked"])
                self.assertEqual(l_data["matched"], [".verify/pass.json", "REVIEW.md"])

                locked_clean = run_gate(gate, ["check-exam", "--enforce", "--file", "src/app.py", "--json"], env)
                self.assertEqual(locked_clean.returncode, 0)
                self.assertTrue(json.loads(locked_clean.stdout)["allowed"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
