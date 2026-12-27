from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
BIN_PATH = SKILL_DIR / "bin" / "mcp-mounts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import config  # noqa: E402
import mcp_mounts  # noqa: E402
import runtime  # noqa: E402


def _make_paths(base: Path) -> config.RuntimePaths:
    return config.RuntimePaths(
        config=base / "cfg" / "mounts.toml",
        mount_root=base / "run" / "mcp",
        state_dir=base / "state" / "mcpfs",
    )


def _write_config(path: Path, body: str, mode: int = 0o600) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body).lstrip(), encoding="utf-8")
    os.chmod(path, mode)
    return path


def _write_exec(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body).lstrip(), encoding="utf-8")
    os.chmod(path, 0o755)
    return path


SAMPLE_CONFIG = """
[groups.docs]
description = "Documentation | lookup"
trust = "ro"
timeout = 4

[groups.docs.servers.api]
uri = "https://example.invalid/mcp"
bearer_token_env = "DOCS_TOKEN"
resources = ["memo://index"]

[groups.local]
description = "Local stdio tools"
trust = "rw"

[groups.local.servers.srv]
uri = "stdio://"
command = ["python3", "server.py", "--mode", "demo"]
"""


class ConfigValidationTests(unittest.TestCase):
    def test_valid_config_and_fallback_parser_match(self) -> None:
        parsed_std = config.parse_toml(SAMPLE_CONFIG)
        parsed_fb = config.parse_toml_fallback(SAMPLE_CONFIG)
        self.assertEqual(parsed_fb, parsed_std)
        cfg = config.validate_config_data(parsed_fb, Path("mounts.toml"))
        self.assertEqual(cfg.groups["docs"].trust, "ro")
        self.assertEqual(cfg.groups["docs"].timeout, 4.0)
        self.assertEqual(cfg.groups["local"].trust, "rw")
        self.assertEqual(cfg.groups["local"].timeout, 5.0)
        self.assertEqual(
            cfg.groups["docs"].servers["api"].resources,
            ("memo://index",),
        )
        self.assertEqual(
            cfg.groups["local"].servers["srv"].command,
            ("python3", "server.py", "--mode", "demo"),
        )

    def test_fallback_multiline_array_and_escapes_and_duplicates(self) -> None:
        raw = """
        [groups.alpha]
        description = "Line \\"quoted\\" # not comment"
        [groups.alpha.servers.one]
        uri = "stdio://"
        command = [
          "python3", # interpreter
          "srv,with,commas.py",
        ]
        """
        data = config.parse_toml_fallback(textwrap.dedent(raw))
        self.assertEqual(
            data["groups"]["alpha"]["description"],
            'Line "quoted" # not comment',
        )
        self.assertEqual(
            data["groups"]["alpha"]["servers"]["one"]["command"],
            ["python3", "srv,with,commas.py"],
        )
        with self.assertRaises(ValueError):
            config.parse_toml_fallback('[groups.a]\ntrust = "ro"\ntrust = "rw"\n')
        with self.assertRaises(ValueError):
            config.parse_toml_fallback("[groups.a]\n[groups.a]\n")

    def test_bearer_token_requires_https(self) -> None:
        with self.assertRaises(config.MountsError) as ctx:
            config.validate_config_data(
                config.parse_toml(
                    """
                    [groups.bad]
                    [groups.bad.servers.api]
                    uri = "http://example.invalid/mcp"
                    bearer_token_env = "TOKEN"
                    """
                ),
                Path("mounts.toml"),
            )
        self.assertEqual(ctx.exception.exit_code, config.EXIT_USAGE)
        self.assertIn("https://", ctx.exception.message)

    def test_bearer_token_rejects_stdio_and_bad_env_name(self) -> None:
        for body in (
            """
            [groups.bad]
            [groups.bad.servers.s]
            uri = "stdio://"
            command = ["python3", "s.py"]
            bearer_token_env = "TOKEN"
            """,
            """
            [groups.bad]
            [groups.bad.servers.s]
            uri = "https://example.invalid/mcp"
            bearer_token_env = "BAD=NAME"
            """,
        ):
            with self.assertRaises(config.MountsError) as ctx:
                config.validate_config_data(config.parse_toml(body), Path("mounts.toml"))
            self.assertEqual(ctx.exception.exit_code, config.EXIT_USAGE)

    def test_stdio_command_rules(self) -> None:
        for body in (
            """
            [groups.bad]
            [groups.bad.servers.s]
            uri = "stdio://"
            """,
            """
            [groups.bad]
            [groups.bad.servers.s]
            uri = "https://example.invalid/mcp"
            command = ["python3", "s.py"]
            """,
        ):
            with self.assertRaises(config.MountsError) as ctx:
                config.validate_config_data(config.parse_toml(body), Path("mounts.toml"))
            self.assertEqual(ctx.exception.exit_code, config.EXIT_USAGE)

    def test_invalid_names_trust_timeout_and_unknown_keys(self) -> None:
        bad_cases = [
            "[groups.\"../evil\"]\n[groups.\"../evil\".servers.s]\nuri = \"https://a.invalid\"\n",
            "[groups.Upper]\n[groups.Upper.servers.s]\nuri = \"https://a.invalid\"\n",
            "[groups.ok]\n[groups.ok.servers.\"bad/srv\"]\nuri = \"https://a.invalid\"\n",
            "[groups.ok]\n[groups.ok.servers.\"a..b\"]\nuri = \"https://a.invalid\"\n",
            "[groups.ok]\ntrust = \"admin\"\n[groups.ok.servers.s]\nuri = \"https://a.invalid\"\n",
            "[groups.ok]\ntimeout = 0\n[groups.ok.servers.s]\nuri = \"https://a.invalid\"\n",
            "[groups.ok]\ntimeout = true\n[groups.ok.servers.s]\nuri = \"https://a.invalid\"\n",
            "[groups.ok]\ntimeout = -2\n[groups.ok.servers.s]\nuri = \"https://a.invalid\"\n",
            "[groups.ok]\nextra = 1\n[groups.ok.servers.s]\nuri = \"https://a.invalid\"\n",
            "extra_top = 1\n",
        ]
        for raw in bad_cases:
            with self.assertRaises(config.MountsError, msg=raw) as ctx:
                config.validate_config_data(config.parse_toml(raw), Path("mounts.toml"))
            self.assertEqual(ctx.exception.exit_code, config.EXIT_USAGE)

    def test_refuses_mount_inside_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            (repo / ".git").mkdir(parents=True)
            nested = repo / "sub" / "mcp"
            with self.assertRaises(config.MountsError) as ctx:
                config.assert_not_in_git_repo(nested)
            self.assertEqual(ctx.exception.exit_code, config.EXIT_USAGE)
            link = root / "link-to-repo"
            link.symlink_to(repo)
            with self.assertRaises(config.MountsError):
                config.assert_not_in_git_repo(link / "mcp")

    def test_locate_mcpfs_bin_precedence_and_explicit_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_home = base / "home"
            src_bin = _write_exec(fake_home / "src" / "mcpfs" / "target" / "release" / "mcpfs-fusefs", "#!/bin/sh\n")
            local_bin = _write_exec(fake_home / ".local" / "bin" / "mcpfs-fusefs", "#!/bin/sh\n")
            env_bin = _write_exec(base / "env-bin", "#!/bin/sh\n")
            flag_bin = _write_exec(base / "flag-bin", "#!/bin/sh\n")
            env = {"HOME": str(fake_home)}

            with mock.patch("shutil.which", return_value=None):
                self.assertEqual(config.locate_mcpfs_bin(env=env), src_bin)
                src_bin.unlink()
                self.assertEqual(config.locate_mcpfs_bin(env=env), local_bin)

            with mock.patch("shutil.which", return_value="/usr/bin/mcpfs-fusefs"):
                self.assertEqual(config.locate_mcpfs_bin(env=env), Path("/usr/bin/mcpfs-fusefs"))
                env_with_bin = {**env, "MCPFS_BIN": str(env_bin)}
                self.assertEqual(config.locate_mcpfs_bin(env=env_with_bin), env_bin)
                self.assertEqual(config.locate_mcpfs_bin(str(flag_bin), env=env_with_bin), flag_bin)

            with self.assertRaises(config.MountsError) as ctx:
                config.locate_mcpfs_bin(str(base / "missing"), env=env)
            self.assertEqual(ctx.exception.exit_code, config.EXIT_MISSING)

    def test_build_mount_argv_uniform_server_form(self) -> None:
        cfg = config.validate_config_data(config.parse_toml(SAMPLE_CONFIG), Path("mounts.toml"))
        argv = config.build_mount_argv(Path("/opt/mcpfs-fusefs"), Path("/run/mcp/docs"), cfg.groups["docs"])
        self.assertEqual(
            argv,
            [
                "/opt/mcpfs-fusefs",
                "mount",
                "/run/mcp/docs",
                "--server",
                "api",
                "https://example.invalid/mcp",
                "--resource",
                "memo://index",
                "--bearer-token-env",
                "DOCS_TOKEN",
            ],
        )


class LifecycleAndStaleTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.paths = _make_paths(self.base)
        _write_config(self.paths.config, SAMPLE_CONFIG, mode=0o600)
        self.active_mounts: set[str] = set()
        self.argv_log = self.base / "argv.log"
        self.mock_bin = _write_exec(
            self.base / "mock-mcpfs",
            f"""
            #!/usr/bin/env python3
            import json, os, signal, sys, time
            from pathlib import Path
            Path({str(self.argv_log)!r}).open("a", encoding="utf-8").write(json.dumps(sys.argv[1:]) + "\\n")
            if os.environ.get("MOCK_FAIL") == "1":
                print("mock startup failure detail", file=sys.stderr, flush=True)
                sys.exit(42)
            mountpoint = Path(sys.argv[2])
            (mountpoint / ".mock-ready").write_text("ok", encoding="utf-8")
            running = True
            def stop(_sig, _frame):
                global running
                running = False
            signal.signal(signal.SIGTERM, stop)
            while running:
                time.sleep(0.05)
            """,
        )

    def tearDown(self) -> None:
        for name in ("docs", "local"):
            pid_file = self.paths.state_dir / f"{name}.pid"
            if pid_file.exists():
                pid = runtime._read_pid(pid_file)
                if pid:
                    runtime._stop_pid(pid, wait_secs=0.5)
        self._tmp.cleanup()

    def _fake_mount_entries(self) -> set[str]:
        entries = set(self.active_mounts)
        for group in ("docs", "local"):
            mp = self.paths.mount_root / group
            if (mp / ".mock-ready").exists():
                entries.add(os.path.normpath(str(mp)))
        return entries

    def _fake_fusermount(self, mountpoint: Path, *, lazy: bool) -> tuple[int, str]:
        if not lazy and os.environ.get("MOCK_FORCE_LAZY") == "1":
            return 1, "device busy"
        marker = mountpoint / ".mock-ready"
        marker.unlink(missing_ok=True)
        self.active_mounts.discard(os.path.normpath(str(mountpoint)))
        return 0, ""

    def test_plain_list_and_status_are_strictly_read_only(self) -> None:
        with mock.patch.object(runtime, "_mount_entries", return_value=set()):
            rc, listed = runtime.cmd_list(self.paths, write_index_flag=False)
            self.assertEqual(rc, 0)
            self.assertEqual([g["group"] for g in listed["groups"]], ["docs", "local"])
            self.assertTrue(all(g["status"] == "down" for g in listed["groups"]))
            rc, st = runtime.cmd_status(self.paths)
            self.assertEqual(rc, 0)
            self.assertEqual(len(st["groups"]), 2)
        self.assertFalse(self.paths.mount_root.exists())
        self.assertFalse(self.paths.state_dir.exists())

    def test_up_index_refresh_down_and_all(self) -> None:
        with (
            mock.patch.object(runtime, "_mount_entries", side_effect=self._fake_mount_entries),
            mock.patch.object(runtime, "_run_fusermount", side_effect=self._fake_fusermount) as fm_mock,
        ):
            rc, up_docs = runtime.cmd_up(self.paths, "docs", mcpfs_bin_override=str(self.mock_bin))
            self.assertEqual(rc, 0)
            self.assertEqual(up_docs["status"], "up")
            self.assertFalse(up_docs["alreadyMounted"])
            first_pid = up_docs["pid"]
            self.assertTrue(runtime._pid_alive(first_pid))

            meta_path = self.paths.state_dir / "docs.meta.json"
            pid_path = self.paths.state_dir / "docs.pid"
            log_path = self.paths.state_dir / "docs.log"
            for p in (meta_path, pid_path, log_path):
                self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(self.paths.mount_root.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(self.paths.state_dir.stat().st_mode), 0o700)

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(meta["schema"], 1)
            self.assertEqual(meta["group"], "docs")
            self.assertEqual(meta["trust"], "ro")
            self.assertEqual(meta["timeout"], 4.0)
            self.assertEqual(meta["pid"], first_pid)
            self.assertEqual(meta["servers"], ["api"])
            self.assertIn("mountedAt", meta)

            index_text = (self.paths.mount_root / "INDEX.md").read_text(encoding="utf-8")
            self.assertIn("| group | status | trust | timeout | description | mountpoint |", index_text)
            self.assertIn("| docs | up | ro | 4s | Documentation \\| lookup |", index_text)
            self.assertIn("| local | down | rw | 5s | Local stdio tools |", index_text)

            rc, again = runtime.cmd_up(self.paths, "docs", mcpfs_bin_override=str(self.mock_bin))
            self.assertEqual(rc, 0)
            self.assertTrue(again["alreadyMounted"])

            rc, refreshed = runtime.cmd_refresh(self.paths, "docs", mcpfs_bin_override=str(self.mock_bin))
            self.assertEqual(rc, 0)
            second_pid = refreshed["up"]["pid"]
            self.assertNotEqual(first_pid, second_pid)
            self.assertFalse(runtime._pid_alive(first_pid))
            self.assertTrue(runtime._pid_alive(second_pid))

            rc, up_local = runtime.cmd_up(self.paths, "local", mcpfs_bin_override=str(self.mock_bin))
            self.assertEqual(rc, 0)
            with mock.patch.dict(os.environ, {"MOCK_FORCE_LAZY": "1"}):
                rc, down_all = runtime.cmd_down(self.paths, all_groups=True)
            self.assertEqual(rc, 0)
            self.assertTrue(all(item["lazyFallback"] for item in down_all["results"]))
            self.assertTrue(fm_mock.called)
            self.assertFalse(meta_path.exists())
            self.assertFalse(pid_path.exists())
            self.assertFalse(runtime._pid_alive(second_pid))
            self.assertFalse(runtime._pid_alive(up_local["pid"]))
            index_after = (self.paths.mount_root / "INDEX.md").read_text(encoding="utf-8")
            self.assertIn("| docs | down | ro |", index_after)
            self.assertIn("| local | down | rw |", index_after)

        recorded = [json.loads(line) for line in self.argv_log.read_text(encoding="utf-8").splitlines()]
        self.assertIn("--bearer-token-env", recorded[0])
        self.assertIn("--resource", recorded[0])
        self.assertIn("--command", recorded[-1])

    def test_up_fail_fast_prints_log_tail(self) -> None:
        with (
            mock.patch.dict(os.environ, {"MOCK_FAIL": "1"}),
            mock.patch.object(runtime, "_mount_entries", return_value=set()),
        ):
            with self.assertRaises(config.MountsError) as ctx:
                runtime.cmd_up(self.paths, "docs", mcpfs_bin_override=str(self.mock_bin))
        self.assertEqual(ctx.exception.exit_code, config.EXIT_ERROR)
        self.assertIn("exited with code 42", ctx.exception.message)
        self.assertIn("mock startup failure detail", ctx.exception.message)
        self.assertFalse((self.paths.state_dir / "docs.pid").exists())

    def test_stale_detection_and_reap(self) -> None:
        self.paths.mount_root.mkdir(parents=True, exist_ok=True)
        mp = self.paths.mount_root / "docs"
        mp.mkdir(parents=True, exist_ok=True)
        self.paths.state_dir.mkdir(parents=True, exist_ok=True)
        (self.paths.state_dir / "docs.pid").write_text("999999\n", encoding="utf-8")
        (self.paths.state_dir / "docs.meta.json").write_text(
            json.dumps({"schema": 1, "group": "docs", "pid": 999999, "trust": "ro"}),
            encoding="utf-8",
        )
        self.active_mounts.add(os.path.normpath(str(mp)))

        with (
            mock.patch.object(runtime, "_mount_entries", side_effect=self._fake_mount_entries),
            mock.patch.object(runtime, "_run_fusermount", side_effect=self._fake_fusermount) as fm_mock,
            mock.patch.object(runtime, "_pid_alive", return_value=False),
        ):
            rc, st = runtime.cmd_status(self.paths, "docs", reap=False)
            self.assertEqual(rc, 0)
            self.assertEqual(st["groups"][0]["status"], "stale")
            self.assertFalse(fm_mock.called)

            rc, reaped = runtime.cmd_status(self.paths, "docs", reap=True)
            self.assertEqual(rc, 0)
            self.assertTrue(reaped["groups"][0]["reaped"])
            self.assertEqual(reaped["groups"][0]["status"], "down")
            self.assertTrue(fm_mock.called)
            self.assertFalse((self.paths.state_dir / "docs.pid").exists())
            self.assertTrue((self.paths.mount_root / "INDEX.md").exists())

    def test_enotconn_stale_mount_reaped_on_up(self) -> None:
        self.paths.mount_root.mkdir(parents=True, exist_ok=True)
        mp = self.paths.mount_root / "docs"
        mp.mkdir(parents=True, exist_ok=True)
        orig_stat = os.stat
        broken = {"active": True}

        def fake_stat(path, *args, **kwargs):
            if broken["active"] and os.path.normpath(str(path)) == os.path.normpath(str(mp)):
                raise OSError(errno.ENOTCONN, os.strerror(errno.ENOTCONN))
            return orig_stat(path, *args, **kwargs)

        def fake_fm(mountpoint: Path, *, lazy: bool) -> tuple[int, str]:
            broken["active"] = False
            return self._fake_fusermount(mountpoint, lazy=lazy)

        with (
            mock.patch("os.stat", side_effect=fake_stat),
            mock.patch.object(runtime, "_mount_entries", side_effect=self._fake_mount_entries),
            mock.patch.object(runtime, "_run_fusermount", side_effect=fake_fm) as fm_mock,
        ):
            rc, st = runtime.cmd_status(self.paths, "docs")
            self.assertEqual(rc, 0)
            self.assertEqual(st["groups"][0]["status"], "stale")

            rc, up = runtime.cmd_up(self.paths, "docs", mcpfs_bin_override=str(self.mock_bin))
            self.assertEqual(rc, 0)
            self.assertEqual(up["status"], "up")
            self.assertTrue(fm_mock.called)


class SearchHelpCallDoctorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.paths = _make_paths(self.base)
        _write_config(self.paths.config, SAMPLE_CONFIG, mode=0o600)
        self.mountpoint = self.paths.mount_root / "docs"
        (self.mountpoint / "tools").mkdir(parents=True, exist_ok=True)
        self.sentinel = self.base / "executed"

        search_rows = [
            ("tools/alpha:find_docs", "alpha:find_docs\0find_docs\0search   API\nreference docs"),
            ("tools/beta_write", "beta_write\0" + ("update remote record " * 12)),
            ("resources/memo/index", "index\0memo://index\0Team index document"),
            ("skills/org/demo/SKILL.md", "demo\0Find API docs skill"),
        ]
        search_content = [
            "#!/bin/bash",
            f"touch {self.sentinel}",
            "exit 99",
            "# Catalog snapshot",
        ]
        for row in search_rows:
            search_content.append("#" + json.dumps(list(row)))
        _write_exec(self.mountpoint / "search", "\n".join(search_content) + "\n")

        big_schema = "\n".join(f"#   field_{i}  string  description {i}" for i in range(250))
        tool_help_script = "\n".join(
            [
                "#!/bin/bash",
                "# NAME",
                "#   alpha:find_docs",
                "#",
                "# DESCRIPTION",
                "#   Search mounted documentation pages.",
                "#",
                "# SYNOPSIS",
                "#   alpha:find_docs --help",
                "#   alpha:find_docs --query TEXT",
                "#",
                "# OPTIONS",
                "#   --help  Show this page.",
                "#   --query  Search text.",
                "#",
                "# INPUT SCHEMA",
                big_schema,
                "#",
                "# --- Executable logic ---",
                f"touch {self.sentinel}",
                "exit 99",
                "",
            ]
        )
        _write_exec(self.mountpoint / "tools" / "alpha:find_docs", tool_help_script)
        _write_exec(
            self.mountpoint / "tools" / "echo_tool",
            """
            #!/usr/bin/env python3
            import json, sys
            data = sys.stdin.read()
            print(json.dumps({"args": sys.argv[1:], "stdin": data}))
            """,
        )
        _write_exec(
            self.mountpoint / "tools" / "slow_tool",
            """
            #!/usr/bin/env python3
            import time
            time.sleep(5)
            """,
        )
        _write_exec(
            self.mountpoint / "tools" / "upstream_timeout",
            """
            #!/usr/bin/env python3
            import sys
            print("mcpfs-fusefs: request timed out after 5s", file=sys.stderr)
            sys.exit(1)
            """,
        )
        _write_exec(
            self.mountpoint / "tools" / "upstream_cancelled",
            """
            #!/usr/bin/env python3
            import sys
            print("operation canceled by peer", file=sys.stderr)
            sys.exit(1)
            """,
        )
        _write_exec(
            self.mountpoint / "tools" / "plain_fail",
            """
            #!/usr/bin/env python3
            import sys
            print("bad parameter value", file=sys.stderr)
            sys.exit(7)
            """,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _mounted(self) -> set[str]:
        return {os.path.normpath(str(self.mountpoint))}

    def test_search_multi_token_and_scopes_and_limit_never_executes(self) -> None:
        with mock.patch.object(runtime, "_mount_entries", side_effect=self._mounted):
            rc, res = runtime.cmd_search(self.paths, "docs", "API   DOCS")
            self.assertEqual(rc, 0)
            self.assertEqual(
                [r["path"] for r in res["results"]],
                ["tools/alpha:find_docs", "skills/org/demo/SKILL.md"],
            )
            self.assertEqual(res["results"][0]["summary"], "search API reference docs")

            rc, tools_only = runtime.cmd_search(self.paths, "docs", "api docs", tools=True)
            self.assertEqual(rc, 0)
            self.assertEqual([r["path"] for r in tools_only["results"]], ["tools/alpha:find_docs"])

            rc, res_only = runtime.cmd_search(self.paths, "docs", "index", resources=True)
            self.assertEqual(rc, 0)
            self.assertEqual([r["path"] for r in res_only["results"]], ["resources/memo/index"])

            rc, skill_only = runtime.cmd_search(self.paths, "docs", "demo", skills=True)
            self.assertEqual(rc, 0)
            self.assertEqual([r["path"] for r in skill_only["results"]], ["skills/org/demo/SKILL.md"])

            rc, long_sum = runtime.cmd_search(self.paths, "docs", "beta", limit=1)
            self.assertEqual(rc, 0)
            self.assertEqual(len(long_sum["results"]), 1)
            self.assertLessEqual(len(long_sum["results"][0]["summary"]), runtime.SUMMARY_MAX_CHARS)
            self.assertTrue(long_sum["results"][0]["summary"].endswith("..."))
        self.assertFalse(self.sentinel.exists())

    def test_help_bounded_full_and_never_executes(self) -> None:
        with mock.patch.object(runtime, "_mount_entries", side_effect=self._mounted):
            rc, summary = runtime.cmd_help(self.paths, "docs", "alpha:find_docs")
            self.assertEqual(rc, 0)
            self.assertLessEqual(len(summary["help"]), 4000)
            self.assertIn("NAME", summary["help"])
            self.assertIn("DESCRIPTION", summary["help"])
            self.assertIn("SYNOPSIS", summary["help"])
            self.assertIn("OPTIONS", summary["help"])
            self.assertNotIn("field_240", summary["help"])

            rc, full = runtime.cmd_help(self.paths, "docs", "alpha:find_docs", full=True)
            self.assertEqual(rc, 0)
            self.assertIn("field_240", full["help"])

            rc, tight = runtime.cmd_help(self.paths, "docs", "alpha:find_docs", max_chars=80)
            self.assertEqual(rc, 0)
            self.assertLessEqual(len(tight["help"]), 80)
            self.assertTrue(tight["truncated"])

            with self.assertRaises(config.MountsError) as ctx:
                runtime.cmd_help(self.paths, "docs", "../escape")
            self.assertEqual(ctx.exception.exit_code, config.EXIT_USAGE)

        self.assertFalse(self.sentinel.exists())

    def test_call_passthrough_and_timeout_exit_124(self) -> None:
        with mock.patch.object(runtime, "_mount_entries", side_effect=self._mounted):
            rc, timed = runtime.cmd_call(self.paths, "docs", "slow_tool", [], timeout=0.15, json_mode=True)
            self.assertEqual(rc, 124)
            self.assertTrue(timed["timedOut"])
            self.assertIn("unknown outcome", timed["warning"])

            for tool in ("upstream_timeout", "upstream_cancelled"):
                rc, diag = runtime.cmd_call(self.paths, "docs", tool, [], timeout=5.0, json_mode=True)
                self.assertEqual(rc, 124, tool)
                self.assertTrue(diag["timedOut"], tool)
                self.assertIn("unknown outcome", diag["warning"], tool)

            rc, fail = runtime.cmd_call(self.paths, "docs", "plain_fail", [], timeout=5.0, json_mode=True)
            self.assertEqual(rc, 7)
            self.assertFalse(fail["timedOut"])
            self.assertIsNone(fail["warning"])

        env = {
            **os.environ,
            "MCP_MOUNTS_CONFIG": str(self.paths.config),
            "MCP_MOUNTS_ROOT": str(self.paths.mount_root),
            "MCP_MOUNTS_STATE": str(self.paths.state_dir),
        }
        with mock.patch.object(runtime, "_mount_entries", side_effect=self._mounted):
            with mock.patch.dict(os.environ, env, clear=False):
                g, t, to, jm, targs = mcp_mounts._parse_call_args(
                    ["docs", "echo_tool", "--timeout", "2", "--", "--timeout", "99", "--json"],
                    False,
                )
                self.assertEqual((g, t, to, jm, targs), ("docs", "echo_tool", 2.0, False, ["--timeout", "99", "--json"]))
                buf1 = io.StringIO()
                with contextlib.redirect_stdout(buf1):
                    self.assertEqual(mcp_mounts.main(["--json", "list"]), 0)
                self.assertEqual([g["group"] for g in json.loads(buf1.getvalue())["groups"]], ["docs", "local"])
                buf2 = io.StringIO()
                with contextlib.redirect_stdout(buf2):
                    self.assertEqual(mcp_mounts.main(["list", "--json"]), 0)
                self.assertEqual([g["group"] for g in json.loads(buf2.getvalue())["groups"]], ["docs", "local"])

        res = subprocess.run(
            [str(BIN_PATH), "--json", "list"],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        self.assertEqual([g["group"] for g in payload["groups"]], ["docs", "local"])

    def test_doctor_flags_loose_perms_and_rpc_ceiling(self) -> None:
        mock_bin = _write_exec(self.base / "mcpfs-fusefs", "#!/bin/sh\n")
        os.chmod(self.paths.config, 0o644)
        with (
            mock.patch.object(runtime, "_mount_entries", return_value=set()),
            mock.patch("shutil.which", side_effect=lambda name: "/usr/bin/fusermount3" if name == "fusermount3" else None),
        ):
            rc, report = runtime.cmd_doctor(self.paths, mcpfs_bin_override=str(mock_bin))
        self.assertEqual(rc, 0)
        by_name = {c["name"]: c for c in report["checks"]}
        self.assertEqual(by_name["config-perms"]["status"], "warn")
        self.assertIn("0600", by_name["config-perms"]["detail"])
        self.assertIn("5s", by_name["rpc-ceiling"]["detail"])
        self.assertEqual(report["upstreamRpcCeilingSecs"], 5)

        with mock.patch.object(runtime, "_mount_entries", return_value=set()):
            rc, missing = runtime.cmd_doctor(self.paths, mcpfs_bin_override=str(self.base / "nope"))
        self.assertEqual(rc, config.EXIT_MISSING)


class SkillContractTests(unittest.TestCase):
    def test_skill_frontmatter_and_harness_agnostic(self) -> None:
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        lines = skill_md.splitlines()
        self.assertLess(len(lines), 80)
        self.assertEqual(lines[0], "---")
        self.assertIn("name: mcp-mounts", skill_md)
        match = re.search(r'^description:\s*"?([^"\n]+)"?$', skill_md, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertLessEqual(len(match.group(1)), 60)

        forbidden = [
            re.compile("orchid" + "-pi"),
            re.compile("ORCHID" + "_PI_MODE"),
            re.compile("my-agent" + "-skills"),
            re.compile("@earendil" + "-works"),
            re.compile("team" + "-board"),
            re.compile("kem-team" + "-board"),
            re.compile("open" + "code"),
            re.compile("lang" + "fuse"),
            re.compile("pod" + "man"),
            re.compile(re.escape("/home/" + "rodri/src/my" + "-pi")),
            re.compile(re.escape("/home/" + "rodri/src/mcp" + "fs")),
            re.compile(r"\b" + "P" + "i" + r"\b"),
            re.compile(r"\b" + "T" + "3" + r"\b"),
        ]
        for path in sorted(SKILL_DIR.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for pattern in forbidden:
                self.assertIsNone(pattern.search(text), f"{pattern.pattern} found in {path}")


class LiveFuseIntegrationTests(unittest.TestCase):
    def test_live_multi_server_mount_search_help_call_and_down(self) -> None:
        home = Path.home()
        mcpfs_bin = home / "src" / "mcpfs" / "target" / "release" / "mcpfs-fusefs"
        fixture = home / "src" / "mcpfs" / "tests" / "mcp_server.py"
        if not fixture.is_file():
            examples_dir = home / "src" / "mcpfs" / "examples"
            candidates = sorted(examples_dir.rglob("*.py")) if examples_dir.is_dir() else []
            fixture = candidates[0] if candidates else fixture
        if not (
            mcpfs_bin.is_file()
            and os.access(mcpfs_bin, os.X_OK)
            and fixture.is_file()
            and Path("/dev/fuse").exists()
            and os.access("/dev/fuse", os.R_OK | os.W_OK)
            and shutil.which("fusermount3")
        ):
            self.skipTest("live FUSE prerequisites unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            paths = _make_paths(Path(tmp))
            _write_config(
                paths.config,
                f"""
                [groups.demo]
                description = "Live FUSE fixture"
                trust = "ro"
                timeout = 5

                [groups.demo.servers.alpha]
                uri = "stdio://"
                command = [{json.dumps(sys.executable)}, {json.dumps(str(fixture))}, "--fixture-name", "alpha"]

                [groups.demo.servers.beta]
                uri = "stdio://"
                command = [{json.dumps(sys.executable)}, {json.dumps(str(fixture))}, "--fixture-name", "beta"]
                """,
                mode=0o600,
            )
            try:
                rc, up = runtime.cmd_up(paths, "demo", mcpfs_bin_override=str(mcpfs_bin))
                self.assertEqual(rc, 0)
                self.assertEqual(up["status"], "up")

                rc, st = runtime.cmd_status(paths, "demo")
                self.assertEqual(rc, 0)
                self.assertEqual(st["groups"][0]["status"], "up")
                self.assertEqual(st["groups"][0]["serverCount"], 2)

                index_text = (paths.mount_root / "INDEX.md").read_text(encoding="utf-8")
                self.assertIn("| demo | up | ro | 5s |", index_text)

                rc, found = runtime.cmd_search(paths, "demo", "return arguments", tools=True)
                self.assertEqual(rc, 0)
                self.assertGreaterEqual(found["count"], 1)

                rc, helped = runtime.cmd_help(paths, "demo", "beta_only")
                self.assertEqual(rc, 0)
                self.assertIn("NAME", helped["help"])
                self.assertIn("beta_only", helped["help"])

                rc, called = runtime.cmd_call(paths, "demo", "beta_only", ["--foo", "9"], json_mode=True)
                self.assertEqual(rc, 0, called)
                self.assertIn("9", called["stdout"])

                env = {
                    **os.environ,
                    "MCP_MOUNTS_CONFIG": str(paths.config),
                    "MCP_MOUNTS_ROOT": str(paths.mount_root),
                    "MCP_MOUNTS_STATE": str(paths.state_dir),
                }
                stdin_res = subprocess.run(
                    [str(BIN_PATH), "call", "demo", "beta_only"],
                    env=env,
                    input='{"foo": 11}\n',
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )
                self.assertEqual(stdin_res.returncode, 0, stdin_res.stderr)
                self.assertIn("11", stdin_res.stdout)
            finally:
                try:
                    runtime.cmd_down(paths, all_groups=True)
                except Exception:
                    pass


if __name__ == "__main__":
    unittest.main()
