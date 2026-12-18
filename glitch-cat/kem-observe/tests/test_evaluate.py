"""Registry-check evaluation tests; the runner is always a fake."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPT = SKILL / "_tools" / "evaluate.py"
SPEC = importlib.util.spec_from_file_location("kem_observe_evaluate", SCRIPT)
EVAL = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(EVAL)

REPO_ROOT = Path(__file__).resolve().parents[3]


class FakeRunner:
    def __init__(self, returncode=0, stdout="ok\n", stderr="", exc=None):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.exc = exc
        self.calls = []

    def __call__(self, argv, cwd, timeout):
        self.calls.append((list(argv), cwd, timeout))
        if self.exc is not None:
            raise self.exc
        return subprocess.CompletedProcess(
            argv, returncode=self.returncode, stdout=self.stdout, stderr=self.stderr
        )


def registry_with(entry):
    return {"demo": entry}


def base_entry(**overrides):
    entry = {
        "command": ["fake-check", "--flag"],
        "cwd": ".",
        "timeoutSeconds": 42,
        "scoreName": "verification",
    }
    entry.update(overrides)
    return entry


class RunCheckTests(unittest.TestCase):
    def test_exit_zero_scores_one_and_names_argv_exit_and_commit(self):
        runner = FakeRunner(returncode=0, stdout="all good\n")
        result = EVAL.run_check(
            "demo", registry_with(base_entry()), runner=runner, git_sha=lambda: "abc1234"
        )
        self.assertEqual(result["value"], 1.0)
        self.assertEqual(result["detail"], "exit 0")
        self.assertTrue(
            result["comment"].startswith("check: fake-check --flag (exit 0, "),
            result["comment"],
        )
        self.assertIn(", commit abc1234) :: all good", result["comment"])
        self.assertEqual(
            result["command"], ["fake-check", "--flag"]
        )
        self.assertEqual(result["cwd"], str(REPO_ROOT.resolve()))
        self.assertEqual(result["timeoutSeconds"], 42)
        self.assertEqual(result["scoreName"], "verification")
        argv, cwd, timeout = runner.calls[0]
        self.assertEqual(argv, ["fake-check", "--flag"])
        self.assertEqual(cwd, str(REPO_ROOT.resolve()))
        self.assertEqual(timeout, 42.0)

    def test_exit_nonzero_scores_zero(self):
        runner = FakeRunner(returncode=3, stdout="", stderr="boom\n")
        result = EVAL.run_check(
            "demo", registry_with(base_entry()), runner=runner, git_sha=lambda: "abc1234"
        )
        self.assertEqual(result["value"], 0.0)
        self.assertEqual(result["detail"], "exit 3")
        self.assertIn("(exit 3, ", result["comment"])
        self.assertIn("boom", result["comment"])

    def test_timeout_scores_zero_with_timeout_detail_and_comment(self):
        runner = FakeRunner(exc=subprocess.TimeoutExpired(cmd=["fake-check"], timeout=42))
        result = EVAL.run_check(
            "demo", registry_with(base_entry()), runner=runner, git_sha=lambda: "abc1234"
        )
        self.assertEqual(result["value"], 0.0)
        self.assertEqual(result["detail"], "timeout")
        self.assertIn("timeout", result["comment"])
        self.assertIn("commit abc1234", result["comment"])

    def test_unknown_skill_raises_exit_code_3_without_running(self):
        runner = FakeRunner()
        with self.assertRaises(EVAL.SkillNotRegisteredError) as caught:
            EVAL.run_check(
                "nope", registry_with(base_entry()), runner=runner, git_sha=lambda: "abc1234"
            )
        self.assertEqual(caught.exception.exit_code, 3)
        self.assertEqual(runner.calls, [])

    def test_dirty_sha_suffix_from_fake_git_sha(self):
        runner = FakeRunner(returncode=0)
        result = EVAL.run_check(
            "demo",
            registry_with(base_entry()),
            runner=runner,
            git_sha=lambda: "deadbee+dirty",
        )
        self.assertIn("commit deadbee+dirty", result["comment"])

    def test_defaults_applied_for_missing_optional_entry_keys(self):
        runner = FakeRunner(returncode=0)
        result = EVAL.run_check(
            "demo",
            registry_with({"command": ["fake-check"]}),
            runner=runner,
            git_sha=lambda: "abc1234",
        )
        self.assertEqual(result["timeoutSeconds"], 300)
        self.assertEqual(result["scoreName"], "verification")
        self.assertEqual(result["cwd"], str(REPO_ROOT.resolve()))
        self.assertEqual(runner.calls[0][2], 300.0)

    def test_secret_in_output_is_redacted(self):
        secret = "sk-lf-" + "x" * 40
        runner = FakeRunner(returncode=0, stdout=f"leak {secret} end\n")
        result = EVAL.run_check(
            "demo", registry_with(base_entry()), runner=runner, git_sha=lambda: "abc1234"
        )
        self.assertNotIn(secret, result["comment"])
        self.assertNotIn("sk-lf-", result["comment"])
        self.assertIn("[REDACTED]", result["comment"])

    def test_secret_redacted_before_truncation_at_tail_boundary(self):
        secret = "sk-lf-" + "y" * 50
        runner = FakeRunner(returncode=0, stdout="a" * 590 + secret + " tail\n")
        result = EVAL.run_check(
            "demo", registry_with(base_entry()), runner=runner, git_sha=lambda: "abc1234"
        )
        self.assertNotIn(secret, result["comment"])
        self.assertNotIn("sk-lf-", result["comment"])
        self.assertLessEqual(len(result["comment"]), 1000)

    def test_long_output_tail_and_comment_are_capped(self):
        runner = FakeRunner(returncode=1, stdout="z" * 5000)
        result = EVAL.run_check(
            "demo", registry_with(base_entry()), runner=runner, git_sha=lambda: "abc1234"
        )
        self.assertLessEqual(len(result["comment"]), 1000)
        tail = result["comment"].split(" :: ", 1)[1]
        self.assertLessEqual(len(tail), 600)

    def test_runner_oserror_scores_zero_with_runner_error_detail(self):
        runner = FakeRunner(exc=FileNotFoundError("missing binary: fake-check"))
        result = EVAL.run_check(
            "demo", registry_with(base_entry()), runner=runner, git_sha=lambda: "abc1234"
        )
        self.assertEqual(result["value"], 0.0)
        self.assertEqual(
            result["detail"], "runner-error: FileNotFoundError: missing binary: fake-check"
        )
        self.assertIn("(exit error, ", result["comment"])
        self.assertIn("commit abc1234", result["comment"])
        self.assertIn(
            "runner-error: FileNotFoundError: missing binary: fake-check", result["comment"]
        )
        self.assertEqual(result["command"], ["fake-check", "--flag"])
        self.assertEqual(result["cwd"], str(REPO_ROOT.resolve()))
        self.assertEqual(len(runner.calls), 1)

    def test_runner_oserror_subclasses_and_empty_message_score_zero(self):
        cases = [
            (PermissionError("cannot execute fake-check"), "PermissionError"),
            (OSError("boom"), "OSError"),
            (OSError(), "OSError"),
        ]
        for exc, class_name in cases:
            with self.subTest(exc=repr(exc)):
                runner = FakeRunner(exc=exc)
                result = EVAL.run_check(
                    "demo",
                    registry_with(base_entry()),
                    runner=runner,
                    git_sha=lambda: "abc1234",
                )
                self.assertEqual(result["value"], 0.0)
                self.assertTrue(
                    result["detail"].startswith(f"runner-error: {class_name}:"),
                    result["detail"],
                )
                self.assertIn("(exit error, ", result["comment"])

    def test_runner_oserror_secret_in_message_is_redacted(self):
        secret = "sk-lf-" + "q" * 40
        runner = FakeRunner(exc=FileNotFoundError(f"missing {secret} binary"))
        result = EVAL.run_check(
            "demo", registry_with(base_entry()), runner=runner, git_sha=lambda: "abc1234"
        )
        self.assertEqual(result["value"], 0.0)
        self.assertNotIn(secret, result["detail"])
        self.assertNotIn(secret, result["comment"])
        self.assertNotIn("sk-lf-", result["detail"])
        self.assertNotIn("sk-lf-", result["comment"])
        self.assertIn("[REDACTED]", result["detail"])
        self.assertIn("[REDACTED]", result["comment"])

    def test_runner_oserror_long_message_is_capped_in_detail_and_comment(self):
        runner = FakeRunner(exc=OSError("x" * 5000))
        result = EVAL.run_check(
            "demo", registry_with(base_entry()), runner=runner, git_sha=lambda: "abc1234"
        )
        self.assertEqual(result["value"], 0.0)
        self.assertTrue(result["detail"].startswith("runner-error: OSError: "))
        self.assertLessEqual(len(result["detail"]), 600)
        self.assertLessEqual(len(result["comment"]), 1000)

    def test_default_runner_missing_binary_scores_zero_with_runner_error(self):
        result = EVAL.run_check(
            "demo",
            registry_with(base_entry(command=["kem-observe-missing-binary-9f8e7d6c"])),
            git_sha=lambda: "abc1234",
        )
        self.assertEqual(result["value"], 0.0)
        self.assertTrue(
            result["detail"].startswith("runner-error: FileNotFoundError:"),
            result["detail"],
        )
        self.assertIn("(exit error, ", result["comment"])
        self.assertIn("commit abc1234", result["comment"])

    def test_git_sha_failures_and_nonsense_yield_unknown_commit(self):
        def raising():
            raise RuntimeError("boom")

        def raising_with_arg(repo_root):
            raise OSError("git missing")

        cases = [
            ("raising", raising),
            ("raising_with_arg", raising_with_arg),
            ("none", lambda: None),
            ("empty", lambda: ""),
            ("whitespace", lambda: "   \n\t"),
            ("int", lambda: 123),
            ("list", lambda: ["abc1234"]),
            ("bytes", lambda: b"abc1234"),
            ("object", lambda: object()),
            ("non_callable_str", "abc1234"),
            ("non_callable_int", 123),
        ]
        for label, git_sha in cases:
            with self.subTest(label=label):
                runner = FakeRunner(returncode=0)
                result = EVAL.run_check(
                    "demo", registry_with(base_entry()), runner=runner, git_sha=git_sha
                )
                self.assertEqual(result["value"], 1.0)
                self.assertIn("commit unknown)", result["comment"])

    def test_git_sha_with_broken_signature_yields_unknown_commit(self):
        class BrokenSignatureNone:
            @property
            def __signature__(self):
                raise ValueError("no signature")

            def __call__(self):
                return None

        class BrokenSignatureRaising:
            @property
            def __signature__(self):
                raise ValueError("no signature")

            def __call__(self):
                raise RuntimeError("boom")

        for git_sha in (BrokenSignatureNone(), BrokenSignatureRaising()):
            with self.subTest(git_sha=type(git_sha).__name__):
                runner = FakeRunner(returncode=0)
                result = EVAL.run_check(
                    "demo", registry_with(base_entry()), runner=runner, git_sha=git_sha
                )
                self.assertIn("commit unknown)", result["comment"])

    def test_default_git_sha_failure_yields_unknown(self):
        missing_root = Path(tempfile.mkdtemp()) / "missing"
        self.assertEqual(EVAL._call_git_sha(None, missing_root), "unknown")

    def test_git_sha_padded_string_is_stripped(self):
        runner = FakeRunner(returncode=0)
        result = EVAL.run_check(
            "demo",
            registry_with(base_entry()),
            runner=runner,
            git_sha=lambda: "  abc1234  ",
        )
        self.assertIn("commit abc1234)", result["comment"])

    def test_comment_truncation_cuts_tail_to_exactly_1000_preserving_prefix(self):
        argv = ["x" * 400, "y" * 200]
        runner = FakeRunner(returncode=1, stdout="z" * 5000)
        result = EVAL.run_check(
            "demo",
            registry_with(base_entry(command=argv)),
            runner=runner,
            git_sha=lambda: "abc1234",
        )
        comment = result["comment"]
        self.assertEqual(len(comment), 1000)
        self.assertTrue(
            comment.startswith("check: " + " ".join(argv) + " (exit 1, "), comment[:120]
        )
        self.assertIn(", commit abc1234) :: ", comment)
        tail = comment.split(" :: ", 1)[1]
        self.assertEqual(set(tail), {"z"})
        self.assertLess(len(tail), 600)
        self.assertEqual(len(tail), 1000 - (len(comment) - len(tail)))

    def test_comment_truncation_when_prefix_alone_exceeds_limit_preserves_commit(self):
        argv = ["x" * 1200]
        runner = FakeRunner(returncode=1, stdout="z" * 5000)
        result = EVAL.run_check(
            "demo",
            registry_with(base_entry(command=argv)),
            runner=runner,
            git_sha=lambda: "abc1234",
        )
        comment = result["comment"]
        self.assertEqual(len(comment), 1000)
        self.assertTrue(comment.startswith("check: "))
        self.assertIn("x" * 100, comment)
        self.assertIn("(exit 1, ", comment)
        self.assertIn("commit abc1234", comment)
        self.assertTrue(comment.endswith("commit abc1234) :: "))
        self.assertNotIn("zzz", comment)


class LoadRegistryTests(unittest.TestCase):
    def _write_registry(self, payload):
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8"
        )
        with handle:
            if isinstance(payload, str):
                handle.write(payload)
            else:
                json.dump(payload, handle)
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        return Path(handle.name)

    def test_seeded_registry_has_kem_observe_and_kem_mode_entries(self):
        registry = EVAL.load_registry()
        self.assertEqual(
            registry["kem-observe"]["command"],
            [
                "python3",
                "-m",
                "unittest",
                "discover",
                "-s",
                "glitch-cat/kem-observe/tests",
                "-p",
                "test_*.py",
            ],
        )
        self.assertEqual(
            registry["kem-mode"]["command"],
            [
                "python3",
                "-m",
                "unittest",
                "discover",
                "-s",
                "glitch-cat/kem-mode/tests",
                "-p",
                "test_routing_coverage.py",
            ],
        )
        for entry in registry.values():
            self.assertEqual(entry["cwd"], str(REPO_ROOT.resolve()))
            self.assertEqual(entry["timeoutSeconds"], 300)
            self.assertEqual(entry["scoreName"], "verification")
            command = entry["command"]
            if command[:3] == ["python3", "-m", "unittest"] and "discover" in command:
                self.assertIn("-s", command)
                start_dir = command[command.index("-s") + 1]
                self.assertTrue(
                    (Path(entry["cwd"]) / start_dir).is_dir(),
                    f"missing unittest start dir: {start_dir}",
                )

    def test_missing_registry_raises_exit_code_3(self):
        missing = Path(tempfile.mkdtemp()) / "absent.json"
        with self.assertRaises(EVAL.SkillNotRegisteredError) as caught:
            EVAL.load_registry(missing)
        self.assertEqual(caught.exception.exit_code, 3)

    def test_unreadable_registry_directory_raises_exit_code_3(self):
        directory = Path(tempfile.mkdtemp())
        with self.assertRaises(EVAL.SkillNotRegisteredError) as caught:
            EVAL.load_registry(directory)
        self.assertEqual(caught.exception.exit_code, 3)

    def test_invalid_json_raises_exit_code_3(self):
        path = self._write_registry("{not json")
        with self.assertRaises(EVAL.SkillNotRegisteredError) as caught:
            EVAL.load_registry(path)
        self.assertEqual(caught.exception.exit_code, 3)

    def test_non_object_top_level_raises(self):
        path = self._write_registry(["demo"])
        with self.assertRaises(EVAL.SkillNotRegisteredError) as caught:
            EVAL.load_registry(path)
        self.assertEqual(caught.exception.exit_code, 3)

    def test_malformed_entries_raise(self):
        bad_entries = [
            {"demo": {"command": []}},
            {"demo": {"command": ["ok", ""]}},
            {"demo": {"command": "fake-check"}},
            {"demo": {"command": ["ok"], "timeoutSeconds": 0}},
            {"demo": {"command": ["ok"], "timeoutSeconds": 901}},
            {"demo": {"command": ["ok"], "timeoutSeconds": "fast"}},
            {"demo": {"command": ["ok"], "scoreName": "bad name!"}},
            {"demo": {"command": ["ok"], "cwd": "../outside"}},
            {"demo": {"command": ["ok"], "cwd": 7}},
            {"demo": "not-an-entry"},
            {"demo": {}},
        ]
        for payload in bad_entries:
            with self.subTest(payload=payload):
                path = self._write_registry(payload)
                with self.assertRaises(EVAL.SkillNotRegisteredError) as caught:
                    EVAL.load_registry(path)
                self.assertEqual(caught.exception.exit_code, 3)

    def test_run_check_rejects_escaping_cwd_without_running(self):
        runner = FakeRunner()
        with self.assertRaises(EVAL.SkillNotRegisteredError) as caught:
            EVAL.run_check(
                "demo",
                registry_with(base_entry(cwd="../outside")),
                runner=runner,
                git_sha=lambda: "abc1234",
            )
        self.assertEqual(caught.exception.exit_code, 3)
        self.assertEqual(runner.calls, [])


if __name__ == "__main__":
    unittest.main()
