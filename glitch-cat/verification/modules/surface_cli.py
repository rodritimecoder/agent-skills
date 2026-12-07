from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from verify_common import guard_target_url


def _lookup_dotted(obj, path: str):
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False, None
    return True, cur


def _check_json_expectations(raw_body: str, expectations: dict, problems: list[dict]) -> None:
    if not expectations:
        return
    try:
        parsed = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        problems.append({"kind": "json", "level": "error", "text": f"stdout/body is not valid JSON: {exc}"})
        return
    for key_path, expected in expectations.items():
        found, actual = _lookup_dotted(parsed, key_path)
        if not found:
            problems.append({"kind": "expectation", "level": "error",
                             "text": f"missing JSON path {key_path!r}"})
        elif actual != expected:
            problems.append({"kind": "expectation", "level": "error",
                             "text": f"JSON {key_path!r} == {actual!r}, expected {expected!r}"})


def _to_substrings(value) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    return [str(value)]


def run_cli_surface(cfg: dict, cwd: Path | None = None) -> dict:
    """Execute a CLI command surface and assert exit code, stdout/stderr, JSON, and created files."""
    raw_cmd = cfg.get("command")
    if not raw_cmd:
        return {"layer": "cli", "status": "skip", "detail": "no cli command configured", "problems": []}
    use_shell = bool(cfg.get("shell", False))
    if isinstance(raw_cmd, list):
        cmd = [str(part) for part in raw_cmd]
        use_shell = False
    elif use_shell:
        cmd = str(raw_cmd)
    else:
        cmd = shlex.split(str(raw_cmd))
    env = dict(os.environ)
    for k, v in (cfg.get("env") or {}).items():
        env[str(k)] = str(v)
    work_dir = str(Path(cfg["cwd"]) if cfg.get("cwd") else (cwd or Path.cwd()))
    timeout_s = float(cfg.get("timeout_s", 30.0))
    started = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            input=cfg.get("stdin"),
            capture_output=True,
            text=True,
            cwd=work_dir,
            env=env,
            shell=use_shell,
            timeout=timeout_s,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "layer": "cli",
            "status": "error",
            "detail": f"failed to run CLI command: {exc}",
            "problems": [{"kind": "cli", "level": "error", "text": str(exc)}],
        }
    elapsed = int((time.monotonic() - started) * 1000)
    problems: list[dict] = []
    expected_exit = cfg.get("expect_exit", 0)
    if expected_exit is not None and proc.returncode != int(expected_exit):
        problems.append({
            "kind": "exit_code", "level": "error",
            "text": f"exit code {proc.returncode}, expected {expected_exit}",
        })
    for needle in _to_substrings(cfg.get("expect_stdout")):
        if needle not in proc.stdout:
            problems.append({
                "kind": "expectation", "level": "error",
                "text": f"missing stdout {needle!r}",
            })
    for needle in _to_substrings(cfg.get("expect_stderr")):
        if needle not in proc.stderr:
            problems.append({
                "kind": "expectation", "level": "error",
                "text": f"missing stderr {needle!r}",
            })
    for pattern in _to_substrings(cfg.get("expect_regex")):
        if not re.search(pattern, proc.stdout):
            problems.append({
                "kind": "expectation", "level": "error",
                "text": f"stdout did not match regex {pattern!r}",
            })
    _check_json_expectations(proc.stdout, cfg.get("expect_json") or {}, problems)
    for item in cfg.get("expect_files") or []:
        spec = {"path": item} if isinstance(item, str) else item
        fpath = Path(spec["path"])
        if not fpath.is_absolute():
            fpath = Path(work_dir) / fpath
        if not fpath.is_file():
            problems.append({
                "kind": "file", "level": "error",
                "text": f"expected file missing: {spec['path']}",
            })
        elif spec.get("contains") and spec["contains"] not in fpath.read_text(errors="replace"):
            problems.append({
                "kind": "file", "level": "error",
                "text": f"file {spec['path']} missing {spec['contains']!r}",
            })
    status = "pass" if not problems else "fail"
    return {
        "layer": "cli",
        "status": status,
        "exit_code": proc.returncode,
        "stdout": proc.stdout[:4000],
        "stderr": proc.stderr[:4000],
        "ms": elapsed,
        "detail": f"exit {proc.returncode} in {elapsed}ms, {len(problems)} problem(s)",
        "problems": problems,
    }


def run_http_surface(cfg: dict, allow_remote: bool = False) -> dict:
    """Issue an HTTP request to a service surface and assert status, headers, body, and JSON."""
    url = (cfg.get("url") or "").strip()
    if not url:
        return {"layer": "http", "status": "skip", "detail": "no http url configured", "problems": []}
    guard_target_url(url, allow_remote=allow_remote)
    method = str(cfg.get("method") or "GET").upper()
    headers = {str(k): str(v) for k, v in (cfg.get("headers") or {}).items()}
    raw_body = cfg.get("body")
    payload = None
    if raw_body is not None:
        if isinstance(raw_body, (dict, list)):
            payload = json.dumps(raw_body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        else:
            payload = str(raw_body).encode("utf-8")
    timeout_s = float(cfg.get("timeout_s", 15.0))
    req = urllib.request.Request(url, data=payload, headers=headers, method=method)
    started = time.monotonic()
    resp_status = 0
    resp_headers: dict[str, str] = {}
    resp_body = ""
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            resp_status = resp.status
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            resp_body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        resp_status = exc.code
        resp_headers = {k.lower(): v for k, v in (exc.headers or {}).items()}
        resp_body = exc.read().decode("utf-8", "replace")
        exc.close()
    except (urllib.error.URLError, OSError) as exc:
        return {
            "layer": "http",
            "status": "error",
            "detail": f"HTTP {method} {url} unreachable: {exc}",
            "problems": [{"kind": "http", "level": "error", "text": str(exc)}],
        }
    elapsed = int((time.monotonic() - started) * 1000)
    problems: list[dict] = []
    expected_status = int(cfg.get("expect_status", 200))
    if resp_status != expected_status:
        problems.append({
            "kind": "http_status", "level": "error",
            "text": f"{method} {url} returned {resp_status}, expected {expected_status}",
        })
    for needle in _to_substrings(cfg.get("expect_body")):
        if needle not in resp_body:
            problems.append({
                "kind": "expectation", "level": "error",
                "text": f"missing response body {needle!r}",
            })
    for k, expected in (cfg.get("expect_headers") or {}).items():
        actual = resp_headers.get(str(k).lower())
        if actual is None or str(expected) not in actual:
            problems.append({
                "kind": "expectation", "level": "error",
                "text": f"header {k!r} was {actual!r}, expected {expected!r}",
            })
    _check_json_expectations(resp_body, cfg.get("expect_json") or {}, problems)
    status = "pass" if not problems else "fail"
    return {
        "layer": "http",
        "status": status,
        "http_status": resp_status,
        "body_preview": resp_body[:2000],
        "ms": elapsed,
        "detail": f"{method} {resp_status} in {elapsed}ms, {len(problems)} problem(s)",
        "problems": problems,
    }
