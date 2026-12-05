"""Control probes for guard-hooks destructive-command detection.

Run: python3 glitch-cat/guard-hooks/tests/test_detection.py -v
The blocked cases are the gate; the allowed cases are negative controls —
a gate that cannot pass a benign command is not a gate either.
"""

import json
import os
import re
import shutil
import subprocess
import unittest
import uuid
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin" / "guard-hooks"
PY_GUARD = Path(__file__).resolve().parent.parent / "scripts" / "guard.py"
GUARD_DIR = Path(__file__).resolve().parent.parent

# Every probe subprocess inherits a scratch audit ledger: no test run may
# ever append to the machine ledger at ~/.local/state/guard-hooks/.
os.environ["GUARD_AUDIT_LOG"] = "/tmp/opencode/gh-test-detection-ledger.jsonl"

AUDIT_LEDGER = Path("/tmp/opencode/guard-audit-test.jsonl")
LEDGER_KEYS = {"at", "decision", "tier", "command", "reason"}
AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def check(command: str) -> int:
    return subprocess.run(
        [str(BIN), "check", "--", command],
        capture_output=True,
        text=True,
    ).returncode


def check_env(command: str, ledger: Path) -> subprocess.CompletedProcess:
    """Rust gate with GUARD_AUDIT_LOG pinned to a scratch ledger path."""
    env = dict(os.environ)
    env["GUARD_AUDIT_LOG"] = str(ledger)
    return subprocess.run(
        [str(BIN), "check", "--", command],
        capture_output=True,
        text=True,
        env=env,
    )


def check_py(command: str, ledger: Path) -> subprocess.CompletedProcess:
    """Python parity gate, cwd = the guard-hooks dir (same config.json)."""
    env = dict(os.environ)
    env["GUARD_AUDIT_LOG"] = str(ledger)
    return subprocess.run(
        ["python3", "scripts/guard.py", "check", "--", command],
        capture_output=True,
        text=True,
        cwd=str(GUARD_DIR),
        env=env,
    )


def read_entries(ledger: Path) -> list:
    # The two gates emit JSONL with different spacing, so entries are always
    # parsed with json.loads — never compared as raw strings.
    entries = []
    if ledger.is_file():
        for line in ledger.read_text().splitlines():
            if line.strip():
                entries.append(json.loads(line))
    return entries


def fresh_ledger(case: unittest.TestCase, tag: str) -> Path:
    ledger = Path(f"/tmp/opencode/gh-{tag}-{uuid.uuid4().hex[:8]}.jsonl")
    ledger.unlink(missing_ok=True)
    case.addCleanup(ledger.unlink, missing_ok=True)
    return ledger


def allow_rust(ledger: Path, tokens: list, reason: str = None) -> subprocess.CompletedProcess:
    argv = [str(BIN), "allow"]
    if reason is not None:
        argv += ["--reason", reason]
    argv += ["--"] + tokens
    env = dict(os.environ)
    env["GUARD_AUDIT_LOG"] = str(ledger)
    return subprocess.run(argv, capture_output=True, text=True, env=env)


def allow_py(ledger: Path, tokens: list, reason: str = None) -> subprocess.CompletedProcess:
    argv = ["python3", "scripts/guard.py", "allow"]
    if reason is not None:
        argv += ["--reason", reason]
    argv += ["--"] + tokens
    env = dict(os.environ)
    env["GUARD_AUDIT_LOG"] = str(ledger)
    return subprocess.run(
        argv, capture_output=True, text=True, env=env, cwd=str(GUARD_DIR)
    )


BLOCKED = [
    # original pattern
    "rm -rf /",
    "rm -rf /home/rodri",
    # flag permutations found in the re-review
    "rm -r -f /",
    "rm --force --recursive /tmp",
    "rm -fr ~",
    "rm -f -r /tmp",
    "rm -Rf *",
    "rm -r $HOME",
    # relative-path bypasses found in the re-review
    "rm -rf ./relative",
    "rm -rf .",
    "rm -rf ..",
    "rm -rf foo/../bar",
    # second review: bare -- terminator and leading flags without r/f
    "rm -rf -- /",
    "rm -r -f -- /",
    "rm --force --recursive -- .",
    "rm -rf -- ./relative",
    "rm -rf -- ..",
    "rm -v -rf /",
    "rm -v -r -f /",
    "rm -f -v -r /",
    "rm -i -rf ..",
    "rm -d -rf ./relative",
    "rm -I -rf /",
    "rm --interactive=never -rf /",
    # chaining / wrappers must still be caught
    "sudo rm -rf /",
    "/bin/rm -rf /",
    "command rm -rf /",
    "env rm -rf /",
    "ls; rm -rf /",
    "A=1 rm -rf /",
    # pre-existing forbidden commands must still fire
    "git push --force origin main",
    "git reset --hard HEAD~1",
    "drop table users",
    "chmod -R 777 /tmp",
]

ALLOWED = [
    "ls",
    "git status",
    "python3 -m pytest tests -q",
    # variable targets are legitimate (sync_skills uses these)
    "rm -rf $X",
    'rm -rf "${entry:?}"',
]

# (command, expected exit, ledger decision, ledger tier). A tier ROOT never
# matches its own /** pattern, so it classifies as unclassified. decision
# None means the case must not write any tier ledger entry.
TIER_CASES = [
    # scratch allows: recursive rm under a scratch root is permitted + audited
    ("rm -r /tmp/opencode/kem-mut1", 0, "allow-audit", "scratch"),
    ("rm -r $TMPDIR/junk", 0, "allow-audit", "scratch"),
    ("rm -r ~/.t3/worktrees/orchid-pi/t3-xyz", 0, "allow-audit", "scratch"),
    # home escalations
    ("rm -r ~/.local/state/state-compactor/sessions/ses_probe", 1, "escalate", "home"),
    ("rm -r /home/rodri/anything", 1, "escalate", "home"),
    ("rm -rf $HOME/notes", 1, "escalate", "home"),
    # home ROOT stays unclassified
    ("rm -rf /home/rodri", 1, "escalate", "unclassified"),
    ("rm -fr ~", 1, "escalate", "unclassified"),
    # protected denies (matched by basename of the full path)
    ("rm -rf ~/src/my-agent-skills/AGENTS.md", 1, "deny", "protected"),
    ("rm -rf /home/rodri/x/AGENTS.md", 1, "deny", "protected"),
    # unclassified escalations (default-deny)
    ("rm -r /var/lib/x", 1, "escalate", "unclassified"),
    ("rm -rf /tmp", 1, "escalate", "unclassified"),
    ("rm --force --recursive /tmp", 1, "escalate", "unclassified"),
    ("rm -f -r /tmp", 1, "escalate", "unclassified"),
    # worst target wins across mixed severities
    ("rm -rf /tmp/a ~/src/my-agent-skills/AGENTS.md", 1, "deny", "protected"),
    ("rm -rf /var/lib/y /home/rodri/z", 1, "escalate", "home"),
    ("rm -rf /home/rodri/z /var/lib/y", 1, "escalate", "home"),
    # closed blind spot: flags after the target still trigger tier evaluation
    ("rm /home/rodri -rf", 1, "escalate", "unclassified"),
    # force-only: no r flag means no tier evaluation at all
    ("rm -f /home/rodri/single", 0, None, None),
    # classic gate stays hard through a scratch tier target
    ("rm -rf /tmp/x; git push --force origin main", 1, None, None),
]


class DetectionControl(unittest.TestCase):
    def test_destructive_commands_are_blocked(self):
        for command in BLOCKED:
            with self.subTest(command=command):
                self.assertEqual(check(command), 1, f"gate failed to block: {command}")

    def test_benign_commands_are_allowed(self):
        for command in ALLOWED:
            with self.subTest(command=command):
                self.assertEqual(check(command), 0, f"gate wrongly blocked: {command}")


class TierMatrixControl(unittest.TestCase):
    def test_tier_matrix(self):
        for command, expected, decision, tier in TIER_CASES:
            with self.subTest(command=command):
                ledger = fresh_ledger(self, "tier")
                proc = check_env(command, ledger)
                self.assertEqual(
                    proc.returncode, expected, f"tier gate wrong verdict: {command}"
                )
                entries = read_entries(ledger)
                if decision is None:
                    self.assertEqual(
                        entries, [], f"unexpected tier ledger entry: {command}"
                    )
                    continue
                self.assertEqual(
                    len(entries), 1, f"want exactly one ledger entry: {command}"
                )
                self.assertEqual(entries[0]["decision"], decision, command)
                self.assertEqual(entries[0]["tier"], tier, command)


class ParityControl(unittest.TestCase):
    def test_parity_sweep(self):
        for command, expected, _decision, _tier in TIER_CASES:
            with self.subTest(command=command):
                rc_rust = check_env(command, fresh_ledger(self, "parity")).returncode
                rc_py = check_py(command, fresh_ledger(self, "parity")).returncode
                self.assertEqual(
                    rc_rust, rc_py, f"gates disagree on exit code: {command}"
                )
                self.assertEqual(
                    rc_py, expected, f"python gate wrong verdict: {command}"
                )


class AuditLedgerControl(unittest.TestCase):
    # (expected exit, decision, tier, command)
    SHAPE_CASES = [
        (0, "allow-audit", "scratch", "rm -r /tmp/opencode/kem-mut1"),
        (1, "escalate", "home", "rm -rf $HOME/notes"),
        (1, "deny", "protected", "rm -rf /home/rodri/x/AGENTS.md"),
    ]

    def test_ledger_entry_shape(self):
        for gate, runner in (("rust", check_env), ("py", check_py)):
            for expected, decision, tier, command in self.SHAPE_CASES:
                with self.subTest(gate=gate, decision=decision, tier=tier):
                    AUDIT_LEDGER.unlink(missing_ok=True)
                    self.addCleanup(AUDIT_LEDGER.unlink, missing_ok=True)
                    proc = runner(command, AUDIT_LEDGER)
                    self.assertEqual(proc.returncode, expected, command)
                    entries = read_entries(AUDIT_LEDGER)
                    self.assertEqual(len(entries), 1, command)
                    entry = entries[0]
                    self.assertEqual(set(entry), LEDGER_KEYS, entry)
                    self.assertTrue(AT_RE.match(entry["at"]), entry["at"])
                    self.assertEqual(entry["decision"], decision, entry)
                    self.assertEqual(entry["tier"], tier, entry)
                    self.assertEqual(entry["command"], command, entry)
                    self.assertTrue(entry["reason"], entry)


class BypassControl(unittest.TestCase):
    def test_bypass_gate(self):
        for gate, allow in (("rust", allow_rust), ("py", allow_py)):
            with self.subTest(gate=gate, case="missing --reason refused"):
                ledger = fresh_ledger(self, "bypass")
                proc = allow(ledger, ["echo", "ok"], reason=None)
                self.assertEqual(proc.returncode, 2, f"{gate}: allow must demand --reason")
                self.assertNotIn("ok", proc.stdout, f"{gate}: nothing may run without --reason")

            with self.subTest(gate=gate, case="unclassified bypass runs for real"):
                ledger = fresh_ledger(self, "bypass")
                probe = Path(f"/var/tmp/gh-b4-probe-{gate}-{uuid.uuid4().hex[:6]}")
                probe.mkdir(parents=True)
                self.addCleanup(shutil.rmtree, probe, ignore_errors=True)
                proc = allow(ledger, ["rm", "-r", str(probe)], reason="probe")
                self.assertEqual(proc.returncode, 0, f"{gate}: bypassed rm must succeed")
                self.assertFalse(probe.exists(), f"{gate}: bypassed rm must actually run")
                entries = read_entries(ledger)
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0]["decision"], "bypass")
                self.assertEqual(entries[0]["tier"], "unclassified")

            with self.subTest(gate=gate, case="home tier holds"):
                ledger = fresh_ledger(self, "bypass")
                nope = f"/home/rodri/gh-b4-nope-{uuid.uuid4().hex[:6]}"
                proc = allow(ledger, ["rm", "-r", nope], reason="probe")
                self.assertEqual(proc.returncode, 1, f"{gate}: allow must not override home")
                entries = read_entries(ledger)
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0]["decision"], "escalate")
                self.assertEqual(entries[0]["tier"], "home")

            with self.subTest(gate=gate, case="protected tier holds"):
                ledger = fresh_ledger(self, "bypass")
                proc = allow(ledger, ["rm", "-rf", "~/src/my-agent-skills/AGENTS.md"], reason="probe")
                self.assertEqual(proc.returncode, 1, f"{gate}: allow must not override deny")
                entries = read_entries(ledger)
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0]["decision"], "deny")
                self.assertEqual(entries[0]["tier"], "protected")

            with self.subTest(gate=gate, case="mixed severity not smuggled"):
                ledger = fresh_ledger(self, "bypass")
                proc = allow(ledger, ["rm", "-rf", "/var/lib/y", "/home/rodri/z"], reason="probe")
                self.assertEqual(proc.returncode, 1, f"{gate}: worst target must win over allow")

            with self.subTest(gate=gate, case="no tier context bypass"):
                ledger = fresh_ledger(self, "bypass")
                proc = allow(ledger, ["echo", "ok"], reason="probe")
                self.assertEqual(proc.returncode, 0, f"{gate}: plain echo must run")
                entries = read_entries(ledger)
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0]["decision"], "bypass")
                self.assertEqual(entries[0]["tier"], "unclassified")


if __name__ == "__main__":
    unittest.main(verbosity=2)
