from __future__ import annotations

import base64
import datetime as dt
import errno
import importlib.util
import io
import json
import os
import re
import stat
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlsplit

REPO = Path(__file__).resolve().parents[3]
DEPLOY_PATH = REPO / "glitch-cat" / "kem-observe" / "_tools" / "deploy.py"
TEMPLATE_PATH = REPO / "glitch-cat" / "kem-observe" / "templates" / "langfuse-compose.yml"
SPEC = importlib.util.spec_from_file_location("kem_observe_deploy", DEPLOY_PATH)
assert SPEC and SPEC.loader
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)


class IsolatedHomeTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="kem-observe-deploy-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.root = self.home / ".local" / "share" / "kem-observe" / "langfuse"
        self.env_path = self.root / ".env"
        self.compose_path = self.root / "docker-compose.yml"
        environment = patch.dict(os.environ, {"HOME": str(self.home)}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def initialize(self) -> dict[str, str]:
        with patch.object(deploy, "_existing_volumes", return_value=[]):
            result = deploy.ensure_deployment()
        self.assertTrue(result["initialized"])
        return deploy._parse_environment(self.env_path.read_text(encoding="utf-8"))

    def healthy_rows(self) -> list[dict]:
        return [
            {"service": name, "state": "running", "health": "healthy"}
            for name in sorted(deploy.EXPECTED_SERVICES)
        ]


class ComposeContractTest(unittest.TestCase):
    def test_template_matches_deployment_contract(self) -> None:
        self.assertEqual(deploy._compose_contract_errors(), [])

    def test_langfuse_healthchecks_use_compose_service_dns(self) -> None:
        text = TEMPLATE_PATH.read_text(encoding="utf-8")
        self.assertIn("http://langfuse-web:3000/api/public/health?failIfDatabaseUnavailable=true", text)
        self.assertIn("http://langfuse-worker:3030/api/health", text)
        self.assertNotIn("http://127.0.0.1:3000/api/public/health", text)
        self.assertNotIn("http://127.0.0.1:3030/api/health", text)

    def test_only_web_and_minio_are_published(self) -> None:
        text = TEMPLATE_PATH.read_text(encoding="utf-8")
        published = re.findall(r'^\s*-\s*"((?:\d+\.\d+\.\d+\.\d+):\d+:\d+)"\s*$', text, re.M)
        self.assertEqual(set(published), {"127.0.0.1:3000:3000", "127.0.0.1:9090:9000"})
        self.assertEqual(len(re.findall(r"^    ports:$", text, re.M)), 2)
        for internal_port in (3030, 5432, 6379, 8123, 9000, 9091):
            self.assertNotIn(f":{internal_port}:{internal_port}", text)

    def test_no_gateway_defaults_or_user_password(self) -> None:
        text = TEMPLATE_PATH.read_text(encoding="utf-8")
        self.assertNotIn("ai-gateway", text)
        self.assertNotIn("CHANGEME", text.upper())
        self.assertNotIn("LANGFUSE_INIT_USER_", text)
        for default in ("miniosecret", "myredissecret", "mysecret", "mysalt"):
            self.assertNotIn(default, text)

    def test_init_interpolation_is_unquoted(self) -> None:
        text = TEMPLATE_PATH.read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.strip().startswith("LANGFUSE_INIT_"):
                self.assertNotIn("'", line)
                self.assertNotIn('"', line)


class PortManifestTest(unittest.TestCase):
    def test_langfuse_ports_are_owned_loopback_infra(self) -> None:
        manifest = json.loads((REPO / "ports.json").read_text(encoding="utf-8"))
        infra = {entry["port"]: entry for entry in manifest["infra"]}
        for port, slot_id in ((3000, "langfuse-web"), (9090, "langfuse-minio")):
            entry = infra[port]
            self.assertEqual(entry["id"], slot_id)
            self.assertEqual(entry["owning_skill"], "kem-observe")
            self.assertEqual(entry["expose"], "loopback")
        self.assertNotIn(3000, {entry["port"] for entry in manifest["external"]})


class DeploymentSafetyTest(IsolatedHomeTest):
    def test_generates_private_idempotent_deployment(self) -> None:
        values = self.initialize()
        original = self.env_path.read_bytes()
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)
        for path in (self.env_path, self.compose_path, self.root / ".kem-observe.lock"):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(deploy._environment_errors(values), [])
        self.assertEqual(values["LANGFUSE_INIT_ORG_ID"], "kem-observe")
        self.assertEqual(values["LANGFUSE_INIT_PROJECT_ID"], "local")
        self.assertEqual(values["LANGFUSE_DEFAULT_ORG_ROLE"], "VIEWER")
        self.assertEqual(values["LANGFUSE_DEFAULT_PROJECT_ROLE"], "VIEWER")
        self.assertFalse(any(key.startswith("LANGFUSE_INIT_USER_") for key in values))
        self.assertRegex(values["ENCRYPTION_KEY"], r"^[0-9a-f]{64}$")
        self.assertRegex(values["LANGFUSE_INIT_PROJECT_PUBLIC_KEY"], r"^pk-lf-[A-Za-z0-9_-]+$")
        self.assertRegex(values["LANGFUSE_INIT_PROJECT_SECRET_KEY"], r"^sk-lf-[A-Za-z0-9_-]+$")
        generated = [values[key] for key in deploy.SECRET_ENV_KEYS]
        self.assertEqual(len(generated), len(set(generated)))
        for value in generated:
            self.assertGreaterEqual(len(value), 32)
            self.assertRegex(value, r"^[A-Za-z0-9_-]+$")
            self.assertNotIn(value.lower(), deploy.FORBIDDEN_DEFAULT_VALUES)
        self.assertNotIn(b"CHANGEME", original.upper())
        with patch.object(deploy, "_existing_volumes") as inventory:
            second = deploy.ensure_deployment()
        inventory.assert_not_called()
        self.assertFalse(second["initialized"])
        self.assertEqual(self.env_path.read_bytes(), original)

    def test_database_url_percent_encodes_credentials(self) -> None:
        url = deploy._postgres_url("user name", "p@ss:/?#%")
        parsed = urlsplit(url)
        self.assertIn("%40", url)
        self.assertIn("%3A", url)
        self.assertEqual(unquote(parsed.username or ""), "user name")
        self.assertEqual(unquote(parsed.password or ""), "p@ss:/?#%")

    def test_lost_env_with_surviving_volume_refuses_before_secret_generation(self) -> None:
        self.root.mkdir(parents=True)
        with (
            patch.object(deploy, "_existing_volumes", return_value=["kem-observe-langfuse_langfuse_postgres_data"]),
            patch.object(deploy.secrets, "token_urlsafe", side_effect=AssertionError("secret generation attempted")),
        ):
            with self.assertRaisesRegex(deploy.DeploymentError, "restore the env"):
                deploy.ensure_deployment()
        self.assertFalse(self.env_path.exists())
        self.assertFalse(self.compose_path.exists())

    def test_volume_inventory_failure_refuses_secret_generation(self) -> None:
        failed = subprocess.CompletedProcess(["podman", "volume"], 1, "", "inventory failed")
        with (
            patch.object(deploy, "_podman", return_value=failed),
            patch.object(deploy.secrets, "token_urlsafe", side_effect=AssertionError("secret generation attempted")),
        ):
            with self.assertRaisesRegex(deploy.DeploymentError, "cannot inspect"):
                deploy.ensure_deployment()
        self.assertFalse(self.env_path.exists())

    def test_malformed_volume_inventory_refuses_secret_generation(self) -> None:
        for raw in ("{}", "not-json"):
            with self.subTest(raw=raw):
                inventory = subprocess.CompletedProcess(["podman", "volume"], 0, raw, "")
                with (
                    patch.object(deploy, "_podman", return_value=inventory),
                    patch.object(deploy.secrets, "token_urlsafe", side_effect=AssertionError("secret generation attempted")),
                ):
                    with self.assertRaisesRegex(deploy.DeploymentError, "cannot parse"):
                        deploy.ensure_deployment()
                self.assertFalse(self.env_path.exists())

    def test_existing_invalid_env_is_not_rewritten_or_rotated(self) -> None:
        self.initialize()
        original = self.env_path.read_bytes()
        self.env_path.write_text(original.decode("utf-8").replace("TELEMETRY_ENABLED=false", "TELEMETRY_ENABLED=true"), encoding="utf-8")
        invalid = self.env_path.read_bytes()
        with patch.object(deploy.secrets, "token_urlsafe", side_effect=AssertionError("secret rotation attempted")):
            with self.assertRaises(deploy.DeploymentError):
                deploy.ensure_deployment()
        self.assertEqual(self.env_path.read_bytes(), invalid)
        self.assertNotEqual(invalid, original)

    def test_existing_env_permissions_are_repaired(self) -> None:
        self.initialize()
        self.env_path.chmod(0o644)
        with patch.object(deploy, "_existing_volumes") as inventory:
            deploy.ensure_deployment()
        inventory.assert_not_called()
        self.assertEqual(stat.S_IMODE(self.env_path.stat().st_mode), 0o600)

    def test_credentials_return_keys_without_printing(self) -> None:
        values = self.initialize()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            credentials = deploy.credentials()
        self.assertEqual(credentials["publicKey"], values["LANGFUSE_INIT_PROJECT_PUBLIC_KEY"])
        self.assertEqual(credentials["secretKey"], values["LANGFUSE_INIT_PROJECT_SECRET_KEY"])
        self.assertEqual(credentials["baseUrl"], deploy.BASE_URL)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")
        self.assertNotIn(credentials["secretKey"], stdout.getvalue() + stderr.getvalue())

    def test_symlink_deployment_root_is_refused(self) -> None:
        target = self.home / "elsewhere"
        target.mkdir()
        self.root.parent.mkdir(parents=True)
        self.root.symlink_to(target, target_is_directory=True)
        with self.assertRaisesRegex(deploy.DeploymentError, "symlink"):
            deploy.ensure_deployment()


class LifecycleTest(IsolatedHomeTest):
    def test_port_probe_sets_reuseaddr_before_bind_for_time_wait(self) -> None:
        class TimeWaitSocket:
            def __init__(self) -> None:
                self.reuse = False
                self.calls: list[tuple] = []

            def __enter__(self):
                return self

            def __exit__(self, *_args) -> bool:
                return False

            def setsockopt(self, level: int, option: int, value: int) -> None:
                self.calls.append(("setsockopt", level, option, value))
                if (level, option) == (deploy.socket.SOL_SOCKET, deploy.socket.SO_REUSEADDR):
                    self.reuse = value == 1

            def bind(self, address: tuple[str, int]) -> None:
                self.calls.append(("bind", address))
                if not self.reuse:
                    raise OSError(errno.EADDRINUSE, "Address already in use")

        probe = TimeWaitSocket()
        with patch.object(deploy.socket, "socket", return_value=probe):
            self.assertTrue(deploy._port_available(3000))
        self.assertEqual(
            probe.calls,
            [
                ("setsockopt", deploy.socket.SOL_SOCKET, deploy.socket.SO_REUSEADDR, 1),
                ("bind", ("127.0.0.1", 3000)),
            ],
        )

    def test_preflight_reports_dependency_and_port_failures(self) -> None:
        dependencies = {name: {"ok": False, "version": ""} for name in ("python", "podman", "node", "opencode")}
        with (
            patch.object(deploy, "_dependency_checks", return_value=dependencies),
            patch.object(deploy, "_port_available", return_value=False),
            patch.object(deploy, "_env_conflicts", return_value=[]),
        ):
            result = deploy.preflight()
        self.assertFalse(result["ok"])
        self.assertTrue(any("port 3000" in error for error in result["errors"]))
        self.assertTrue(any("port 9090" in error for error in result["errors"]))

    def test_preflight_rejects_conflicting_environment_credentials(self) -> None:
        dependencies = {name: {"ok": True, "version": "ok"} for name in ("python", "podman", "node", "opencode")}
        with (
            patch.dict(os.environ, {"LANGFUSE_PUBLIC_KEY": "pk-env", "LANGFUSE_SECRET_KEY": "sk-env"}),
            patch.object(deploy, "_dependency_checks", return_value=dependencies),
            patch.object(deploy, "_port_available", return_value=True),
        ):
            result = deploy.preflight()
        self.assertFalse(result["ok"])
        self.assertTrue(any("override managed" in error for error in result["errors"]))

    def test_up_requires_an_initialized_deployment(self) -> None:
        with patch.object(deploy, "_podman") as podman:
            with self.assertRaisesRegex(deploy.DeploymentError, "run setup first"):
                deploy.up()
        podman.assert_not_called()
        self.assertFalse(self.env_path.exists())
        self.assertFalse(self.compose_path.exists())

    def test_up_and_down_never_remove_volumes(self) -> None:
        self.initialize()
        commands: list[list[str]] = []

        def fake_podman(args: list[str], **_kwargs) -> subprocess.CompletedProcess:
            commands.append(args)
            return subprocess.CompletedProcess(["podman", *args], 0, "", "")

        with (
            patch.object(deploy, "_podman", side_effect=fake_podman),
            patch.object(deploy, "_wait_for_ready", return_value={"healthy": True, "ok": True}),
        ):
            self.assertTrue(deploy.up()["ok"])
            self.assertTrue(deploy.down()["stopped"])
        self.assertIn("up", commands[0])
        self.assertIn("down", commands[1])
        for command in commands:
            self.assertIn("--project-name", command)
            self.assertIn(deploy.PROJECT_NAME, command)
            self.assertNotIn("-v", command)
            self.assertNotIn("--volumes", command)

    def test_up_recreates_a_container_whose_process_is_gone(self) -> None:
        self.initialize()
        commands: list[list[str]] = []

        def fake_podman(args: list[str], **_kwargs) -> subprocess.CompletedProcess:
            commands.append(args)
            if args[:2] == ["ps", "-a"]:
                return subprocess.CompletedProcess(["podman", *args], 0, "deadbeef\n", "")
            return subprocess.CompletedProcess(["podman", *args], 0, "", "")

        ready = {"healthy": True, "ok": True, "stale": []}
        with (
            patch.object(deploy, "_podman", side_effect=fake_podman),
            patch.object(
                deploy,
                "_wait_for_ready",
                side_effect=[deploy.StaleDeploymentError(["langfuse-web"]), ready],
            ),
        ):
            result = deploy.up()
        self.assertTrue(result["ok"])
        self.assertEqual(result["recovered"], ["langfuse-web"])
        self.assertIn(["rm", "-f", "deadbeef"], commands)
        self.assertTrue(
            any("--no-deps" in command and "langfuse-web" in command for command in commands)
        )
        for command in commands:
            self.assertNotIn("-v", command)
            self.assertNotIn("--volumes", command)

    def test_up_escalates_when_recovery_leaves_the_service_stale(self) -> None:
        self.initialize()
        commands: list[list[str]] = []

        def fake_podman(args: list[str], **_kwargs) -> subprocess.CompletedProcess:
            commands.append(args)
            if args[:2] == ["ps", "-a"]:
                return subprocess.CompletedProcess(["podman", *args], 0, "deadbeef\n", "")
            return subprocess.CompletedProcess(["podman", *args], 0, "", "")

        with (
            patch.object(deploy, "_podman", side_effect=fake_podman),
            patch.object(
                deploy,
                "_wait_for_ready",
                side_effect=deploy.StaleDeploymentError(["langfuse-web"]),
            ),
            self.assertRaisesRegex(deploy.StaleDeploymentError, "langfuse-web"),
        ):
            deploy.up()
        self.assertEqual(sum(1 for command in commands if command[:2] == ["ps", "-a"]), 1)

    def test_wait_for_ready_fails_fast_on_a_stale_container(self) -> None:
        stale = {
            "healthy": False,
            "stale": ["langfuse-web"],
            "services": [],
            "web": {"health": False, "ready": False},
        }
        with (
            patch.object(deploy, "status", return_value=stale) as status,
            self.assertRaises(deploy.StaleDeploymentError),
        ):
            deploy._wait_for_ready(timeout=30, interval=0.01)
        self.assertEqual(status.call_count, 1)

    def test_status_treats_a_running_row_with_pid_zero_as_stale(self) -> None:
        self.initialize()
        rows = self.healthy_rows()
        rows[0] = {**rows[0], "pid": 0}
        stale_service = rows[0]["service"]
        with (
            patch.object(deploy, "_status_rows", return_value=rows),
            patch.object(deploy, "_http_ok", return_value=True),
        ):
            result = deploy.status()
        self.assertFalse(result["healthy"])
        self.assertEqual(result["stale"], [stale_service])

    def test_status_treats_a_running_row_with_a_dead_pid_as_stale(self) -> None:
        self.initialize()
        rows = self.healthy_rows()
        rows[0] = {**rows[0], "pid": 424242}
        stale_service = rows[0]["service"]
        with (
            patch.object(deploy, "_status_rows", return_value=rows),
            patch.object(deploy, "_pid_alive", return_value=False),
            patch.object(deploy, "_http_ok", return_value=True),
        ):
            result = deploy.status()
        self.assertFalse(result["healthy"])
        self.assertEqual(result["stale"], [stale_service])

    def test_status_treats_a_running_row_with_a_live_pid_as_healthy(self) -> None:
        self.initialize()
        rows = self.healthy_rows()
        rows[0] = {**rows[0], "pid": 424242}
        with (
            patch.object(deploy, "_status_rows", return_value=rows),
            patch.object(deploy, "_pid_alive", return_value=True),
            patch.object(deploy, "_http_ok", return_value=True),
        ):
            result = deploy.status()
        self.assertTrue(result["healthy"])
        self.assertEqual(result["stale"], [])

    def test_pid_alive_probes_the_real_process_table(self) -> None:
        self.assertTrue(deploy._pid_alive(os.getpid()))
        child = subprocess.Popen(["true"])
        child.wait()
        self.assertFalse(deploy._pid_alive(child.pid))

    def test_doctor_names_the_stale_container(self) -> None:
        self.initialize()
        dependencies = {name: {"ok": True, "version": "test"} for name in ("python", "podman", "node", "opencode")}
        rows = self.healthy_rows()
        rows[0] = {**rows[0], "pid": 0}
        with (
            patch.object(deploy, "_status_rows", return_value=rows),
            patch.object(deploy, "_http_ok", return_value=True),
            patch.object(deploy, "_dependency_checks", return_value=dependencies),
            patch.object(deploy, "_port_available", return_value=False),
        ):
            result = deploy.doctor()
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("without a live process" in error and rows[0]["service"] in error for error in result["errors"])
        )

    def test_down_without_env_does_not_initialize_or_rotate(self) -> None:
        self.root.mkdir(parents=True)
        self.compose_path.write_text("name: kem-observe-langfuse\n", encoding="utf-8")
        commands: list[list[str]] = []

        def fake_podman(args: list[str], **_kwargs) -> subprocess.CompletedProcess:
            commands.append(args)
            return subprocess.CompletedProcess(["podman", *args], 0, "", "")

        with patch.object(deploy, "_podman", side_effect=fake_podman):
            deploy.down()
        self.assertFalse(self.env_path.exists())
        self.assertNotIn("--env-file", commands[0])
        self.assertNotIn("-v", commands[0])

    def test_status_parses_real_podman_compose_json_shape(self) -> None:
        values = self.initialize()
        payload = [
            {
                "Id": f"container-{service}",
                "Names": [f"{deploy.PROJECT_NAME}-{service}-1"],
                "State": "running",
                "Status": "Up 3 minutes (healthy)",
                "Labels": {
                    "com.docker.compose.project": deploy.PROJECT_NAME,
                    "com.docker.compose.service": service,
                    "private-sentinel": "must-not-appear-in-status",
                },
            }
            for service in sorted(deploy.EXPECTED_SERVICES)
        ]
        completed = subprocess.CompletedProcess(["podman", "compose", "ps"], 0, json.dumps(payload), "")
        with (
            patch.object(deploy, "_podman", return_value=completed),
            patch.object(deploy, "_http_ok", return_value=True),
        ):
            result = deploy.status()
        self.assertTrue(result["healthy"])
        self.assertEqual({row["service"] for row in result["services"]}, deploy.EXPECTED_SERVICES)
        self.assertTrue(all(row["health"] == "healthy" for row in result["services"]))
        rendered = json.dumps(result)
        self.assertNotIn("unknown", rendered)
        self.assertNotIn("must-not-appear-in-status", rendered)
        self.assertNotIn(values["LANGFUSE_INIT_PROJECT_SECRET_KEY"], rendered)

    def test_status_and_doctor_are_read_only_and_redacted(self) -> None:
        values = self.initialize()
        dependencies = {name: {"ok": True, "version": "test"} for name in ("python", "podman", "node", "opencode")}
        with (
            patch.object(deploy, "_status_rows", return_value=self.healthy_rows()),
            patch.object(deploy, "_http_ok", return_value=True),
            patch.object(deploy, "_dependency_checks", return_value=dependencies),
            patch.object(deploy, "_port_available", return_value=False),
        ):
            status_result = deploy.status()
            doctor_result = deploy.doctor()
        self.assertTrue(status_result["healthy"])
        self.assertTrue(doctor_result["ok"])
        self.assertEqual(doctor_result["checks"]["permissions"]["modes"]["root"], 0o700)
        self.assertEqual(doctor_result["checks"]["permissions"]["modes"]["env"], 0o600)
        rendered = json.dumps(status_result) + json.dumps(doctor_result)
        for key in deploy.SECRET_ENV_KEYS:
            self.assertNotIn(values[key], rendered)
        self.assertNotIn(values["LANGFUSE_INIT_PROJECT_SECRET_KEY"], rendered)

    def test_doctor_detects_compose_drift(self) -> None:
        self.initialize()
        self.compose_path.write_text(self.compose_path.read_text(encoding="utf-8") + "\n# drift\n", encoding="utf-8")
        dependencies = {name: {"ok": True, "version": "test"} for name in ("python", "podman", "node", "opencode")}
        with (
            patch.object(deploy, "_status_rows", return_value=self.healthy_rows()),
            patch.object(deploy, "_http_ok", return_value=True),
            patch.object(deploy, "_dependency_checks", return_value=dependencies),
            patch.object(deploy, "_port_available", return_value=False),
        ):
            result = deploy.doctor()
        self.assertFalse(result["ok"])
        self.assertTrue(any("differs from the managed template" in error for error in result["errors"]))

    def test_doctor_detects_permissive_env_and_warns_on_env_override(self) -> None:
        self.initialize()
        self.env_path.chmod(0o644)
        dependencies = {name: {"ok": True, "version": "test"} for name in ("python", "podman", "node", "opencode")}
        with (
            patch.dict(os.environ, {"LANGFUSE_PUBLIC_KEY": "pk-env", "LANGFUSE_SECRET_KEY": "sk-env"}),
            patch.object(deploy, "_status_rows", return_value=self.healthy_rows()),
            patch.object(deploy, "_http_ok", return_value=True),
            patch.object(deploy, "_dependency_checks", return_value=dependencies),
            patch.object(deploy, "_port_available", return_value=False),
        ):
            result = deploy.doctor()
        self.assertFalse(result["ok"])
        self.assertTrue(any("env mode must be 0600" in error for error in result["errors"]))
        self.assertTrue(any("override managed" in warning for warning in result["warnings"]))


class ObservationProofTest(IsolatedHomeTest):
    def setUp(self) -> None:
        super().setUp()
        self.values = self.initialize()
        self.now = dt.datetime(2026, 11, 25, 12, 0, tzinfo=dt.timezone.utc)
        self.since = "2026-11-25T11:59:00Z"
        self.nonce = "kem-lf-proof-123"
        self.root_row = {
            "id": "root-1",
            "traceId": "trace-1",
            "name": "opencode.turn",
            "type": "SPAN",
            "isRootObservation": True,
            "parentObservationId": None,
            "input": json.dumps({"prompt": f"Reply with {self.nonce}"}),
        }
        self.generation_row = {
            "id": "generation-1",
            "traceId": "trace-1",
            "name": "assistant",
            "type": "GENERATION",
            "isRootObservation": False,
            "parentObservationId": "root-1",
        }

    def test_v2_pagination_groups_trace_and_proves_root_generation(self) -> None:
        requests: list[tuple[str, dict[str, str]]] = []

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            requests.append((url, headers or {}))
            if len(requests) == 1:
                return {"data": [self.generation_row], "meta": {"cursor": "next-page"}}
            return {"data": [self.root_row], "meta": {"cursor": None}}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            result = deploy.verify_observations(self.nonce, self.since)
        self.assertTrue(result["ok"])
        self.assertEqual(result["pages"], 2)
        self.assertEqual(result["traces"][0]["traceId"], "trace-1")
        self.assertEqual(result["traces"][0]["generationIds"], ["generation-1"])
        self.assertEqual(result["traces"][0]["uiUrl"], "http://127.0.0.1:3000/project/local/traces/trace-1")
        first = urlsplit(requests[0][0])
        second = urlsplit(requests[1][0])
        self.assertEqual(first.path, "/api/public/v2/observations")
        self.assertEqual(second.path, "/api/public/v2/observations")
        query = parse_qs(first.query)
        self.assertEqual(query["fields"], [deploy.OBSERVATION_FIELDS])
        self.assertEqual(query["parseIoAsJson"], ["false"])
        self.assertEqual(query["fromStartTime"], ["2026-11-25T11:59:00.000Z"])
        self.assertEqual(query["toStartTime"], ["2026-11-25T12:00:00.000Z"])
        self.assertEqual(query["environment"], ["development"])
        self.assertEqual(query["userId"], ["rodri"])
        self.assertNotIn("cursor", query)
        self.assertEqual(parse_qs(second.query)["cursor"], ["next-page"])
        expected_token = base64.b64encode(
            f"{self.values['LANGFUSE_INIT_PROJECT_PUBLIC_KEY']}:{self.values['LANGFUSE_INIT_PROJECT_SECRET_KEY']}".encode()
        ).decode()
        self.assertEqual(requests[0][1]["Authorization"], f"Basic {expected_token}")
        rendered = json.dumps(result)
        self.assertNotIn(self.values["LANGFUSE_INIT_PROJECT_SECRET_KEY"], rendered)
        self.assertNotIn(self.root_row["input"], rendered)

    def test_empty_page_with_cursor_is_followed(self) -> None:
        responses = iter(
            [
                {"data": [], "meta": {"cursor": "page-2"}},
                {"data": [self.root_row, self.generation_row], "meta": {"cursor": None}},
            ]
        )
        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=lambda *_args, **_kwargs: next(responses)),
        ):
            result = deploy.verify_observations(self.nonce, self.since)
        self.assertTrue(result["ok"])
        self.assertEqual(result["pages"], 2)

    def test_root_or_generation_mutations_fail_the_proof(self) -> None:
        cases: list[tuple[dict, dict]] = [
            ({**self.root_row, "name": "not-a-turn"}, self.generation_row),
            ({**self.root_row, "input": "different nonce"}, self.generation_row),
            ({**self.root_row, "isRootObservation": False, "parentObservationId": "external"}, self.generation_row),
            (self.root_row, {**self.generation_row, "type": "SPAN"}),
            (self.root_row, {**self.generation_row, "parentObservationId": None}),
            (self.root_row, {**self.generation_row, "traceId": "trace-2"}),
        ]
        for root, generation in cases:
            with self.subTest(root=root, generation=generation):
                with (
                    patch.object(deploy, "_utcnow", return_value=self.now),
                    patch.object(
                        deploy,
                        "_http_request",
                        return_value={"data": [root, generation], "meta": {"cursor": None}},
                    ),
                ):
                    result = deploy.verify_observations(self.nonce, self.since)
                self.assertFalse(result["ok"])
                self.assertEqual(result["traces"], [])

    def test_repeated_cursor_is_refused(self) -> None:
        responses = iter(
            [
                {"data": [], "meta": {"cursor": "same"}},
                {"data": [], "meta": {"cursor": "same"}},
            ]
        )
        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=lambda *_args, **_kwargs: next(responses)),
        ):
            with self.assertRaisesRegex(deploy.DeploymentError, "repeated cursor"):
                deploy.verify_observations(self.nonce, self.since)

    def test_pagination_is_bounded(self) -> None:
        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "MAX_PAGES", 2),
            patch.object(
                deploy,
                "_http_request",
                side_effect=[{"data": [], "meta": {"cursor": "one"}}, {"data": [], "meta": {"cursor": "two"}}],
            ),
        ):
            with self.assertRaisesRegex(deploy.DeploymentError, "safety bound"):
                deploy.verify_observations(self.nonce, self.since)

    def test_invalid_nonce_and_since_are_refused(self) -> None:
        for nonce, since in (("", self.since), ("bad\nnonce", self.since), (self.nonce, "not-a-time"), (self.nonce, "2026-11-25T13:00:00Z")):
            with self.subTest(nonce=nonce, since=since), patch.object(deploy, "_utcnow", return_value=self.now):
                with self.assertRaises(deploy.DeploymentError):
                    deploy.verify_observations(nonce, since)

    def test_latest_trace_picks_newest_turn_and_links_the_timeline(self) -> None:
        older_start = "2026-11-25T11:50:00.000Z"
        newer_start = "2026-11-25T11:58:00.000Z"
        newer_end = "2026-11-25T11:58:40.710Z"
        rows = [
            {
                "id": "old-root",
                "traceId": "trace-old",
                "name": "opencode.turn",
                "type": "SPAN",
                "isRootObservation": True,
                "startTime": older_start,
                "endTime": "2026-11-25T11:50:05.000Z",
                "input": json.dumps([{"role": "user", "content": "older prompt"}]),
                "usageDetails": {"total": 100},
            },
            {
                "id": "not-a-turn",
                "traceId": "trace-other",
                "name": "something.else",
                "type": "SPAN",
                "isRootObservation": True,
                "startTime": "2026-11-25T11:59:00.000Z",
            },
            {
                "id": "new-root",
                "traceId": "trace-new",
                "name": "opencode.turn",
                "type": "SPAN",
                "isRootObservation": True,
                "startTime": newer_start,
                "endTime": newer_end,
                "sessionId": "ses_test",
                "userId": "rodri",
                "traceName": None,
                "input": json.dumps(
                    [{"role": "user", "content": [{"type": "text", "text": "Audit my kem observe skill"}]}]
                ),
                "usageDetails": {"input": 100, "output": 50},
                "totalCost": 0,
            },
        ]
        requests: list[str] = []

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            requests.append(url)
            query = parse_qs(urlsplit(url).query)
            if query.get("traceId") == ["trace-new"]:
                return {
                    "data": [
                        {
                            "id": "generation-1",
                            "type": "GENERATION",
                            "level": "DEFAULT",
                            "usageDetails": {"total": 150},
                            "totalCost": 0,
                        },
                        {"id": "tool-1", "type": "TOOL", "level": "DEFAULT"},
                        {
                            "id": "generation-2",
                            "type": "GENERATION",
                            "level": "ERROR",
                            "usageDetails": {"total": 25},
                        },
                    ]
                }
            return {"data": rows}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            result = deploy.latest_trace(self.since)
        self.assertTrue(result["ok"])
        trace = result["trace"]
        self.assertEqual(trace["traceId"], "trace-new")
        self.assertEqual(trace["label"], "Audit my kem observe skill")
        self.assertEqual(trace["tokens"], 175)
        self.assertEqual(trace["errors"], 1)
        self.assertEqual(trace["toolCount"], 1)
        self.assertEqual(trace["cost"], 0.0)
        self.assertEqual(trace["durationMs"], 40710)
        self.assertEqual(trace["sessionId"], "ses_test")
        self.assertEqual(
            trace["uiUrl"],
            "http://127.0.0.1:3000/project/local/traces/trace-new?view=timeline",
        )
        query = parse_qs(urlsplit(requests[0]).query)
        self.assertEqual(query["fields"], [deploy.LATEST_FIELDS])
        self.assertEqual(query["name"], ["opencode.turn"])
        self.assertEqual(query["isRootObservation"], ["true"])
        self.assertEqual(query["limit"], ["100"])
        self.assertEqual(query["environment"], ["development"])
        self.assertEqual(query["userId"], ["rodri"])

    def test_latest_trace_reports_an_empty_window(self) -> None:
        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", return_value={"data": []}),
        ):
            result = deploy.latest_trace(self.since)
        self.assertFalse(result["ok"])
        self.assertIn("no opencode.turn trace", result["reason"])

    def test_latest_trace_filters_by_session_and_reports_no_match(self) -> None:
        rows = [
            {
                "id": "lead-root",
                "traceId": "trace-lead",
                "name": "opencode.turn",
                "type": "SPAN",
                "isRootObservation": True,
                "startTime": "2026-11-25T11:50:00.000Z",
                "endTime": "2026-11-25T11:50:05.000Z",
                "sessionId": "ses_lead",
                "input": "[]",
                "usageDetails": {"total": 100},
            },
            {
                "id": "other-root",
                "traceId": "trace-other",
                "name": "opencode.turn",
                "type": "SPAN",
                "isRootObservation": True,
                "startTime": "2026-11-25T11:58:00.000Z",
                "endTime": "2026-11-25T11:58:40.000Z",
                "sessionId": "ses_other",
                "input": "[]",
                "usageDetails": {"total": 200},
            },
        ]
        queries: list[dict] = []

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            query = parse_qs(urlsplit(url).query)
            queries.append(query)
            if query.get("traceId"):
                return {"data": []}
            wanted = query.get("sessionId", [None])[0]
            return {"data": [row for row in rows if wanted is None or row.get("sessionId") == wanted]}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            matched = deploy.latest_trace(self.since, "ses_lead")
            missing = deploy.latest_trace(self.since, "ses_missing")
        self.assertTrue(matched["ok"])
        self.assertEqual(matched["session"], "ses_lead")
        self.assertEqual(matched["trace"]["traceId"], "trace-lead")
        self.assertEqual(matched["trace"]["sessionId"], "ses_lead")
        self.assertEqual(queries[0]["sessionId"], ["ses_lead"])
        self.assertFalse(missing["ok"])
        self.assertEqual(missing["session"], "ses_missing")
        self.assertIn("ses_missing", missing["reason"])

    def _episode_fixture(self):
        root = {
            "id": "root-ep",
            "traceId": "trace-ep",
            "name": "opencode.turn",
            "type": "SPAN",
            "isRootObservation": True,
            "startTime": "2026-11-25T11:58:00.000Z",
            "endTime": "2026-11-25T11:58:40.710Z",
            "input": json.dumps([{"role": "user", "content": "audit the skill"}]),
        }
        rows = [
            root,
            {
                "id": "gen-pre", "traceId": "trace-ep", "type": "GENERATION",
                "startTime": "2026-11-25T11:58:01.000Z", "endTime": "2026-11-25T11:58:02.000Z",
                "usageDetails": {"total": 10},
            },
            {
                "id": "tool-skill", "traceId": "trace-ep", "type": "TOOL", "name": "skill",
                "startTime": "2026-11-25T11:58:05.000Z", "endTime": "2026-11-25T11:58:06.000Z",
                "input": json.dumps({"id": "browser"}),
            },
            {
                "id": "gen-browser", "traceId": "trace-ep", "type": "GENERATION",
                "startTime": "2026-11-25T11:58:10.000Z", "endTime": "2026-11-25T11:58:11.000Z",
                "usageDetails": {"total": 100},
            },
            {
                "id": "tool-shell", "traceId": "trace-ep", "type": "TOOL", "name": "shell",
                "level": "ERROR",
                "startTime": "2026-11-25T11:58:12.000Z", "endTime": "2026-11-25T11:58:13.000Z",
            },
            {
                "id": "tool-read", "traceId": "trace-ep", "type": "TOOL", "name": "read",
                "startTime": "2026-11-25T11:58:20.000Z", "endTime": "2026-11-25T11:58:21.000Z",
                "input": json.dumps(
                    {"path": "/home/rodri/src/my-agent-skills/glitch-cat/kem-observe/SKILL.md"}
                ),
            },
            {
                "id": "gen-observe", "traceId": "trace-ep", "type": "GENERATION",
                "startTime": "2026-11-25T11:58:25.000Z", "endTime": "2026-11-25T11:58:26.000Z",
                "usageDetails": {"total": 50},
            },
        ]
        return root, rows

    def test_segment_episodes_splits_at_skill_anchors(self) -> None:
        root, rows = self._episode_fixture()
        episodes = deploy._segment_episodes(root, rows)
        self.assertEqual(
            [(episode["skill"], episode["anchor"]) for episode in episodes],
            [(None, "pre-skill"), ("browser", "skill-tool"), ("kem-observe", "skill-read")],
        )
        pre, browser, observe = episodes
        self.assertEqual((pre["generations"], pre["tokens"], pre["toolCount"]), (1, 10, 0))
        self.assertEqual((browser["generations"], browser["tokens"], browser["errors"]), (1, 100, 1))
        self.assertEqual(browser["toolsByName"], {"shell": 1, "skill": 1})
        self.assertEqual(browser["durationMs"], 15000)
        self.assertEqual(
            browser["firstError"],
            {
                "name": "shell",
                "type": "TOOL",
                "startTime": "2026-11-25T11:58:12.000Z",
                "durationMs": 1000,
            },
        )
        self.assertIsNone(pre["firstError"])
        self.assertIsNone(observe["firstError"])
        self.assertEqual((observe["tokens"], observe["durationMs"]), (50, 20710))
        self.assertEqual(observe["toolsByName"], {"read": 1})

    def test_segment_episodes_falls_back_to_whole_turn(self) -> None:
        root, rows = self._episode_fixture()
        plain = [row for row in rows if deploy._skill_anchor(row) is None]
        episodes = deploy._segment_episodes(root, plain)
        self.assertEqual(len(episodes), 1)
        self.assertEqual(episodes[0]["skill"], None)
        self.assertEqual(episodes[0]["anchor"], "whole-turn")
        self.assertEqual(episodes[0]["tokens"], 160)

    def test_episodes_filters_by_skill_over_fetched_traces(self) -> None:
        root, rows = self._episode_fixture()

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            query = parse_qs(urlsplit(url).query)
            if query.get("traceId") == ["trace-ep"]:
                return {"data": rows}
            return {"data": [root]}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            result = deploy.episodes(self.since, skill="browser")
        self.assertTrue(result["ok"])
        self.assertEqual(result["tracesExamined"], 1)
        self.assertEqual(
            result["episodeSummary"],
            {
                "count": 1,
                "traces": 1,
                "medianDurationMs": 15000,
                "medianTokens": 100,
                "errors": 1,
            },
        )
        self.assertEqual([episode["skill"] for episode in result["episodes"]], ["browser"])
        self.assertNotIn(self.values["LANGFUSE_INIT_PROJECT_SECRET_KEY"], json.dumps(result))

    def _run_episodes(self, root, rows, skill=None):
        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            query = parse_qs(urlsplit(url).query)
            if query.get("traceId") == [root.get("traceId")]:
                return {"data": rows}
            return {"data": [root]}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            return deploy.episodes(self.since, skill=skill)

    def _with_system_marker(self, rows, system, messages=None):
        rows[1] = {
            **rows[1],
            "input": json.dumps(
                {
                    "system": system,
                    "messages": messages
                    or [{"role": "user", "content": "audit the skill"}],
                    "tools": [],
                }
            ),
        }
        return rows

    def test_segment_episodes_records_system_injected_skills_on_every_episode(self) -> None:
        root, rows = self._episode_fixture()
        rows = self._with_system_marker(rows, "prompt [kem mode:skill:apiv-loop] tail")
        episodes = deploy._segment_episodes(root, rows)
        self.assertEqual(
            [(episode["skill"], episode["anchor"]) for episode in episodes],
            [(None, "pre-skill"), ("browser", "skill-tool"), ("kem-observe", "skill-read")],
        )
        self.assertEqual(
            [episode["injectedSkills"] for episode in episodes],
            [["apiv-loop"], ["apiv-loop"], ["apiv-loop"]],
        )

    def test_episodes_matches_injected_skill_on_first_span_only(self) -> None:
        root, rows = self._episode_fixture()
        rows = self._with_system_marker(rows, "prompt [kem mode:skill:apiv-loop] tail")
        result = self._run_episodes(root, rows, skill="apiv-loop")
        self.assertTrue(result["ok"])
        self.assertEqual(result["tracesExamined"], 1)
        self.assertEqual(len(result["episodes"]), 1)
        episode = result["episodes"][0]
        self.assertIsNone(episode["skill"])
        self.assertEqual(episode["anchor"], "pre-skill")
        self.assertEqual(episode["anchorKind"], "skill-injected-turn")
        self.assertEqual(episode["injectedSkills"], ["apiv-loop"])
        self.assertEqual(episode["traceId"], "trace-ep")

    def test_injected_skill_marker_repeated_in_later_generations_is_deduped(self) -> None:
        root, rows = self._episode_fixture()
        rows = self._with_system_marker(
            rows, "[kem mode:skill:apiv-loop] again [kem mode:skill:apiv-loop]"
        )
        rows[3] = {
            **rows[3],
            "input": json.dumps(
                {
                    "system": "prompt [kem mode:skill:apiv-loop] tail",
                    "messages": [{"role": "user", "content": "continue"}],
                    "tools": [],
                }
            ),
        }
        episodes = deploy._segment_episodes(root, rows)
        self.assertEqual(
            [(episode["skill"], episode["anchor"]) for episode in episodes],
            [(None, "pre-skill"), ("browser", "skill-tool"), ("kem-observe", "skill-read")],
        )
        self.assertEqual(
            [episode["injectedSkills"] for episode in episodes],
            [["apiv-loop"], ["apiv-loop"], ["apiv-loop"]],
        )

    def test_marker_quoted_in_user_message_without_system_does_not_match(self) -> None:
        root, rows = self._episode_fixture()
        rows = self._with_system_marker(
            rows,
            "ordinary system prompt",
            messages=[
                {
                    "role": "user",
                    "content": "what does [kem mode:skill:apiv-loop] mean?",
                }
            ],
        )
        episodes = deploy._segment_episodes(root, rows)
        self.assertEqual(
            [episode["injectedSkills"] for episode in episodes], [[], [], []]
        )
        result = self._run_episodes(root, rows, skill="apiv-loop")
        self.assertFalse(result["ok"])
        self.assertEqual(result["episodes"], [])

    def test_multi_skill_system_block_records_both_ids_in_order(self) -> None:
        root, rows = self._episode_fixture()
        rows = self._with_system_marker(
            rows,
            [
                {"type": "text", "text": "intro [kem mode:skill:apiv-loop]"},
                "middle [kem mode:skill:kem-observe] tail",
            ],
        )
        episodes = deploy._segment_episodes(root, rows)
        self.assertEqual(
            [episode["injectedSkills"] for episode in episodes],
            [["apiv-loop", "kem-observe"]] * 3,
        )

    def test_injected_and_real_skill_read_match_exactly_once_via_real_anchor(self) -> None:
        root, rows = self._episode_fixture()
        rows = self._with_system_marker(rows, "prompt [kem mode:skill:apiv-loop] tail")
        rows[5] = {
            **rows[5],
            "input": json.dumps(
                {"path": "/home/rodri/src/my-agent-skills/glitch-cat/apiv-loop/SKILL.md"}
            ),
        }
        episodes = deploy._segment_episodes(root, rows)
        self.assertEqual(
            [(episode["skill"], episode["anchor"]) for episode in episodes],
            [(None, "pre-skill"), ("browser", "skill-tool"), ("apiv-loop", "skill-read")],
        )
        self.assertEqual(episodes[0]["injectedSkills"], ["apiv-loop"])
        result = self._run_episodes(root, rows, skill="apiv-loop")
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["episodes"]), 1)
        episode = result["episodes"][0]
        self.assertEqual(episode["skill"], "apiv-loop")
        self.assertEqual(episode["anchor"], "skill-read")
        self.assertNotIn("anchorKind", episode)
        self.assertEqual(episode["injectedSkills"], ["apiv-loop"])

    def test_scoped_rows_raises_for_injected_only_skill(self) -> None:
        root, rows = self._episode_fixture()
        rows = self._with_system_marker(rows, "prompt [kem mode:skill:apiv-loop] tail")
        with self.assertRaises(deploy.DeploymentError):
            deploy.scoped_rows(root, rows, "apiv-loop")
        result = self._run_episodes(root, rows, skill="apiv-loop")
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["episodes"]), 1)
        self.assertEqual(result["episodes"][0]["anchorKind"], "skill-injected-turn")

    def test_skill_filtered_scan_reaches_beyond_twenty_roots(self) -> None:
        self.assertEqual(deploy.EPISODE_SKILL_SCAN_LIMIT, 200)
        base = dt.datetime(2026, 11, 25, 11, 58, 0, tzinfo=dt.timezone.utc)
        roots = []
        rows_by_trace = {}
        for index in range(25):
            trace_id = f"trace-scan-{index:02d}"
            start = base + dt.timedelta(seconds=index)
            root = {
                "id": f"root-scan-{index:02d}",
                "traceId": trace_id,
                "name": "opencode.turn",
                "type": "SPAN",
                "isRootObservation": True,
                "startTime": start.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                "endTime": (start + dt.timedelta(seconds=5)).strftime(
                    "%Y-%m-%dT%H:%M:%S.000Z"
                ),
            }
            roots.append(root)
            trace_rows = [
                root,
                {
                    "id": f"gen-scan-{index:02d}",
                    "traceId": trace_id,
                    "type": "GENERATION",
                    "startTime": (start + dt.timedelta(seconds=1)).strftime(
                        "%Y-%m-%dT%H:%M:%S.000Z"
                    ),
                    "endTime": (start + dt.timedelta(seconds=2)).strftime(
                        "%Y-%m-%dT%H:%M:%S.000Z"
                    ),
                    "usageDetails": {"total": 1},
                },
            ]
            if index == 0:
                trace_rows[1] = {
                    **trace_rows[1],
                    "input": json.dumps(
                        {
                            "system": "prompt [kem mode:skill:apiv-loop] tail",
                            "messages": [{"role": "user", "content": "scan"}],
                            "tools": [],
                        }
                    ),
                }
            rows_by_trace[trace_id] = trace_rows

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            query = parse_qs(urlsplit(url).query)
            if query.get("traceId"):
                return {"data": rows_by_trace[query["traceId"][0]]}
            return {"data": roots}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            filtered = deploy.episodes(self.since, skill="apiv-loop")
            unfiltered = deploy.episodes(self.since)
        self.assertTrue(filtered["ok"])
        self.assertEqual(filtered["tracesExamined"], 25)
        self.assertFalse(filtered["tracesTruncated"])
        self.assertEqual(len(filtered["episodes"]), 1)
        self.assertEqual(filtered["episodes"][0]["traceId"], "trace-scan-00")
        self.assertEqual(filtered["episodes"][0]["anchorKind"], "skill-injected-turn")
        self.assertEqual(unfiltered["tracesExamined"], 20)
        self.assertTrue(unfiltered["tracesTruncated"])

    def test_record_score_posts_then_ledgers(self) -> None:
        posted: list[dict] = []

        def fake_post(url, payload, *, headers=None):
            posted.append(payload)
            return {"id": "score-1"}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_post_json", side_effect=fake_post),
        ):
            result = deploy.record_score(
                "trace-ep", "verification", 1, "test suite passed", skill="browser"
            )
        self.assertTrue(result["ok"])
        self.assertEqual(
            posted,
            [
                {
                    "name": "verification",
                    "value": 1,
                    "traceId": "trace-ep",
                    "source": "API",
                    "comment": "test suite passed",
                }
            ],
        )
        ledger = deploy._scores_path()
        self.assertEqual(oct(ledger.stat().st_mode)[-3:], "600")
        records = deploy._load_scores()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["id"], "score-1")
        self.assertEqual(records[0]["skill"], "browser")
        self.assertEqual(records[0]["traceId"], "trace-ep")
        self.assertNotIn(self.values["LANGFUSE_INIT_PROJECT_SECRET_KEY"], json.dumps(result))

    def test_record_score_validates_before_any_post(self) -> None:
        def forbidden_post(*_args, **_kwargs):  # pragma: no cover - must not run
            raise AssertionError("POST attempted for invalid score")

        cases = [
            ("bad trace", "verification", 1, "check ran"),
            ("trace-ep", "bad name", 1, "check ran"),
            ("trace-ep", "verification", float("nan"), "check ran"),
            ("trace-ep", "verification", float("inf"), "check ran"),
            ("trace-ep", "verification", True, "check ran"),
            ("trace-ep", "verification", 1, ""),
            ("trace-ep", "verification", 1, "   "),
        ]
        with patch.object(deploy, "_http_post_json", side_effect=forbidden_post):
            for trace_id, name, value, comment in cases:
                with self.subTest(trace_id=trace_id, name=name, value=value, comment=comment):
                    with self.assertRaises(deploy.DeploymentError):
                        deploy.record_score(trace_id, name, value, comment)

    def test_episodes_attaches_ledger_scores_and_summarises(self) -> None:
        root, rows = self._episode_fixture()
        ids = iter(["score-1", "score-2"])

        def fake_post(url, payload, *, headers=None):
            return {"id": next(ids)}

        with patch.object(deploy, "_http_post_json", side_effect=fake_post):
            deploy.record_score("trace-ep", "verification", 1, "passed", skill="browser")
            deploy.record_score("trace-ep", "verification", 0, "failed", skill="browser")

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            query = parse_qs(urlsplit(url).query)
            if query.get("traceId") == ["trace-ep"]:
                return {"data": rows}
            return {"data": [root]}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            result = deploy.episodes(self.since, skill="browser")
        self.assertTrue(result["ok"])
        episode = result["episodes"][0]
        self.assertEqual([score["value"] for score in episode["scores"]], [1, 0])
        self.assertEqual(
            result["scoreSummary"],
            {"verification": {"count": 2, "mean": 0.5, "min": 0.0, "max": 1.0}},
        )

    def test_score_summary_dedupes_same_score_id_and_refuses_duplicate_when_disallowed(self) -> None:
        root, rows = self._episode_fixture()
        posted: list[dict] = []

        def fake_post(url, payload, *, headers=None):
            posted.append(payload)
            return {"id": "score-dup"}

        with patch.object(deploy, "_http_post_json", side_effect=fake_post):
            deploy.record_score("trace-ep", "verification", 1, "passed", skill="browser")
            deploy.record_score("trace-ep", "verification", 0, "failed", skill="browser")
            with self.assertRaises(deploy.DeploymentError):
                deploy.record_score(
                    "trace-ep",
                    "verification",
                    1,
                    "passed again",
                    skill="browser",
                    allow_duplicate=False,
                )
        self.assertEqual(len(posted), 2)
        self.assertEqual(len(deploy._load_scores()), 2)

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            query = parse_qs(urlsplit(url).query)
            if query.get("traceId") == ["trace-ep"]:
                return {"data": rows}
            return {"data": [root]}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            result = deploy.episodes(self.since, skill="browser")
        self.assertEqual(
            [score["id"] for score in result["episodes"][0]["scores"]],
            ["score-dup", "score-dup"],
        )
        self.assertEqual(
            result["scoreSummary"],
            {"verification": {"count": 1, "mean": 1.0, "min": 1.0, "max": 1.0}},
        )

    def test_latest_trace_supports_pi_harness_roots(self) -> None:
        captured_queries: list[dict[str, list[str]]] = []
        pi_root = {
            "id": "obs-pi-1",
            "traceId": "trace-pi-1",
            "name": "Conversational Turn",
            "type": "AGENT",
            "startTime": "2026-11-01T00:05:00Z",
            "endTime": "2026-11-01T00:05:02Z",
            "sessionId": "pi-ses-1",
            "userId": "rodri",
            "isRootObservation": True,
        }
        opencode_root = {
            "id": "obs-oc-1",
            "traceId": "trace-oc-1",
            "name": "opencode.turn",
            "type": "AGENT",
            "startTime": "2026-11-01T00:06:00Z",
            "endTime": "2026-11-01T00:06:01Z",
            "sessionId": "oc-ses-1",
            "userId": "rodri",
            "isRootObservation": True,
        }

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            query = parse_qs(urlsplit(url).query)
            captured_queries.append(query)
            if query.get("traceId"):
                return {"data": []}
            return {"data": [opencode_root, pi_root]}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            result = deploy.latest_trace(self.since, harness="pi")
        self.assertTrue(result["ok"])
        self.assertEqual(result["trace"]["traceId"], "trace-pi-1")
        self.assertEqual(result["trace"]["harness"], "pi")
        self.assertNotIn("name", captured_queries[0])

    def test_latest_trace_supports_agy_and_rejects_unknown_harness(self) -> None:
        captured_queries: list[dict[str, list[str]]] = []
        agy_root = {
            "id": "obs-agy-1",
            "traceId": "trace-agy-1",
            "name": "agy.turn",
            "type": "AGENT",
            "startTime": "2026-11-01T00:05:00Z",
            "endTime": "2026-11-01T00:05:02Z",
            "sessionId": "agy-ses-1",
            "userId": "rodri",
            "isRootObservation": True,
        }

        def fake_http(url: str, *, headers=None, parse_json=False) -> dict:
            query = parse_qs(urlsplit(url).query)
            captured_queries.append(query)
            if query.get("traceId"):
                return {"data": []}
            return {"data": [agy_root]}

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            patch.object(deploy, "_http_request", side_effect=fake_http),
        ):
            result = deploy.latest_trace(self.since, harness="agy")
        self.assertTrue(result["ok"])
        self.assertEqual(result["trace"]["traceId"], "trace-agy-1")
        self.assertEqual(result["trace"]["harness"], "agy")
        self.assertEqual(captured_queries[0].get("name"), ["agy.turn"])

        with (
            patch.object(deploy, "_utcnow", return_value=self.now),
            self.assertRaises(deploy.DeploymentError),
        ):
            deploy.latest_trace(self.since, harness="unknown")

    def test_fetch_trace_rows_accepts_pi_and_agy_roots(self) -> None:
        for name in ("Conversational Turn", "Subagent Turn", "agy.turn"):
            root = {"id": "root-1", "traceId": "t-1", "name": name, "parentObservationId": None}
            with patch.object(deploy, "_http_request", return_value={"data": [root]}):
                found_root, rows = deploy.fetch_trace_rows("t-1")
            self.assertEqual(found_root["name"], name)
            self.assertEqual(len(rows), 1)

    def test_no_legacy_trace_endpoint_is_used(self) -> None:
        source = DEPLOY_PATH.read_text(encoding="utf-8")
        self.assertNotIn("/api/public/" + "traces", source)
        self.assertEqual(deploy.OBSERVATIONS_PATH, "/api/public/v2/observations")


if __name__ == "__main__":
    unittest.main()
