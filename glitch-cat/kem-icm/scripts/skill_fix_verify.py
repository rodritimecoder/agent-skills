#!/usr/bin/env python3
"""skill_fix_verify.py — tier checks 2B (verify for real) and 2A (fresh judge).

Tier 2B [01:12]: run the skill's own `verify-app run --pass ...` when a
.verify pass file is discoverable (skill dir first, else git top), bounded
by a timeout; map verify-app exits 0 pass / 1 fail / 2 usage-fail /
3-4 unconfigured (see verification SKILL.md exit table). With no pass
file — or alongside one when pass2 checks are supplied — derive from
pass2 checks (ok True/False/None). Precedence across sources:
fail > unconfigured > gap > pass.

Tier 2A [01:34]: run `verify-app audit --json <repo>` and parse its
`self_checked` + per-stage/sdlc `checked_by` values. A judge that shares
the author's context is not a judge: agent/self-checked stages fail,
`nothing`-checked stages are a gap, code/human/separate_reviewer pass.
Audit process-exits 4 when gaps exist, so parse JSON on exit 0 or 4;
unconfigured only on unparseable/missing output or binary failure.

`check_packet` stamps a spec file (path + sha256 + builder session) so a
later fresh-context checker can be validated against the builder with
`validate_fresh`.

Exit codes for this module's helpers are carried in tier dicts, not
process exits; no CLI is provided.
"""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import threading
import time
from pathlib import Path

_VERIFY_CACHE_LOCK = threading.Lock()

RUN_TIMEOUT = 15
AUDIT_TIMEOUT = 15
GIT_TIMEOUT = 10

_SELF_CHECKED_BY = {"agent", "self"}

_BLOCKING_2A_STAGES = frozenset({"plan", "verify", "review"})
FRESH_VERDICT_FILENAME = ".skill-fix-fresh.json"

_PRECEDENCE = {"pass": 0, "gap": 1, "unconfigured": 2, "fail": 3}
_WORSE = {v: k for k, v in _PRECEDENCE.items()}


def _run(cmd: list[str], timeout: int, cwd: Path | None) -> dict:
    """Copy of skill_fix.run_check shape [01:12], plus captured output."""
    start = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(cwd) if cwd is not None and Path(cwd).is_dir() else None,
        )
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-2:]
        return {
            "exit": proc.returncode,
            "seconds": round(time.monotonic() - start, 2),
            "tail": tail,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "exit": -1,
            "seconds": round(time.monotonic() - start, 2),
            "tail": [str(exc)[:160]],
            "stdout": "",
            "stderr": str(exc),
            "error": str(exc)[:300],
        }


def _git_top(base: Path) -> Path | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(base), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return Path(proc.stdout.strip().splitlines()[0])
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        resolved = base.resolve()
    except OSError:
        resolved = base
    for parent in [resolved, *resolved.parents]:
        if (parent / ".git").exists():
            return parent
    return None


def _discover_pass_file(base: Path, *, git_top: Path | None = None) -> Path | None:
    """<base>/.verify/*.json first match else <git-top>/.verify/*.json [01:12]."""
    local = sorted((base / ".verify").glob("*.json")) if base.is_dir() else []
    if local:
        return local[0]
    top = git_top if git_top is not None else _git_top(base)
    if top is not None and top != base:
        found = sorted((top / ".verify").glob("*.json"))
        if found:
            return found[0]
    return None


def _pass2_source(pass2_checks: list[dict]) -> tuple[str, str, dict]:
    """AC-3 derivation: any False => fail; >=1 True => pass; none run => gap."""
    total = len(pass2_checks)
    passed = sum(1 for c in pass2_checks if isinstance(c, dict) and c.get("ok") is True)
    failed = sum(1 for c in pass2_checks if isinstance(c, dict) and c.get("ok") is False)
    skipped = total - passed - failed
    evidence = {"total": total, "passed": passed, "failed": failed, "skipped": skipped}
    if failed:
        names = [
            str(c.get("name", "?"))
            for c in pass2_checks
            if isinstance(c, dict) and c.get("ok") is False
        ]
        return "fail", f"pass2 checks failed: {', '.join(names)}", evidence
    if passed:
        return "pass", f"pass2 checks passed: {passed}/{total}", evidence
    return "gap", "pass2 checks: none executed (all skipped)", evidence


def _verify_run_source(pass_file: Path, base: Path, verify_app_cmd: list[str]) -> tuple[str, str, dict]:
    """Run verify-app run --pass <file> bounded; map exits per SKILL.md [01:12]."""
    if not verify_app_cmd:
        return "unconfigured", "verify-app command is empty", {"pass_file": str(pass_file), "exit": None}
    cmd = [*verify_app_cmd, "run", "--pass", str(pass_file)]
    result = _run(cmd, RUN_TIMEOUT, base)
    code = result["exit"]
    evidence = {
        "pass_file": str(pass_file),
        "exit": code,
        "seconds": result.get("seconds"),
        "tail": result.get("tail", []),
    }
    if "error" in result:
        evidence["error"] = result["error"]
        return "unconfigured", f"verify-app run could not execute: {result['error']}", evidence
    if code == 0:
        return "pass", f"verify-app run --pass {pass_file.name} passed (exit 0)", evidence
    if code == 1:
        return "fail", f"verify-app run --pass {pass_file.name} failed (exit 1)", evidence
    if code == 2:
        return "fail", f"verify-app run usage error (exit 2): {pass_file}", evidence
    if code in (3, 4):
        return (
            "unconfigured",
            f"verify-app run unconfigured/dependency down (exit {code})",
            evidence,
        )
    return "unconfigured", f"verify-app run unexpected exit {code}", evidence


def verify_tier(
    *,
    base: Path,
    pass2_checks: list[dict],
    verify_app_cmd: list[str],
    git_top: Path | None = None,
    verify_run_cache: dict[Path, tuple[str, str, dict]] | None = None,
) -> dict:
    """Tier 2B [01:12] — verify for real.

    Discover a .verify pass file (skill dir, else git top); when found run
    `verify-app run --pass ...` bounded and map exits 0/1/2/3/4 to
    pass/fail/fail(usage)/unconfigured/unconfigured (timeout/OSError also
    unconfigured). Pass2 checks are a source too: from them, any ok=False
    fails, >=1 ok=True passes, zero executed is a gap. Tier is the worst
    source by fail > unconfigured > gap > pass; gap only when every
    source is gap/absent. Absent pass2 (no checks supplied alongside a
    pass file) does not drag a pass-file pass down to gap.
    """
    base = Path(base)
    checks = list(pass2_checks) if pass2_checks else []
    pass_file = _discover_pass_file(base, git_top=git_top)

    sources: list[tuple[str, str]] = []
    evidence: dict = {
        "pass_file": str(pass_file) if pass_file else None,
        "sources": {},
    }

    if pass_file is not None:
        cache_key = pass_file.resolve()
        cached = None
        if verify_run_cache is not None:
            with _VERIFY_CACHE_LOCK:
                cached = verify_run_cache.get(cache_key)
        if cached is not None:
            status, detail, cached_ev = cached
            ev = copy.deepcopy(cached_ev)
        else:
            status, detail, ev = _verify_run_source(pass_file, base, verify_app_cmd)
            if verify_run_cache is not None:
                with _VERIFY_CACHE_LOCK:
                    verify_run_cache[cache_key] = (status, detail, copy.deepcopy(ev))
        sources.append((status, detail))
        evidence["sources"]["verify_run"] = {"status": status, "detail": detail, **ev}
        evidence["pass_file_exit"] = ev.get("exit")
        evidence["exit"] = ev.get("exit")
        if checks:
            p_status, p_detail, p_ev = _pass2_source(checks)
            sources.append((p_status, p_detail))
            evidence["sources"]["pass2"] = {"status": p_status, "detail": p_detail, **p_ev}
    else:
        p_status, p_detail, p_ev = _pass2_source(checks)
        sources.append((p_status, p_detail))
        evidence["sources"]["pass2"] = {"status": p_status, "detail": p_detail, **p_ev}

    worst_rank = max((_PRECEDENCE[s] for s, _ in sources), default=_PRECEDENCE["gap"])
    status = _WORSE[worst_rank]
    detail = "; ".join(d for _, d in sources) if sources else "no verify sources"
    return {"tier": "2B", "status": status, "evidence": evidence, "detail": detail}


def _iter_audit_entries(data: dict) -> list[tuple[str, dict]]:
    """Yield (stage_name, entry) from stages list and sdlc dict/list."""
    entries: list[tuple[str, dict]] = []
    stages = data.get("stages")
    if isinstance(stages, list):
        for item in stages:
            if isinstance(item, dict):
                name = str(item.get("stage") or item.get("name") or "?")
                entries.append((name, item))
    elif isinstance(stages, dict):
        for name, item in stages.items():
            if isinstance(item, dict):
                entries.append((str(name), item))
    sdlc = data.get("sdlc")
    if isinstance(sdlc, dict):
        for name, item in sdlc.items():
            if isinstance(item, dict):
                entries.append((str(name), item))
    elif isinstance(sdlc, list):
        for item in sdlc:
            if isinstance(item, dict):
                name = str(item.get("stage") or item.get("name") or "?")
                entries.append((name, item))
    return entries


def _parse_json_output(text: str) -> dict | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, ValueError):
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(text[start : end + 1])
            return data if isinstance(data, dict) else None
        except (json.JSONDecodeError, ValueError):
            return None
    return None


def load_fresh_verdict(path: Path) -> dict | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def fresh_packet_assessment(
    fresh_verdict: dict | None,
    *,
    builder_session: str | None = None,
    spec_path: Path | None = None,
) -> dict:
    """Trust-check a fresh-judge verdict record against the pinned spec.

    Valid means: verdict recorded, sha256 matches the spec bytes now on
    disk, and the checker session is present and distinct from the
    builder (validate_fresh). A valid packet with verdict "fail" fails
    tier 2A; a valid "pass" satisfies in-scope unchecked stages. Any
    other packet is untrusted evidence and satisfies nothing.
    """
    if not isinstance(fresh_verdict, dict):
        return {"present": False, "valid": False, "reason": "no fresh verdict packet"}
    verdict = fresh_verdict.get("verdict")
    checker = fresh_verdict.get("checker_session")
    builder = fresh_verdict.get("builder_session") or builder_session
    assessment = {
        "present": True,
        "valid": False,
        "verdict": verdict,
        "checker_session": checker,
        "builder_session": builder,
        "sha256": fresh_verdict.get("sha256"),
        "reason": "",
    }
    sha_ok = False
    if spec_path is not None and isinstance(fresh_verdict.get("sha256"), str):
        try:
            sha_ok = hashlib.sha256(Path(spec_path).read_bytes()).hexdigest() == fresh_verdict["sha256"]
        except OSError:
            sha_ok = False
    if not sha_ok:
        assessment["reason"] = "sha256 does not match current spec bytes"
        return assessment
    if not validate_fresh(builder, checker):
        assessment["reason"] = "checker_session missing or not distinct from builder_session"
        return assessment
    if verdict not in ("pass", "fail"):
        assessment["reason"] = f"unrecognized verdict: {verdict!r}"
        return assessment
    assessment["valid"] = True
    assessment["reason"] = f"fresh verdict {verdict}"
    return assessment


def fresh_tier(
    *,
    repo: Path,
    verify_app_cmd: list[str],
    builder_session: str | None = None,
    fresh_verdict: dict | None = None,
    spec_path: Path | None = None,
) -> dict:
    """Tier 2A [01:34] — a judge that shares the author's context is not a judge.

    Run `verify-app audit --json <repo>`; parse on process exit 0 or 4
    (audit exits 4 when gaps exist, JSON "exit":4 agreeing). Fail iff
    self_checked is non-empty or any stage/sdlc checked_by is
    agent/self, or a valid fresh verdict packet says "fail". Because
    the audit target is a skill (not a product repo), only the
    skill-relevant stages in _BLOCKING_2A_STAGES gate the tier:
    unchecked ("nothing") in-scope stages are a gap unless a valid
    fresh verdict packet passes; unchecked out-of-scope stages
    (run/commit/live/learn/align/...) are reported, never blocking.
    Else pass (code/human/separate_reviewer acceptable). Missing
    binary, timeout, other exits, or unparseable output =>
    unconfigured.
    """
    repo = Path(repo)
    if not verify_app_cmd:
        return {
            "tier": "2A",
            "status": "unconfigured",
            "evidence": {"exit": None},
            "detail": "verify-app command is empty",
        }
    cmd = [*verify_app_cmd, "audit", "--json", str(repo)]
    result = _run(cmd, AUDIT_TIMEOUT, repo if repo.is_dir() else None)
    code = result["exit"]
    evidence: dict = {
        "exit": code,
        "seconds": result.get("seconds"),
        "tail": result.get("tail", []),
    }
    if "error" in result:
        evidence["error"] = result["error"]
        return {
            "tier": "2A",
            "status": "unconfigured",
            "evidence": evidence,
            "detail": f"verify-app audit could not execute: {result['error']}",
        }
    if code not in (0, 4):
        return {
            "tier": "2A",
            "status": "unconfigured",
            "evidence": evidence,
            "detail": f"verify-app audit exited {code} (not parseable exit 0/4)",
        }
    data = _parse_json_output(result.get("stdout", ""))
    if data is None:
        return {
            "tier": "2A",
            "status": "unconfigured",
            "evidence": evidence,
            "detail": "verify-app audit output unparseable",
        }

    self_checked_raw = data.get("self_checked")
    self_checked = (
        [str(s) for s in self_checked_raw if isinstance(s, (str, int))]
        if isinstance(self_checked_raw, list)
        else []
    )
    entries = _iter_audit_entries(data)
    checked_by: dict[str, str] = {}
    self_stages_all: list[str] = []
    nothing_stages_all: list[str] = []
    for name, entry in entries:
        value = entry.get("checked_by")
        if not isinstance(value, str):
            continue
        if name not in checked_by:
            checked_by[name] = value
        if value in _SELF_CHECKED_BY:
            self_stages_all.append(name)
        elif value == "nothing":
            nothing_stages_all.append(name)
    self_stages = list(dict.fromkeys(self_stages_all))
    nothing_stages = list(dict.fromkeys(nothing_stages_all))

    nothing_in_scope = [s for s in nothing_stages if s in _BLOCKING_2A_STAGES]
    nothing_out_scope = [s for s in nothing_stages if s not in _BLOCKING_2A_STAGES]
    packet = fresh_packet_assessment(
        fresh_verdict, builder_session=builder_session, spec_path=spec_path
    )

    evidence.update(
        {
            "self_checked": self_checked,
            "checked_by": checked_by,
            "self_checked_stages": self_stages,
            "nothing_stages": nothing_stages,
            "nothing_in_scope": nothing_in_scope,
            "nothing_out_of_scope": nothing_out_scope,
            "blocking_stages": sorted(_BLOCKING_2A_STAGES),
            "fresh_packet": packet,
            "json_exit": data.get("exit"),
        }
    )

    fail_names = list(dict.fromkeys([*self_checked, *self_stages]))
    if fail_names:
        return {
            "tier": "2A",
            "status": "fail",
            "evidence": evidence,
            "detail": f"self-checked stages (checked_by agent/self): {', '.join(fail_names)}",
        }
    if packet["valid"] and packet["verdict"] == "fail":
        return {
            "tier": "2A",
            "status": "fail",
            "evidence": evidence,
            "detail": f"fresh judge verdict fail (checker {packet['checker_session']!r}): {packet['reason']}",
        }
    packet_passed = packet["valid"] and packet["verdict"] == "pass"
    if nothing_in_scope and not packet_passed:
        detail = f"unchecked in-scope stages (checked_by=nothing): {', '.join(nothing_in_scope)}"
        if packet["present"]:
            detail += f"; fresh packet untrusted: {packet['reason']}"
        if nothing_out_scope:
            detail += f"; out-of-scope unchecked (non-blocking for a skill): {', '.join(nothing_out_scope)}"
        return {"tier": "2A", "status": "gap", "evidence": evidence, "detail": detail}
    detail = "no self-checked or unchecked in-scope stages"
    if packet_passed:
        detail += f"; fresh packet verdict pass (checker {packet['checker_session']!r})"
    if nothing_out_scope:
        detail += f"; out-of-scope unchecked (non-blocking for a skill): {', '.join(nothing_out_scope)}"
    return {"tier": "2A", "status": "pass", "evidence": evidence, "detail": detail}


def check_packet(spec_path: Path, builder_session: str) -> dict:
    """Stamp a spec packet [01:34]: path, sha256 of its bytes, builder session.

    A fresh checker later validates against `builder_session` via
    `validate_fresh`; the hash pins exactly which spec was built from.
    """
    spec_path = Path(spec_path)
    digest = hashlib.sha256(spec_path.read_bytes()).hexdigest()
    return {"spec": str(spec_path), "sha256": digest, "builder_session": builder_session}


def validate_fresh(builder_session, checker_session) -> bool:
    """True only when checker is present and distinct from builder [01:34]."""
    if checker_session is None:
        return False
    if isinstance(checker_session, str) and not checker_session.strip():
        return False
    if not checker_session:
        return False
    return builder_session != checker_session
