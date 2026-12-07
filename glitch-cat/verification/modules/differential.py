from __future__ import annotations

import json
import re
import shlex
import subprocess
from typing import Any

from verify_common import EXIT_FAIL, EXIT_PASS


def _strip_json_keys(obj: Any, ignore_keys: set[str]) -> Any:
    if isinstance(obj, dict):
        return {
            k: _strip_json_keys(v, ignore_keys)
            for k, v in obj.items()
            if k not in ignore_keys
        }
    if isinstance(obj, list):
        return [_strip_json_keys(item, ignore_keys) for item in obj]
    return obj


def _first_json_diff(old_val: Any, new_val: Any, path: str = "$") -> tuple[str, Any, Any] | None:
    if type(old_val) is not type(new_val):
        return (path, old_val, new_val)
    if isinstance(old_val, dict):
        keys = sorted(set(old_val.keys()) | set(new_val.keys()))
        for key in keys:
            if key not in old_val:
                return (f"{path}.{key}", None, new_val[key])
            if key not in new_val:
                return (f"{path}.{key}", old_val[key], None)
            nested = _first_json_diff(old_val[key], new_val[key], f"{path}.{key}")
            if nested is not None:
                return nested
        return None
    if isinstance(old_val, list):
        limit = min(len(old_val), len(new_val))
        for idx in range(limit):
            nested = _first_json_diff(old_val[idx], new_val[idx], f"{path}[{idx}]")
            if nested is not None:
                return nested
        if len(old_val) != len(new_val):
            return (f"{path}.length", len(old_val), len(new_val))
        return None
    if old_val != new_val:
        return (path, old_val, new_val)
    return None


def _first_text_diff(old_text: str, new_text: str) -> tuple[str, str, str]:
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    limit = max(len(old_lines), len(new_lines))
    for idx in range(limit):
        o = old_lines[idx] if idx < len(old_lines) else "<EOF>"
        n = new_lines[idx] if idx < len(new_lines) else "<EOF>"
        if o != n:
            return (f"line:{idx + 1}", o, n)
    return ("stdout", old_text[:200], new_text[:200])


def _normalize_text(text: str, compiled: list[re.Pattern]) -> str:
    out = text
    for pattern in compiled:
        out = pattern.sub("<NORM>", out)
    return out


def _run_cmd(cmd: str | list[str], args: list[str], stdin_text: str | None,
             timeout_s: float) -> tuple[int, str, str]:
    base = [str(x) for x in cmd] if isinstance(cmd, list) else shlex.split(str(cmd))
    argv = base + [str(a) for a in args]
    proc = subprocess.run(
        argv,
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    return proc.returncode, proc.stdout, proc.stderr


def diff_oracle(old_cmd: str | list[str], new_cmd: str | list[str], inputs: list,
                normalize_patterns: list[str] | tuple[str, ...] = (),
                ignore_json_keys: list[str] | tuple[str, ...] = (),
                allowlist: dict[str, str] | None = None,
                timeout_s: float = 30.0) -> dict:
    """Run old_cmd and new_cmd on identical inputs and localize the first behavioral divergence."""
    compiled = [re.compile(p) for p in normalize_patterns]
    ignored = set(ignore_json_keys)
    allowed = allowlist or {}
    matched = 0
    allowlisted: list[dict] = []
    diverged: list[dict] = []

    for idx, raw_item in enumerate(inputs, 1):
        if isinstance(raw_item, dict):
            item_id = str(raw_item.get("id") or f"case-{idx}")
            args = [str(a) for a in (raw_item.get("args") or [])]
            stdin_text = raw_item.get("stdin")
        else:
            item_id = f"case-{idx}"
            args = []
            stdin_text = str(raw_item)

        old_rc, old_out, old_err = _run_cmd(old_cmd, args, stdin_text, timeout_s)
        new_rc, new_out, new_err = _run_cmd(new_cmd, args, stdin_text, timeout_s)

        finding: dict | None = None
        if old_rc != new_rc:
            finding = {
                "id": item_id,
                "kind": "exit_code",
                "path": "exit_code",
                "old": old_rc,
                "new": new_rc,
                "old_stderr": old_err[:300],
                "new_stderr": new_err[:300],
            }
        else:
            norm_old = _normalize_text(old_out, compiled)
            norm_new = _normalize_text(new_out, compiled)
            try:
                old_json = _strip_json_keys(json.loads(norm_old), ignored)
                new_json = _strip_json_keys(json.loads(norm_new), ignored)
                json_delta = _first_json_diff(old_json, new_json)
                if json_delta is not None:
                    d_path, d_old, d_new = json_delta
                    finding = {
                        "id": item_id,
                        "kind": "json_diff",
                        "path": d_path,
                        "old": d_old,
                        "new": d_new,
                    }
            except json.JSONDecodeError:
                if norm_old != norm_new:
                    t_path, t_old, t_new = _first_text_diff(norm_old, norm_new)
                    finding = {
                        "id": item_id,
                        "kind": "text_diff",
                        "path": t_path,
                        "old": t_old,
                        "new": t_new,
                    }

        if finding is None:
            matched += 1
        elif item_id in allowed:
            allowlisted.append({"id": item_id, "reason": allowed[item_id], "path": finding["path"]})
        else:
            diverged.append(finding)

    verdict = "pass" if not diverged else "fail"
    return {
        "verdict": verdict,
        "exit": EXIT_PASS if verdict == "pass" else EXIT_FAIL,
        "total": len(inputs),
        "matched": matched,
        "allowlisted": allowlisted,
        "diverged": diverged,
        "detail": f"{matched}/{len(inputs)} matched, {len(allowlisted)} allowlisted, {len(diverged)} diverged",
    }
