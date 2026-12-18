#!/usr/bin/env python3
"""Mock-CLI contract tests for kem-observe's OpenCode integration."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "_tools"
sys.path.insert(0, str(TOOLS))

import opencode as oc  # noqa: E402


TEST_VALUE_A = "public-unit-test-value"
TEST_VALUE_B = "secret-unit-test-value"
CREDENTIALS = {"publicKey": TEST_VALUE_A, "secretKey": TEST_VALUE_B}


class FakeCLI:
    """Mimic only the official CLI surface; config edits happen in this fake."""

    def __init__(self, config_path: Path, *, jsonc: bool = False) -> None:
        self.config_path = config_path
        self.jsonc = jsonc
        self.calls: list[list[str]] = []
        self.call_cwds: list[Path | None] = []
        self.fail_add = False
        self.omit_plugin = False
        self.stale_plugin = False
        self.reload_failures_remaining = 0
        self.always_fail_reload = False

    def run(self, args: list[str], *, timeout: float = oc.CLI_TIMEOUT, cwd: Path | None = None):
        self.calls.append(args)
        self.call_cwds.append(cwd)
        if args == ["--version"]:
            return subprocess.CompletedProcess(args, 0, "opencode v2.4.1\n", "")
        if args[:2] == ["plugin", "add"]:
            if self.fail_add:
                return subprocess.CompletedProcess(
                    args,
                    1,
                    "",
                    f"failed with {TEST_VALUE_A} {TEST_VALUE_B}",
                )
            self._add()
            return subprocess.CompletedProcess(args, 0, "added\n", "")
        if args[:2] == ["plugin", "remove"]:
            self._remove()
            return subprocess.CompletedProcess(args, 0, "removed\n", "")
        if args == ["reload"]:
            if self.always_fail_reload or self.reload_failures_remaining:
                if self.reload_failures_remaining:
                    self.reload_failures_remaining -= 1
                return subprocess.CompletedProcess(args, 1, "", "configuration watcher reload in progress")
            return subprocess.CompletedProcess(args, 0, "Configuration reloaded\n", "")
        if args == ["plugin", "list"]:
            if self.stale_plugin:
                return subprocess.CompletedProcess(args, 0, f"langfuse  0.7.0  {oc.PLUGIN_SPEC}\n", "")
            if self.omit_plugin:
                return subprocess.CompletedProcess(args, 0, "No plugins found\n", "")
            config = self._read_json()
            rows = ["ID  VERSION  SOURCE"]
            for index, target in enumerate(config.get("plugins", [])):
                plugin_id = "langfuse.observability" if target == oc.PLUGIN_SPEC else f"plugin-{index}"
                rows.append(f"{plugin_id}  0.7.0  {target}")
            return subprocess.CompletedProcess(args, 0, "\n".join(rows) + "\n", "")
        raise AssertionError(f"unexpected official CLI call: {args}")

    def _read_json(self) -> dict:
        return json.loads(self.config_path.read_text(encoding="utf-8"))

    def _write_json(self, value: dict) -> None:
        self.config_path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")

    def _add(self) -> None:
        if self.jsonc:
            text = self.config_path.read_text(encoding="utf-8")
            if oc.PLUGIN_SPEC not in text:
                self.config_path.write_text(
                    text.replace('"plugins": [', f'"plugins": [\n    "{oc.PLUGIN_SPEC}",', 1),
                    encoding="utf-8",
                )
            return
        config = self._read_json()
        plugins = config.setdefault("plugins", [])
        if oc.PLUGIN_SPEC not in plugins:
            plugins.append(oc.PLUGIN_SPEC)
        self._write_json(config)

    def _remove(self) -> None:
        if self.jsonc:
            text = self.config_path.read_text(encoding="utf-8")
            self.config_path.write_text(text.replace(f'    "{oc.PLUGIN_SPEC}",\n', "", 1), encoding="utf-8")
            return
        config = self._read_json()
        config["plugins"] = [entry for entry in config.get("plugins", []) if entry != oc.PLUGIN_SPEC]
        self._write_json(config)


class OpenCodeIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="kem-observe-opencode-", dir="/tmp/opencode")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / "home"
        self.config_dir = self.home / ".config" / "opencode"
        self.state_dir = self.home / ".local" / "state" / "opencode"
        self.project = self.root / "project"
        self.config_dir.mkdir(parents=True)
        self.state_dir.mkdir(parents=True)
        self.project.mkdir()
        self.old_cwd = Path.cwd()
        os.chdir(self.project)
        self.addCleanup(os.chdir, self.old_cwd)

        environment = patch.dict(
            os.environ,
            {
                "HOME": str(self.home),
                "XDG_CONFIG_HOME": str(self.home / ".config"),
                "XDG_STATE_HOME": str(self.home / ".local" / "state"),
                "OPENCODE_CONFIG_DIR": str(self.config_dir),
            },
        )
        environment.start()
        self.addCleanup(environment.stop)
        for name in oc._ENV_KEY_NAMES:
            os.environ.pop(name, None)
        self.binary_patch = patch.object(oc, "OPENCODE_BIN", sys.executable)
        self.binary_patch.start()
        self.addCleanup(self.binary_patch.stop)

        self.config_path = self.config_dir / "opencode.json"
        self.cli = FakeCLI(self.config_path)
        self.runner_patch = patch.object(oc, "_run_cli", self.cli.run)
        self.runner_patch.start()
        self.addCleanup(self.runner_patch.stop)

    def write_config(self, value: dict, *, mode: int = 0o644) -> None:
        self.config_path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
        self.config_path.chmod(mode)

    def start_server(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        (self.state_dir / "service.json").write_text(
            json.dumps({"pid": os.getpid(), "url": "http://127.0.0.1:49374", "password": "never-print"}),
            encoding="utf-8",
        )

    def test_configure_uses_official_cli_and_writes_private_tagged_credentials(self) -> None:
        original = {
            "$schema": "https://opencode.ai/config.json",
            "theme": "dark",
            "plugins": ["unrelated-plugin@1.0.0"],
            "providers": {"local": {"options": {"keep": True}}},
        }
        self.write_config(original, mode=0o640)

        result = oc.configure(CREDENTIALS)

        self.assertIn(["plugin", "add", oc.PLUGIN_SPEC], self.cli.calls)
        self.assertFalse(any(call[:2] == ["plugin", "remove"] for call in self.cli.calls))
        after = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(after["theme"], original["theme"])
        self.assertEqual(after["providers"], original["providers"])
        self.assertEqual(after["plugins"], ["unrelated-plugin@1.0.0", oc.PLUGIN_SPEC])

        credentials = json.loads(oc.credentials_path().read_text(encoding="utf-8"))
        self.assertEqual(
            credentials,
            {
                "publicKey": TEST_VALUE_A,
                "secretKey": TEST_VALUE_B,
                "baseUrl": oc.BASE_URL,
                "environment": oc.ENVIRONMENT,
                "userId": oc.USER_ID,
                "tags": ["app:opencode", "harness:opencode"],
            },
        )
        self.assertEqual(stat.S_IMODE(oc.credentials_path().stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(oc.sidecar_path().stat().st_mode), 0o600)
        self.assertEqual(
            oc.sidecar_path().read_text(encoding="ascii").strip(),
            hashlib.sha256(oc.credentials_path().read_bytes()).hexdigest(),
        )

        backup = Path(result["config_backup"])
        self.assertEqual(json.loads(backup.read_text(encoding="utf-8")), original)
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        metadata = json.loads(Path(str(backup) + ".meta.json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["mode"], "0640")
        self.assertEqual(result["tags_mechanism"], "credentials-file")
        rendered = json.dumps(result)
        self.assertNotIn(TEST_VALUE_A, rendered)
        self.assertNotIn(TEST_VALUE_B, rendered)

    def test_jsonc_bytes_are_left_to_the_official_cli(self) -> None:
        self.config_path = self.config_dir / "opencode.jsonc"
        self.cli.config_path = self.config_path
        self.cli.jsonc = True
        original = (
            "{\n"
            "  // preserve this comment\n"
            '  "theme": "dark",\n'
            '  "plugins": [\n'
            '    "unrelated-plugin@1.0.0", // preserve this too\n'
            "  ],\n"
            '  "providers": {"local": {"keep": true}},\n'
            "}\n"
        )
        self.config_path.write_text(original, encoding="utf-8")
        self.config_path.chmod(0o644)

        oc.configure(CREDENTIALS)

        after = self.config_path.read_text(encoding="utf-8")
        self.assertIn("// preserve this comment", after)
        self.assertIn("// preserve this too", after)
        self.assertIn('"theme": "dark"', after)
        self.assertIn('"providers": {"local": {"keep": true}}', after)
        self.assertEqual(after.count(oc.PLUGIN_SPEC), 1)

    def test_add_is_idempotent_and_keeps_exactly_one_pinned_entry(self) -> None:
        self.write_config({"plugins": ["other@1"], "model": "local/model"})

        first = oc.configure(CREDENTIALS)
        second = oc.configure(CREDENTIALS)

        plugins = json.loads(self.config_path.read_text(encoding="utf-8"))["plugins"]
        self.assertEqual(plugins.count(oc.PLUGIN_SPEC), 1)
        self.assertTrue(first["plugin_changed"])
        self.assertFalse(second["plugin_changed"])
        self.assertEqual(self.cli.calls.count(["plugin", "add", oc.PLUGIN_SPEC]), 2)

    def test_disable_is_idempotent_and_preserves_unrelated_config(self) -> None:
        self.write_config(
            {
                "theme": "dark",
                "plugins": ["other@1"],
                "providers": {"local": {"keep": True}},
            }
        )
        oc.configure(CREDENTIALS)

        first = oc.disable()
        second = oc.disable()

        config = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(config["plugins"], ["other@1"])
        self.assertEqual(config["theme"], "dark")
        self.assertEqual(config["providers"], {"local": {"keep": True}})
        self.assertTrue(first["credentials_removed"])
        self.assertFalse(second["credentials_removed"])
        self.assertFalse(oc.credentials_path().exists())
        self.assertFalse(oc.sidecar_path().exists())
        self.assertEqual(self.cli.calls.count(["plugin", "remove", oc.PLUGIN_SPEC]), 2)

    def test_unowned_credentials_are_refused_then_force_backs_up(self) -> None:
        self.write_config({"plugins": ["other@1"]})
        oc.credentials_path().parent.mkdir(parents=True, exist_ok=True)
        old = json.dumps({"publicKey": "old-public", "secretKey": "old-secret"}) + "\n"
        oc.credentials_path().write_text(old, encoding="utf-8")
        oc.credentials_path().chmod(0o600)

        with self.assertRaises(oc.OpenCodeError) as caught:
            oc.configure(CREDENTIALS)
        self.assertEqual(caught.exception.code, "credentials_unowned")
        self.assertEqual(self.cli.calls, [])
        self.assertEqual(oc.credentials_path().read_text(encoding="utf-8"), old)

        result = oc.configure(CREDENTIALS, force=True)

        backup = Path(result["credentials_backup"])
        self.assertEqual(backup.read_text(encoding="utf-8"), old)
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        self.assertTrue(oc._credentials_owned())

    def test_disable_leaves_credentials_when_ownership_hash_mismatches(self) -> None:
        self.write_config({"plugins": []})
        oc.configure(CREDENTIALS)
        tampered = oc.credentials_path().read_bytes() + b" "
        oc.credentials_path().write_bytes(tampered)

        result = oc.disable()

        self.assertEqual(oc.credentials_path().read_bytes(), tampered)
        self.assertTrue(oc.sidecar_path().exists())
        self.assertFalse(oc._credentials_owned())
        self.assertFalse(result["credentials_removed"])
        self.assertIn("credentials_ownership_mismatch", {warning["code"] for warning in result["warnings"]})
        self.assertNotIn(oc.PLUGIN_SPEC, self.config_path.read_text(encoding="utf-8"))

    def test_env_conflict_refuses_unless_allowed_and_status_warns(self) -> None:
        self.write_config({"plugins": []})
        os.environ["LANGFUSE_PUBLIC_KEY"] = "env-public-value"
        os.environ["LANGFUSE_SECRET_KEY"] = "env-secret-value"

        with self.assertRaises(oc.OpenCodeError) as caught:
            oc.configure(CREDENTIALS)
        self.assertEqual(caught.exception.code, "env_conflict")
        self.assertEqual(self.cli.calls, [])
        self.assertFalse(oc.credentials_path().exists())

        result = oc.configure(CREDENTIALS, allow_env_override=True)
        codes = {warning["code"] for warning in result["warnings"]}
        self.assertIn("env_override_active", codes)
        self.assertIn("tags_ignored_with_env_credentials", codes)

        status = oc.status()
        self.assertEqual(status["env_conflicts"], ["LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"])
        self.assertIn("env_conflict", {warning["code"] for warning in status["warnings"]})
        self.assertIn("tags_ignored_with_env_credentials", {warning["code"] for warning in status["warnings"]})
        rendered = json.dumps(status)
        self.assertNotIn("env-public-value", rendered)
        self.assertNotIn("env-secret-value", rendered)
        self.assertNotIn(TEST_VALUE_A, rendered)
        self.assertNotIn(TEST_VALUE_B, rendered)

    def test_no_server_applies_on_next_start_without_reload_or_list(self) -> None:
        self.write_config({"plugins": []})

        result = oc.configure(CREDENTIALS)

        self.assertEqual(result["reload"]["status"], "next_start")
        self.assertTrue(result["reload"]["applies_on_next_start"])
        self.assertNotIn(["reload"], self.cli.calls)
        self.assertNotIn(["plugin", "list"], self.cli.calls)

    def test_running_server_reloads_and_waits_for_readiness(self) -> None:
        self.write_config({"plugins": []})
        self.start_server()

        result = oc.configure(CREDENTIALS)

        self.assertEqual(result["reload"]["status"], "reloaded")
        add_index = self.cli.calls.index(["plugin", "add", oc.PLUGIN_SPEC])
        reload_index = self.cli.calls.index(["reload"])
        list_index = self.cli.calls.index(["plugin", "list"])
        self.assertLess(add_index, reload_index)
        self.assertLess(reload_index, list_index)

    def test_readiness_lists_from_home_and_accepts_real_plugin_row(self) -> None:
        self.write_config({"plugins": []})
        self.start_server()
        real_row = f"langfuse.observability  0.7.0  {oc.PLUGIN_SPEC}"
        self.assertEqual(oc._list_targets(real_row), [oc.PLUGIN_SPEC])
        self.assertTrue(oc._expected_plugin_state(oc._list_targets(real_row), True))

        result = oc.configure(CREDENTIALS)

        self.assertEqual(result["reload"]["status"], "reloaded")
        list_index = self.cli.calls.index(["plugin", "list"])
        self.assertEqual(self.cli.call_cwds[list_index], self.home)

    def test_reload_retries_after_transient_failure(self) -> None:
        self.write_config({"plugins": []})
        self.start_server()
        self.cli.reload_failures_remaining = 1

        with patch.object(oc, "RELOAD_INTERVAL", 0):
            result = oc.configure(CREDENTIALS)

        self.assertEqual(result["reload"]["status"], "reloaded")
        self.assertEqual(result["reload"]["reload_attempts"], 2)
        self.assertEqual(self.cli.calls.count(["reload"]), 2)
        self.assertEqual(self.cli.calls.count(["plugin", "list"]), 1)

    def test_failed_reloads_are_accepted_when_plugin_is_already_active(self) -> None:
        self.write_config({"plugins": []})
        self.start_server()
        self.cli.always_fail_reload = True

        with patch.object(oc, "RELOAD_INTERVAL", 0):
            result = oc.configure(CREDENTIALS)

        self.assertEqual(result["reload"]["status"], "already_active")
        self.assertEqual(result["reload"]["reload_attempts"], 3)
        self.assertEqual(self.cli.calls.count(["reload"]), 3)
        self.assertEqual(self.cli.calls.count(["plugin", "list"]), 1)

    def test_failed_reloads_still_fail_when_plugin_is_not_active(self) -> None:
        self.write_config({"plugins": []})
        self.start_server()
        self.cli.always_fail_reload = True
        self.cli.omit_plugin = True

        with patch.object(oc, "RELOAD_INTERVAL", 0), patch.object(oc, "READINESS_ATTEMPTS", 2), patch.object(
            oc, "READINESS_TIMEOUT", 0.1
        ), patch.object(oc, "READINESS_INTERVAL", 0):
            with self.assertRaises(oc.OpenCodeError) as caught:
                oc.configure(CREDENTIALS)

        self.assertEqual(caught.exception.code, "plugin_readiness_timeout")
        self.assertEqual(self.cli.calls.count(["reload"]), 3)
        self.assertEqual(self.cli.calls.count(["plugin", "list"]), 2)
        rendered = json.dumps(caught.exception.to_dict())
        self.assertNotIn(TEST_VALUE_A, rendered)
        self.assertNotIn(TEST_VALUE_B, rendered)

    def test_readiness_timeout_is_a_failure(self) -> None:
        self.write_config({"plugins": []})
        self.start_server()
        self.cli.omit_plugin = True

        with patch.object(oc, "READINESS_ATTEMPTS", 2), patch.object(oc, "READINESS_TIMEOUT", 0.1), patch.object(
            oc, "READINESS_INTERVAL", 0
        ):
            with self.assertRaises(oc.OpenCodeError) as caught:
                oc.configure(CREDENTIALS)

        self.assertEqual(caught.exception.code, "plugin_readiness_timeout")
        self.assertIn(["reload"], self.cli.calls)
        self.assertEqual(self.cli.calls.count(["plugin", "list"]), 2)

    def test_disable_timeout_keeps_credentials_for_retry(self) -> None:
        self.write_config({"plugins": []})
        oc.configure(CREDENTIALS)
        self.start_server()
        self.cli.stale_plugin = True

        with patch.object(oc, "READINESS_ATTEMPTS", 2), patch.object(oc, "READINESS_TIMEOUT", 0.1), patch.object(
            oc, "READINESS_INTERVAL", 0
        ):
            with self.assertRaises(oc.OpenCodeError) as caught:
                oc.disable()

        self.assertEqual(caught.exception.code, "plugin_readiness_timeout")
        self.assertTrue(oc.credentials_path().exists())
        self.assertTrue(oc.sidecar_path().exists())

    def test_status_parses_real_prefixed_version_output(self) -> None:
        self.write_config({"plugins": []})

        result = oc.status()

        self.assertTrue(result["ok"])
        self.assertEqual(result["opencode"]["version"], "2.4.1")

    def test_status_warns_about_project_level_plugin_entries_without_mutating(self) -> None:
        self.write_config({"plugins": []})
        project_config = self.project / "opencode.jsonc"
        project_config.write_text('{"plugins": ["@langfuse/opencode-observability-plugin@latest"]}\n', encoding="utf-8")

        result = oc.status()

        warning = next(item for item in result["warnings"] if item["code"] == "project_plugin_entry")
        self.assertEqual(warning["path"], str(project_config))
        self.assertEqual(self.cli.calls, [["--version"]])

    def test_cli_failure_output_is_redacted(self) -> None:
        self.write_config({"plugins": []})
        self.cli.fail_add = True

        with self.assertRaises(oc.OpenCodeError) as caught:
            oc.configure(CREDENTIALS)

        rendered = json.dumps(caught.exception.to_dict()) + str(caught.exception)
        self.assertNotIn(TEST_VALUE_A, rendered)
        self.assertNotIn(TEST_VALUE_B, rendered)
        self.assertIn("[REDACTED]", rendered)

    def test_different_configured_plugin_version_is_refused_without_mutation(self) -> None:
        self.write_config({"plugins": [oc.PLUGIN_PACKAGE + "@latest"]})
        original = self.config_path.read_bytes()

        with self.assertRaises(oc.OpenCodeError) as caught:
            oc.configure(CREDENTIALS)

        self.assertEqual(caught.exception.code, "plugin_conflict")
        self.assertEqual(self.cli.calls, [])
        self.assertEqual(self.config_path.read_bytes(), original)
        self.assertFalse(oc.credentials_path().exists())

    def test_enable_reuses_owned_credentials(self) -> None:
        self.write_config({"plugins": []})
        oc.configure(CREDENTIALS)
        self.cli.run(["plugin", "remove", oc.PLUGIN_SPEC])
        self.cli.calls.clear()

        result = oc.enable()

        self.assertTrue(result["ok"])
        self.assertEqual(self.cli.calls[0], ["plugin", "add", oc.PLUGIN_SPEC])
        self.assertEqual(json.loads(self.config_path.read_text(encoding="utf-8"))["plugins"], [oc.PLUGIN_SPEC])

    def test_status_warns_when_credentials_mode_is_not_private(self) -> None:
        self.write_config({"plugins": []})
        oc.configure(CREDENTIALS)
        oc.credentials_path().chmod(0o644)

        result = oc.status()

        self.assertTrue(result["enabled"])
        self.assertIn("credentials_mode", {warning["code"] for warning in result["warnings"]})

    def test_missing_dependency_uses_exit_code_three_before_writes(self) -> None:
        self.write_config({"plugins": []})
        with patch.object(oc, "OPENCODE_BIN", str(self.root / "missing-opencode")):
            with self.assertRaises(oc.OpenCodeError) as caught:
                oc.configure(CREDENTIALS)

        self.assertEqual(caught.exception.exit_code, 3)
        self.assertEqual(caught.exception.code, "dependency_missing")
        self.assertFalse(oc.credentials_path().exists())
        self.assertEqual(self.cli.calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
