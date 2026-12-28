#!/usr/bin/env python3
"""skill_fix.py — audit a SKILL.md against the three Dec 9 reel ideas, apply decided fixes.

Pass 1 (tag/scriptify): tag_steps evaluate (tags, [D] script resolution) plus semantic
candidates — [P] steps worded as scriptable imperatives overlapping an unreferenced
bundled script — and the list of bundled scripts the skill never names.
Pass 2 (verify for real): runs the skill's own gates — tag check and bundled-script
self-tests/smoke (`bash -n` / `node --check` for non-Python) — and records a stamped
report. mode_cite is deliberately not run: it gates artifacts, not SKILL.md files.
Pass 3 (prune/hookify, read-only in MVP): stale path/principle/script references and
duplicate long list lines across audited files (hook candidates).

`apply` inserts/replaces [D]/[P]/[H] tags from a decisions.json written by an agent or
the operator. The script never decides tags or prunes itself.

State: audit/apply maintain a per-skill ledger `.skill-fix-state.json` beside the
SKILL.md (state-compactor protocol: facts superseded in place by key, open tasks
derived from the latest audit, rounds capped). `--no-state` opts out. `state`
prints the compact handover rendered from the ledger — never from chat history.

Usage:
    skill_fix.py audit <SKILL.md>... [--strict] [--strict-tiers] [--json] [--no-verify] [--no-state] [--no-trace]
    skill_fix.py apply <SKILL.md> --decisions <json> [--write] [--checker-session <id>] [--no-state]
    skill_fix.py state <SKILL.md> [--json]
    skill_fix.py --self-test

Exit codes: 0 = ok (audit: tag check passed; --strict-tiers also fails on any
fail|gap tier), 1 = tag check failed / unreadable skill error / apply aborted,
2 = usage error.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import difflib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
_kem_scripts = Path(__file__).resolve().parents[2] / "kem-mode" / "scripts"
if _kem_scripts.is_dir():
    sys.path.insert(0, str(_kem_scripts))
import skill_fix_hooks
import skill_fix_trace
import skill_fix_verify
import tag_steps as ts

SCRIPT_SUFFIXES = (".py", ".sh", ".js", ".mjs", ".rs")
SCRIPTABLE_VERBS = re.compile(
    r"\b(run|execute|generate|create|build|check|test|partition|split|compute|"
    r"calculate|fetch|download|convert|render|compile|lint|format|scan|audit|"
    r"verify|stamp|apply|invoke|extract|index|search)\b",
    re.IGNORECASE,
)
PRINCIPLE_REF_RE = re.compile(r"principles/([a-z0-9][a-z0-9\-]*)\.md")
ABS_REF_RE = re.compile(r"~/src/my-agent-skills/[^\s`'\"()\[\],;<>]+")
LIST_MARKER_RE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)(.*)$")
EXISTING_TAG_RE = re.compile(r"^\[(?:D|P|H)\]\s*")
STATE_FILENAME = ".skill-fix-state.json"
STATE_ROUNDS_KEEP = 20
STATE_HANDOVER_CAP = 8000
TIER_KEYS = ("1B", "1A", "2B", "2A", "3B", "3A")


def bundled_scripts(base: Path) -> list[Path]:
    found: list[Path] = []
    for sub in ("scripts", "bin"):
        d = base / sub
        if d.is_dir():
            found += sorted(p for p in d.iterdir() if p.is_file() and p.suffix in SCRIPT_SUFFIXES)
    return found


def visible_lines(text: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    in_frontmatter = False
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if lineno == 1 and stripped == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if stripped in ("---", "..."):
                in_frontmatter = False
            continue
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append((lineno, line))
    return out


def stem_words(path: Path) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", path.stem.lower()) if len(w) >= 4}


def pass1_candidates(steps: list[dict], unreferenced: list[Path]) -> list[dict]:
    candidates: list[dict] = []
    if not unreferenced:
        return candidates
    for step in steps:
        if step["tag"] != "P":
            continue
        text = step["text"]
        if not SCRIPTABLE_VERBS.search(text):
            continue
        words = {w for w in re.split(r"[^a-z0-9]+", text.lower()) if len(w) >= 4}
        for script in unreferenced:
            overlap = words & stem_words(script)
            if overlap:
                candidates.append(
                    {
                        "line": step["line"],
                        "text": text,
                        "suggested_tag": "D",
                        "script": script.name,
                        "overlap": sorted(overlap),
                    }
                )
                break
    return candidates


def stale_refs(text: str, base: Path) -> list[dict]:
    principles_dir = Path(__file__).resolve().parents[2] / "kem-mode" / "principles"
    home = Path.home()
    found: list[dict] = []
    for lineno, line in visible_lines(text):
        for tok in ts.script_tokens(line):
            if "*" in tok or "?" in tok:
                continue
            if "/" in tok and not ts.resolves_anywhere(tok, base):
                found.append({"line": lineno, "ref": tok, "kind": "script-token"})
        for slug in PRINCIPLE_REF_RE.findall(line):
            if not (principles_dir / f"{slug}.md").is_file():
                found.append({"line": lineno, "ref": f"principles/{slug}.md", "kind": "principle-slug"})
        for raw in ABS_REF_RE.findall(line):
            ref = raw.rstrip(".")
            if not (home / "src" / "my-agent-skills" / ref.split("my-agent-skills/", 1)[1]).exists():
                found.append({"line": lineno, "ref": ref, "kind": "abs-path"})
    return found


def run_check(cmd: list[str], timeout: int, cwd: Path) -> dict:
    start = time.monotonic()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-2:]
        return {"exit": proc.returncode, "seconds": round(time.monotonic() - start, 2), "tail": tail}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"exit": -1, "seconds": round(time.monotonic() - start, 2), "tail": [str(exc)[:160]]}


def pass2_verify(path: Path, base: Path, tag_errors: list[str], scripts: list[Path]) -> list[dict]:
    checks: list[dict] = [
        {"name": "tag_steps", "ok": not tag_errors, "detail": f"{len(tag_errors)} error(s)"}
    ]
    for script in scripts:
        rel = script.relative_to(base).as_posix()
        if script.suffix == ".py":
            source = script.read_text(errors="ignore")[:200_000]
            if "--self-test" in source or "self-test" in source:
                mode, cmd, timeout = "self-test", [sys.executable, str(script), "--self-test"], 60
            elif "argparse" in source or "--help" in source:
                mode, cmd, timeout = "help-smoke", [sys.executable, str(script), "--help"], 15
            else:
                checks.append({"name": rel, "mode": "skipped-no-entrypoint", "ok": None, "exit": None})
                continue
        elif script.suffix == ".sh":
            mode, cmd, timeout = "bash-n", ["bash", "-n", str(script)], 10
        elif script.suffix in (".js", ".mjs"):
            if not shutil.which("node"):
                checks.append({"name": rel, "mode": "skipped-no-node", "ok": None, "exit": None})
                continue
            mode, cmd, timeout = "node-check", ["node", "--check", str(script)], 15
        else:
            checks.append({"name": rel, "mode": "skipped-unsupported", "ok": None, "exit": None})
            continue
        r = run_check(cmd, timeout, base)
        checks.append({"name": rel, "mode": mode, "ok": r["exit"] == 0, **r})
    return checks


def _tier_result(tier: str, status: str, evidence: dict, detail: str) -> dict:
    return {"tier": tier, "status": status, "evidence": evidence, "detail": detail}


def resolve_kem_observe_cmd() -> list[str]:
    """Resolve the tier 1A kem-observe command.

    Order: SKILL_FIX_KEM_OBSERVE env override, then shutil.which("kem-observe"),
    then the repo-relative ../../kem-observe/_tools/kem_observe.py via sys.executable.
    """
    override = os.environ.get("SKILL_FIX_KEM_OBSERVE", "").strip()
    if override:
        if Path(override).is_file():
            return [override]
        parts = shlex.split(override)
        if parts:
            return parts
    found = shutil.which("kem-observe")
    if found:
        return [found]
    fallback = Path(__file__).resolve().parents[2] / "kem-observe" / "_tools" / "kem_observe.py"
    return [sys.executable, str(fallback)] if fallback.is_file() else []


def resolve_verify_app_cmd() -> list[str]:
    """Resolve the tier 2B/2A verify-app command.

    Order: SKILL_FIX_VERIFY_APP env override, then shutil.which("verify-app"),
    then the repo-relative ../../verification/scripts/verify.py via sys.executable.
    """
    override = os.environ.get("SKILL_FIX_VERIFY_APP", "").strip()
    if override:
        if Path(override).is_file():
            return [override]
        parts = shlex.split(override)
        if parts:
            return parts
    found = shutil.which("verify-app")
    if found:
        return [found]
    fallback = Path(__file__).resolve().parents[2] / "verification" / "scripts" / "verify.py"
    return [sys.executable, str(fallback)] if fallback.is_file() else []


def default_guard_root() -> Path:
    """Guard-hooks skill root: sibling ``guard-hooks`` under glitch-cat."""
    return Path(__file__).resolve().parent.parent.parent / "guard-hooks"


def resolve_hook_audit_cmd(guard_root: Path | None = None) -> list[str]:
    """Resolve the tier 3A hook_audit command.

    Order: SKILL_FIX_HOOK_AUDIT env override, then ``sys.executable`` plus
    ``<guard_root>/scripts/hook_audit.py`` (guard_root defaults to
    :func:`default_guard_root`). An env value naming a non-executable
    ``.py`` file runs via ``sys.executable`` so shims need no ``+x``.
    """
    override = os.environ.get("SKILL_FIX_HOOK_AUDIT", "").strip()
    if override:
        if Path(override).is_file():
            if override.endswith(".py") and not os.access(override, os.X_OK):
                return [sys.executable, override]
            return [override]
        parts = shlex.split(override)
        if parts:
            return parts
    root = Path(guard_root) if guard_root is not None else default_guard_root()
    fallback = root / "scripts" / "hook_audit.py"
    return [sys.executable, str(fallback)] if fallback.is_file() else []


def audit_file(
    path: Path,
    strict: bool,
    verify: bool,
    *,
    no_trace: bool = False,
    kem_observe_cmd: list[str] | None = None,
    session_id: str | None = None,
    since_iso: str | None = None,
    verify_app_cmd: list[str] | None = None,
    builder_session: str | None = None,
    guard_root: Path | None = None,
    hook_audit_cmd: list[str] | None = None,
    fresh_verdict_path: Path | None = None,
    tier_1a_override: dict | None = None,
    tier_3a_override: dict | None = None,
    git_top: Path | None = None,
    verify_run_cache: dict[Path, tuple[str, str, dict]] | None = None,
) -> dict:
    audit_since = since_iso or _days_ago_iso(7)
    text = path.read_text(encoding="utf-8")
    base = path.resolve().parent
    steps, errors = ts.evaluate(text, strict, base, str(path))
    scripts = bundled_scripts(base)
    referenced = [
        s for s in scripts
        if s.name in text or s.relative_to(base).as_posix() in text
    ]
    unreferenced = [s for s in scripts if s not in referenced]
    untagged = [
        {"line": s["line"], "text": s["text"]}
        for s in steps
        if s["tag"] is None and not ts.bracket_tags(s["text"])[1]
    ]
    stale = stale_refs(text, base)
    pass2_checks = pass2_verify(path, base, errors, scripts) if verify else []
    report = {
        "file": str(path),
        "strict": strict,
        "pass1": {
            "steps": len(steps),
            "tags": {t: sum(1 for s in steps if s["tag"] == t) for t in ("D", "P", "H")},
            "errors": errors,
            "untagged": untagged,
            "script_candidates": pass1_candidates(steps, unreferenced),
            "unreferenced_scripts": [s.relative_to(base).as_posix() for s in unreferenced],
        },
        "pass2": {"checks": pass2_checks},
        "pass3": {"stale_refs": stale},
        "_text_lines": text.splitlines(),
    }
    if no_trace:
        tier_1a = _tier_result("1A", "unconfigured", {}, "disabled by --no-trace")
    elif tier_1a_override is not None:
        tier_1a = tier_1a_override
    else:
        tier_1a = skill_fix_trace.trace_tier(
            since_iso=audit_since,
            session_id=session_id if session_id is not None else (os.environ.get("OPENCODE_SESSION_ID") or None),
            kem_observe_cmd=kem_observe_cmd if kem_observe_cmd is not None else resolve_kem_observe_cmd(),
        )
    resolved_verify_cmd = (
        verify_app_cmd if verify_app_cmd is not None else resolve_verify_app_cmd()
    )
    if builder_session is not None:
        resolved_builder = builder_session
    elif session_id is not None:
        resolved_builder = session_id
    else:
        resolved_builder = os.environ.get("OPENCODE_SESSION_ID") or ""
    report["check_packet"] = skill_fix_verify.check_packet(path, resolved_builder)
    verdict_path = (
        Path(fresh_verdict_path)
        if fresh_verdict_path is not None
        else base / skill_fix_verify.FRESH_VERDICT_FILENAME
    )
    fresh_verdict = skill_fix_verify.load_fresh_verdict(verdict_path) if verdict_path.is_file() else None
    tier_2b = skill_fix_verify.verify_tier(
        base=base,
        pass2_checks=pass2_checks,
        verify_app_cmd=resolved_verify_cmd,
        git_top=git_top,
        verify_run_cache=verify_run_cache,
    )
    tier_2a = skill_fix_verify.fresh_tier(
        repo=base,
        verify_app_cmd=resolved_verify_cmd,
        builder_session=resolved_builder,
        fresh_verdict=fresh_verdict,
        spec_path=path,
    )
    if tier_3a_override is not None:
        tier_3a = tier_3a_override
    else:
        effective_guard_root = Path(guard_root) if guard_root is not None else default_guard_root()
        resolved_hook_cmd = (
            hook_audit_cmd if hook_audit_cmd is not None else resolve_hook_audit_cmd(effective_guard_root)
        )
        tier_3a = skill_fix_hooks.hooks_tier(
            guard_root=effective_guard_root, hook_audit_cmd=resolved_hook_cmd
        )
    report["tiers"] = {
        "1B": _tier_result(
            "1B",
            "fail" if errors else "pass",
            {"steps": len(steps), "errors": len(errors), "untagged": len(untagged)},
            "tag errors present" if errors else "no tag errors",
        ),
        "1A": tier_1a,
        "2B": tier_2b,
        "2A": tier_2a,
        "3B": _tier_result(
            "3B",
            "fail" if stale else "pass",
            {"stale_refs": len(stale)},
            "stale refs present" if stale else "no stale refs",
        ),
        "3A": tier_3a,
    }
    return report


def _error_report(path: Path, exc: Exception) -> dict:
    return {
        "file": str(path),
        "exit": 1,
        "error": str(exc)[:300],
        "pass1": {"errors": []},
        "tiers": {},
        "_text_lines": [],
    }


def audit_batch(
    files,
    *,
    strict: bool = False,
    verify: bool = True,
    no_trace: bool = False,
    since_iso: str | None = None,
    guard_root: Path | None = None,
    fresh_verdict_path: Path | None = None,
    session_id: str | None = None,
    record_state: bool = True,
) -> list[dict]:
    paths = [Path(f) for f in files]
    if not paths:
        return []
    audit_since = since_iso or _days_ago_iso(7)
    effective_session_id = (
        session_id if session_id is not None else (os.environ.get("OPENCODE_SESSION_ID") or None)
    )
    verify_app_cmd = resolve_verify_app_cmd()
    effective_guard_root = Path(guard_root) if guard_root is not None else default_guard_root()
    hook_cmd = resolve_hook_audit_cmd(effective_guard_root)
    verdict_path = Path(fresh_verdict_path) if fresh_verdict_path is not None else None
    verify_run_cache: dict[Path, tuple[str, str, dict]] = {}
    git_top_cache: dict[Path, Path | None] = {}

    def _resolve_skill_git_top(skill_base: Path) -> Path | None:
        if skill_base in git_top_cache:
            return git_top_cache[skill_base]
        visited: list[Path] = []
        found: Path | None = None
        cur = skill_base
        while True:
            if cur in git_top_cache:
                found = git_top_cache[cur]
                break
            visited.append(cur)
            if (cur / ".git").exists():
                found = cur
                break
            if cur == cur.parent:
                break
            cur = cur.parent
        for d in visited:
            git_top_cache[d] = found
        return found

    results: list[dict | None] = [None] * len(paths)
    pending: list[tuple[int, Path, Path | None]] = []
    unique_pass_files: list[tuple[Path, Path]] = []
    seen_pass_files: set[Path] = set()

    for idx, path in enumerate(paths):
        try:
            skill_base = path.resolve().parent
            skill_git_top = _resolve_skill_git_top(skill_base)
            pf = skill_fix_verify._discover_pass_file(skill_base, git_top=skill_git_top)
            if pf is not None:
                pf_key = pf.resolve()
                if pf_key not in seen_pass_files:
                    seen_pass_files.add(pf_key)
                    run_cwd = (
                        pf_key.parent.parent
                        if pf_key.parent.name == ".verify" and pf_key.parent.parent.is_dir()
                        else skill_base
                    )
                    unique_pass_files.append((pf_key, run_cwd))
        except (OSError, ValueError, RuntimeError) as exc:
            results[idx] = _error_report(path, exc)
            continue
        pending.append((idx, path, skill_git_top))

    if pending:
        placeholder_1a = _tier_result("1A", "unconfigured", {}, "pending")
        placeholder_3a = _tier_result("3A", "unconfigured", {}, "pending")
        workers = min(12, max(4, len(pending) + 2))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            fut_1a = (
                None
                if no_trace
                else pool.submit(
                    skill_fix_trace.trace_tier,
                    since_iso=audit_since,
                    session_id=effective_session_id,
                    kem_observe_cmd=resolve_kem_observe_cmd(),
                )
            )
            fut_3a = pool.submit(
                skill_fix_hooks.hooks_tier,
                guard_root=effective_guard_root,
                hook_audit_cmd=hook_cmd,
            )
            pf_futs = {
                pf: pool.submit(skill_fix_verify._verify_run_source, pf, base, verify_app_cmd)
                for pf, base in unique_pass_files
            }
            for pf, fut in pf_futs.items():
                status, detail, ev = fut.result()
                with skill_fix_verify._VERIFY_CACHE_LOCK:
                    verify_run_cache[pf] = (status, detail, copy.deepcopy(ev))

            def _scan_one(item: tuple[int, Path, Path | None]) -> tuple[int, dict]:
                idx, item_path, item_git_top = item
                try:
                    rep = audit_file(
                        item_path,
                        strict,
                        verify=verify,
                        no_trace=no_trace,
                        session_id=effective_session_id,
                        since_iso=audit_since,
                        verify_app_cmd=verify_app_cmd,
                        guard_root=effective_guard_root,
                        hook_audit_cmd=hook_cmd,
                        fresh_verdict_path=verdict_path,
                        tier_1a_override=placeholder_1a,
                        tier_3a_override=placeholder_3a,
                        git_top=item_git_top,
                        verify_run_cache=verify_run_cache,
                    )
                except (OSError, ValueError, RuntimeError) as exc:
                    return idx, _error_report(item_path, exc)
                return idx, rep

            if len(pending) > 1:
                scanned = list(pool.map(_scan_one, pending))
            else:
                scanned = [_scan_one(item) for item in pending]

            tier_1a = (
                _tier_result("1A", "unconfigured", {}, "disabled by --no-trace")
                if fut_1a is None
                else fut_1a.result()
            )
            tier_3a = fut_3a.result()

        for idx, rep in scanned:
            if "error" not in rep and isinstance(rep.get("tiers"), dict):
                rep["tiers"]["1A"] = copy.deepcopy(tier_1a)
                rep["tiers"]["3A"] = copy.deepcopy(tier_3a)
            results[idx] = rep

    reports = [r for r in results if r is not None]
    if record_state:
        for rep in reports:
            if "error" in rep:
                continue
            rep_path = Path(rep["file"])
            sp = state_path(rep_path)
            state = load_state(sp, str(rep_path))
            record_audit(state, rep)
            save_state(sp, state)
        if len(reports) > 1:
            dups = duplicate_lines(reports)
            if dups:
                for rep in reports:
                    if "error" in rep:
                        continue
                    dup_path = Path(rep["file"])
                    dup_sp = state_path(dup_path)
                    dup_state = load_state(dup_sp, str(dup_path))
                    if record_duplicates(dup_state, dups, skill_path=str(dup_path)):
                        save_state(dup_sp, dup_state)
    return reports


def state_path(skill: Path) -> Path:
    return skill.resolve().parent / STATE_FILENAME


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _days_ago_iso(days: int = 7) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))


def load_state(sp: Path, skill_label: str) -> dict:
    if sp.is_file():
        try:
            data = json.loads(sp.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("version") == "1.0":
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {
        "version": "1.0",
        "skill": skill_label,
        "created_at": _now(),
        "updated_at": _now(),
        "next_round": 1,
        "rounds": [],
        "facts": {},
        "decisions": [],
        "tasks_open": [],
        "tasks_completed": [],
        "failure_log": [],
    }


def save_state(sp: Path, state: dict) -> None:
    state["updated_at"] = _now()
    sp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _packet_builder_session(state: dict) -> str:
    """Builder session from the ledger check_packet fact, else the env session."""
    facts = state.get("facts") if isinstance(state, dict) else None
    fact = facts.get("check_packet") if isinstance(facts, dict) else None
    packet = None
    if isinstance(fact, dict):
        packet = fact.get("value") if isinstance(fact.get("value"), dict) else fact
    if isinstance(packet, dict):
        builder = packet.get("builder_session")
        if isinstance(builder, str) and builder.strip():
            return builder
        if builder:
            return str(builder)
    return os.environ.get("OPENCODE_SESSION_ID") or ""


def _finding_tasks(report: dict) -> list[dict]:
    p1, p2, p3 = report["pass1"], report["pass2"], report["pass3"]
    tasks: list[dict] = []
    untagged_lines = {u["line"] for u in p1["untagged"]}
    for err in p1["errors"]:
        m = re.search(r":(\d+):", err)
        if m and int(m.group(1)) in untagged_lines and "has no [D]/[P]/[H] tag" in err:
            continue
        key = f"tag-error:{m.group(1) if m else '?'}"
        tasks.append({"key": key, "text": err[:160]})
    for u in p1["untagged"]:
        tasks.append({"key": f"untagged:{u['line']}", "text": f"line {u['line']} untagged: {u['text'][:80]}"})
    for c in p1["script_candidates"]:
        tasks.append({
            "key": f"candidate:{c['line']}:{c['script']}",
            "text": f"line {c['line']}: [P] -> [D] via {c['script']}",
        })
    for chk in p2["checks"]:
        if chk.get("ok") is False:
            tasks.append({
                "key": f"verify-fail:{chk['name']}",
                "text": f"{chk['name']} ({chk.get('mode', '')}) exit={chk.get('exit')}",
            })
    for ref in p3["stale_refs"]:
        tasks.append({
            "key": f"stale:{ref['line']}:{ref['ref']}",
            "text": f"line {ref['line']}: [{ref['kind']}] {ref['ref']}",
        })
    tiers = report.get("tiers") if isinstance(report.get("tiers"), dict) else {}
    tier_2a = tiers.get("2A") if isinstance(tiers.get("2A"), dict) else None
    if tier_2a is not None and tier_2a.get("status") == "fail":
        evidence = tier_2a.get("evidence") if isinstance(tier_2a.get("evidence"), dict) else {}
        stages: list[str] = []
        for field in ("self_checked_stages", "self_checked"):
            values = evidence.get(field)
            if isinstance(values, list):
                for value in values:
                    if isinstance(value, (str, int)) and str(value) and str(value) not in stages:
                        stages.append(str(value))
        if not stages and isinstance(evidence.get("checked_by"), dict):
            for name, value in evidence["checked_by"].items():
                if value in ("agent", "self") and str(name) not in stages:
                    stages.append(str(name))
        for stage in stages or ["unknown"]:
            tasks.append({
                "key": f"self-checked:{stage}",
                "text": f"tier 2A: stage {stage} is self-checked — needs a fresh-context reviewer",
            })
    return tasks


def record_audit(state: dict, report: dict) -> int:
    if not isinstance(report, dict) or "error" in report:
        return int(state.get("next_round", 1)) - 1
    rnd = int(state.get("next_round", 1))
    p1, p2, p3 = report["pass1"], report["pass2"], report["pass3"]
    verify_failing = sum(1 for c in p2["checks"] if c.get("ok") is False)
    facts = {
        "pass1.steps": p1["steps"],
        "pass1.errors": len(p1["errors"]),
        "pass1.untagged": len(p1["untagged"]),
        "pass1.candidates": len(p1["script_candidates"]),
        "pass2.failing": verify_failing if p2["checks"] else "not-run",
        "pass3.stale": len(p3["stale_refs"]),
        "scripts.unreferenced": sorted(p1["unreferenced_scripts"]),
    }
    for key, value in facts.items():
        state["facts"][key] = {"value": value, "round": rnd, "updated_at": _now()}
    packet = report.get("check_packet")
    if isinstance(packet, dict) and packet:
        state["facts"]["check_packet"] = {"value": packet, "round": rnd, "updated_at": _now()}
    tasks = _finding_tasks(report)
    new_keys = {t["key"] for t in tasks}
    for old in state.get("tasks_open", []):
        if old["key"] not in new_keys:
            state["tasks_completed"].append({**old, "completed_round": rnd, "completed_at": _now()})
    state["tasks_open"] = tasks
    fingerprint = hashlib.sha1(json.dumps(sorted(new_keys)).encode()).hexdigest()[:12]
    round_record = {
        "round": rnd,
        "ts": _now(),
        "trigger": "audit",
        "errors": len(p1["errors"]),
        "untagged": len(p1["untagged"]),
        "candidates": len(p1["script_candidates"]),
        "verify_failing": verify_failing if p2["checks"] else "not-run",
        "stale": len(p3["stale_refs"]),
        "fingerprint": fingerprint,
    }
    tiers = report.get("tiers") if isinstance(report.get("tiers"), dict) else {}
    tier_1a = tiers.get("1A") if isinstance(tiers.get("1A"), dict) else None
    trace_link = skill_fix_trace.round_trace_link(tier_1a) if tier_1a is not None else None
    if trace_link is not None:
        round_record["trace"] = trace_link
    state["rounds"].append(round_record)
    state["rounds"] = state["rounds"][-STATE_ROUNDS_KEEP:]
    state["next_round"] = rnd + 1
    return rnd


def record_apply(
    state: dict,
    clean_tags: dict[int, str],
    ok: bool,
    detail: str = "",
    *,
    prune_lines: list[int] | tuple[int, ...] = (),
    hook_candidate_ids: list[str] | tuple[str, ...] = (),
) -> None:
    rnd = int(state.get("next_round", 1)) - 1
    if not ok:
        state["failure_log"].append({"ts": _now(), "event": "apply-aborted", "detail": detail[:200]})
        return
    for lineno, tag in sorted(clean_tags.items()):
        state["decisions"].append({"line": lineno, "tag": tag, "round": rnd, "ts": _now()})
        key = f"untagged:{lineno}"
        remaining = []
        for task in state.get("tasks_open", []):
            if task["key"] == key:
                state["tasks_completed"].append({**task, "completed_round": rnd, "completed_at": _now()})
            else:
                remaining.append(task)
        state["tasks_open"] = remaining
    for candidate_id in hook_candidate_ids:
        state["decisions"].append({"kind": "hook_candidate", "id": candidate_id, "round": rnd})
    if prune_lines or hook_candidate_ids:
        value = (
            f"round {rnd}: {len(clean_tags)} tag(s) applied, "
            f"{len(prune_lines)} prune(s), {len(hook_candidate_ids)} hook candidate(s)"
        )
    else:
        value = f"round {rnd}: {len(clean_tags)} tag(s) applied"
    state["facts"]["last_apply"] = {
        "value": value,
        "round": rnd,
        "updated_at": _now(),
    }


def render_handover(state: dict, sp: Path) -> str:
    lines = [
        f"# skill-fix state — {state.get('skill', '?')}",
        "",
        "## Facts (current; superseded in place by key)",
    ]
    facts = state.get("facts", {})
    if facts:
        for key in sorted(facts):
            f = facts[key]
            lines.append(f"- `{key}`: {json.dumps(f.get('value'))} (round {f.get('round')})")
    else:
        lines.append("- none recorded yet")
    lines += ["", "## Decisions recorded (latest 10)"]
    decisions = state.get("decisions", [])[-10:]
    if decisions:
        for d in decisions:
            lines.append(f"- line {d['line']} -> [{d['tag']}] (round {d.get('round')})")
    else:
        lines.append("- none")
    lines += ["", f"## Open tasks ({len(state.get('tasks_open', []))})"]
    for t in state.get("tasks_open", []):
        lines.append(f"- [{t['key']}] {t['text']}")
    if not state.get("tasks_open"):
        lines.append("- none")
    completed = state.get("tasks_completed", [])
    lines += ["", f"## Completed ({len(completed)} total, latest 5)"]
    for t in completed[-5:]:
        lines.append(f"- [{t['key']}] {t['text']} (round {t.get('completed_round')})")
    if not completed:
        lines.append("- none")
    failures = state.get("failure_log", [])[-3:]
    if failures:
        lines += ["", "## Failure log (latest 3)"]
        for f in failures:
            lines.append(f"- {f.get('ts')} {f.get('event')}: {f.get('detail')}")
    last_round = state.get("rounds", [])[-1]["round"] if state.get("rounds") else 0
    lines += ["", "## Next Move"]
    if state.get("tasks_open"):
        first = state["tasks_open"][0]
        lines.append(f"Resolve first open task: [{first['key']}] {first['text']}")
    elif state.get("rounds"):
        lines.append(f"No open findings as of round {last_round} — re-audit after edits.")
    else:
        lines.append("Run `skill_fix.py audit` to create the first round.")
    text = "\n".join(lines)
    if len(text) > STATE_HANDOVER_CAP:
        text = text[:STATE_HANDOVER_CAP] + f"\n[handover truncated: showing {STATE_HANDOVER_CAP} of {len(text)} chars — full state at {sp}]"
    return text


def duplicate_lines(reports: list[dict]) -> list[dict]:
    seen: dict[str, list[dict]] = {}
    for rep in reports:
        if not isinstance(rep, dict) or "error" in rep:
            continue
        for fallback_lineno, item in enumerate(rep.get("_text_lines", []), start=1):
            if isinstance(item, (tuple, list)) and len(item) == 2:
                lineno, line = item
            else:
                lineno, line = fallback_lineno, item
            if not isinstance(line, str) or not ts.LIST_ITEM_RE.match(line):
                continue
            norm = skill_fix_hooks.normalize_line(line)
            if len(norm) < 40:
                continue
            seen.setdefault(norm, []).append({"file": rep["file"], "line": lineno})
    return [
        {"id": skill_fix_hooks.candidate_id(norm), "text": norm[:160], "sites": sites}
        for norm, sites in sorted(seen.items())
        if len({s["file"] for s in sites}) >= 2
    ]


def _same_file(a: object, b: object) -> bool:
    if a == b:
        return True
    try:
        return Path(str(a)).resolve() == Path(str(b)).resolve()
    except (OSError, RuntimeError):
        return False


def record_duplicates(state: dict, dups: list[dict], skill_path: object = None) -> int:
    """Append ``dup:<id>`` open tasks to one skill ledger (or a {file: ledger} map).

    When the ledger's skill (or *skill_path*) is known to participate in a
    duplicate group, only groups involving it are recorded; with no known
    participating file the caller is taken to have pre-filtered *dups*.
    Existing ``dup:<id>`` open tasks are not duplicated. Returns the
    number of tasks added.
    """
    if not isinstance(state, dict):
        return 0
    if "tasks_open" not in state and state and all(
        isinstance(v, dict) and "tasks_open" in v for v in state.values()
    ):
        return sum(record_duplicates(v, dups, skill_path=k) for k, v in state.items())
    state.setdefault("tasks_open", [])
    if not isinstance(state.get("tasks_open"), list):
        state["tasks_open"] = []
    if isinstance(dups, dict):
        dups = [dups]
    dups = [d for d in (dups or []) if isinstance(d, dict)]
    target = skill_path if skill_path is not None else state.get("skill")
    involved_anywhere = bool(target) and any(
        _same_file(site.get("file"), target)
        for dup in dups
        for site in (dup.get("sites") or [])
        if isinstance(site, dict)
    )
    strict = skill_path is not None or involved_anywhere
    added = 0
    for dup in dups:
        dup_id = dup.get("id")
        if not dup_id and isinstance(dup.get("text"), str) and dup.get("text"):
            dup_id = skill_fix_hooks.candidate_id(dup["text"])
        if not dup_id:
            continue
        sites = [s for s in (dup.get("sites") or []) if isinstance(s, dict)]
        if strict and target:
            if not any(_same_file(site.get("file"), target) for site in sites):
                continue
        key = f"dup:{dup_id}"
        if any(isinstance(t, dict) and t.get("key") == key for t in state["tasks_open"]):
            continue
        text = str(dup.get("text", ""))[:80]
        files = sorted({str(s.get("file", "")) for s in sites if s.get("file")})
        detail = f"duplicate line [{dup_id}] across {len(files)} file(s): {text}"
        state["tasks_open"].append({"key": key, "text": detail})
        added += 1
    return added


def print_summary(reports: list[dict], dups: list[dict]) -> None:
    for rep in reports:
        if not isinstance(rep, dict) or "error" in rep:
            target = rep.get("file", "?") if isinstance(rep, dict) else "?"
            err = rep.get("error", "invalid report") if isinstance(rep, dict) else "invalid report"
            print(f"skill_fix: ERROR {target} — {err}")
            continue
        p1, p2, p3 = rep["pass1"], rep["pass2"], rep["pass3"]
        verdict = "OK" if not p1["errors"] else "FAIL"
        print(f"skill_fix: {verdict} {rep['file']}")
        print(
            f"  pass1: {p1['steps']} step(s) {p1['tags']}, {len(p1['errors'])} error(s), "
            f"{len(p1['untagged'])} untagged, {len(p1['script_candidates'])} script candidate(s), "
            f"{len(p1['unreferenced_scripts'])} unreferenced script(s)"
        )
        for err in p1["errors"]:
            print(f"    ! {err}")
        for cand in p1["script_candidates"]:
            print(f"    ? line {cand['line']}: [P] -> [D] via {cand['script']} (overlap {cand['overlap']})")
        bad = [c for c in p2["checks"] if c.get("ok") is False]
        skipped = [c for c in p2["checks"] if c.get("ok") is None]
        print(f"  pass2: {len(p2['checks'])} check(s), {len(bad)} failing, {len(skipped)} skipped")
        for c in bad:
            print(f"    ! {c['name']} ({c.get('mode', '')}) exit={c.get('exit')} {(c.get('tail') or [''])[0][:120]}")
        print(f"  pass3: {len(p3['stale_refs'])} stale ref(s)")
        for ref in p3["stale_refs"]:
            print(f"    ? line {ref['line']}: [{ref['kind']}] {ref['ref']}")
        tiers = rep.get("tiers") if isinstance(rep.get("tiers"), dict) else {}
        for tier_key in TIER_KEYS:
            tier = tiers.get(tier_key)
            if isinstance(tier, dict):
                print(f"  tier {tier_key}: {tier.get('status', '?')} — {tier.get('detail', '')}")
    if dups:
        print(f"skill_fix: {len(dups)} duplicate line group(s) across files (hook candidates):")
        for d in dups:
            sites = ", ".join(f"{s['file'].split('/')[-2]}:{s['line']}" for s in d["sites"])
            dup_id = f"dup:{d['id']} " if d.get("id") else ""
            print(f"  ? {dup_id}{d['text'][:100]}  [{sites}]")


def _kind_present(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, (dict, list)):
        return len(value) > 0
    return True


def _prune_plan(prune_raw: object) -> tuple[object, set[int]]:
    """Translate the pinned prune mapping to ``validate_prune`` input.

    Returns ``(prune_for_validate, prune_line_numbers)``. The pinned shape
    ``{"<line>": {"expect": ..., "action": "delete"}}`` becomes an
    ``entries`` list with int lines; the ``entries``/single-entry/list
    shapes ``validate_prune`` already understands pass through unchanged.
    Unparseable lines are forwarded as-is so ``validate_prune`` reports
    them rather than this translator inventing a second error dialect.
    """
    lines: set[int] = set()

    def collect(entries: object) -> None:
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, dict):
                    lineno = entry.get("line")
                    if isinstance(lineno, int) and not isinstance(lineno, bool):
                        lines.add(lineno)

    if isinstance(prune_raw, list):
        collect(prune_raw)
        return prune_raw, lines
    if not isinstance(prune_raw, dict):
        return prune_raw, lines
    for key in ("entries", "prune", "items", "deletes"):
        if key in prune_raw:
            value = prune_raw[key]
            if isinstance(value, list):
                collect(value)
            elif isinstance(value, dict):
                collect(
                    [
                        {**entry, "line": raw} if isinstance(entry, dict) else entry
                        for raw, entry in value.items()
                    ]
                )
            return prune_raw, lines
    if "line" in prune_raw or "expect" in prune_raw or "action" in prune_raw:
        collect([prune_raw])
        return prune_raw, lines
    entries: list[object] = []
    for raw_line, entry in prune_raw.items():
        try:
            parsed = int(raw_line)
        except (TypeError, ValueError):
            parsed_line: object = raw_line
        else:
            parsed_line = parsed
            if not isinstance(raw_line, bool):
                lines.add(parsed)
        if isinstance(entry, dict):
            merged = dict(entry)
            merged["line"] = parsed_line
            entries.append(merged)
        else:
            entries.append(entry)
    return {"entries": entries}, lines


def _validate_hook_candidates(text: str, candidates: dict) -> list[str]:
    """Recompute-check hook candidates against visible list lines."""
    errors: list[str] = []
    norms = [
        skill_fix_hooks.normalize_line(line)
        for _, line in visible_lines(text)
        if ts.LIST_ITEM_RE.match(line)
    ]
    for cand_id, prefix in candidates.items():
        if not isinstance(cand_id, str) or not cand_id:
            errors.append(f"hook_candidate {cand_id!r}: id must be a non-empty string")
            continue
        if not isinstance(prefix, str) or len(prefix) < 20:
            errors.append(f"hook_candidate {cand_id!r}: prefix must be at least 20 chars")
            continue
        norm_prefix = skill_fix_hooks.normalize_line(prefix)
        ok = any(
            skill_fix_hooks.candidate_id(norm) == cand_id
            and (norm.startswith(prefix) or norm.startswith(norm_prefix))
            for norm in norms
        )
        if not ok:
            errors.append(
                f"hook_candidate {cand_id!r}: no visible list line matches id and prefix"
            )
    return errors


def apply_decisions(
    path: Path,
    decisions: dict,
    write: bool,
    record_state: bool = True,
    checker_session: str | None = None,
) -> int:
    decisions_dict = decisions if isinstance(decisions, dict) else {}
    checker_present = checker_session is not None or "checker_session" in decisions_dict
    checker = checker_session if checker_session is not None else decisions_dict.get("checker_session")
    if checker_present:
        sp_gate = state_path(path)
        builder = _packet_builder_session(load_state(sp_gate, str(path)))
        if not skill_fix_verify.validate_fresh(builder, checker):
            detail = (
                f"checker_session is not fresh vs builder_session "
                f"(builder={builder!r}, checker={checker!r})"
            )
            print(
                "skill_fix: apply aborted — checker_session must differ from the builder session",
                file=sys.stderr,
            )
            if record_state:
                state = load_state(sp_gate, str(path))
                record_apply(state, {}, False, detail)
                save_state(sp_gate, state)
            return 1
    if not isinstance(decisions, dict):
        print(
            "skill_fix: error: decisions.json needs a non-empty "
            "\"tags\", \"prune\", or \"hook_candidates\" object",
            file=sys.stderr,
        )
        return 2
    tags_raw = decisions.get("tags")
    prune_raw = decisions.get("prune")
    candidates_raw = decisions.get("hook_candidates")
    has_tags = _kind_present(tags_raw)
    has_prune = _kind_present(prune_raw)
    has_candidates = _kind_present(candidates_raw)
    if not (has_tags or has_prune or has_candidates):
        print(
            "skill_fix: error: decisions.json needs a non-empty "
            "\"tags\", \"prune\", or \"hook_candidates\" object",
            file=sys.stderr,
        )
        return 2

    def log_abort(detail: str) -> None:
        if record_state:
            sp = state_path(path)
            state = load_state(sp, str(path))
            record_apply(state, {}, False, detail)
            save_state(sp, state)

    clean: dict[int, str] = {}
    if has_tags:
        if not isinstance(tags_raw, dict):
            print("skill_fix: error: \"tags\" must be an object mapping line to tag", file=sys.stderr)
            return 2
        for raw_line, tag in tags_raw.items():
            try:
                lineno = int(raw_line)
            except (TypeError, ValueError):
                print(f"skill_fix: error: bad line key {raw_line!r}", file=sys.stderr)
                return 2
            if tag not in ts.VALID_TAGS:
                print(f"skill_fix: error: bad tag {tag!r} at line {lineno}", file=sys.stderr)
                return 2
            clean[lineno] = tag
    prune_for_validate, prune_lines = _prune_plan(prune_raw) if has_prune else (None, set())
    prune_sorted = sorted(prune_lines)
    if has_candidates and not isinstance(candidates_raw, dict):
        print(
            "skill_fix: error: \"hook_candidates\" must be an object mapping id to prefix",
            file=sys.stderr,
        )
        return 2
    candidate_ids = list(candidates_raw) if isinstance(candidates_raw, dict) else []
    overlap = sorted(set(clean) & prune_lines)
    if overlap:
        detail = f"line {overlap[0]} targeted by both tags and prune (ambiguous)"
        print(f"skill_fix: apply aborted — {detail}", file=sys.stderr)
        log_abort(detail)
        return 1
    text = path.read_text(encoding="utf-8")
    base = path.resolve().parent
    lines = text.splitlines()
    visible = {i for i, _ in visible_lines(text)}
    _, before_errors = ts.evaluate(text, False, base, str(path))
    tagged_lines = list(lines)
    if has_tags:
        for lineno, tag in sorted(clean.items()):
            if lineno < 1 or lineno > len(lines) or lineno not in visible:
                print(f"skill_fix: error: line {lineno} is not an editable line", file=sys.stderr)
                return 2
            m = LIST_MARKER_RE.match(lines[lineno - 1])
            if not m:
                print(f"skill_fix: error: line {lineno} is not a list item", file=sys.stderr)
                return 2
            rest = EXISTING_TAG_RE.sub("", m.group(2))
            tagged_lines[lineno - 1] = f"{m.group(1)}[{tag}] {rest}"
        tagged_text = "\n".join(tagged_lines) + ("\n" if text.endswith("\n") else "")
        _, tagged_errors = ts.evaluate(tagged_text, False, base, str(path))
        touched = [
            e for e in tagged_errors
            if any(f":{n}:" in e for n in clean)
        ]
        if touched or len(tagged_errors) > len(before_errors):
            print("skill_fix: apply aborted — validation errors on edited lines:", file=sys.stderr)
            for e in touched or tagged_errors:
                print(f"  {e}", file=sys.stderr)
            if record_state:
                sp = state_path(path)
                state = load_state(sp, str(path))
                record_apply(state, clean, False, "; ".join((touched or tagged_errors)[:2]))
                save_state(sp, state)
            return 1
    if has_prune:
        prune_errors = skill_fix_hooks.validate_prune(lines, prune_for_validate)
        if prune_errors:
            print("skill_fix: apply aborted — prune validation failed:", file=sys.stderr)
            for e in prune_errors:
                print(f"  {e}", file=sys.stderr)
            log_abort("; ".join(prune_errors[:2]))
            return 1
    if has_candidates:
        candidate_errors = _validate_hook_candidates(text, candidates_raw)
        if candidate_errors:
            print("skill_fix: apply aborted — hook candidate validation failed:", file=sys.stderr)
            for e in candidate_errors:
                print(f"  {e}", file=sys.stderr)
            log_abort("; ".join(candidate_errors[:2]))
            return 1
    final_lines = list(tagged_lines)
    for lineno in sorted(prune_lines, reverse=True):
        del final_lines[lineno - 1]
    final_text = "\n".join(final_lines) + ("\n" if text.endswith("\n") else "")
    _, after_errors = ts.evaluate(final_text, False, base, str(path))
    mapped_tag_lines = {n - sum(1 for p in prune_lines if p < n) for n in clean}
    touched_final = [
        e for e in after_errors
        if any(f":{n}:" in e for n in mapped_tag_lines)
    ]
    if touched_final or len(after_errors) > len(before_errors):
        print("skill_fix: apply aborted — validation errors on edited lines:", file=sys.stderr)
        for e in touched_final or after_errors:
            print(f"  {e}", file=sys.stderr)
        log_abort("; ".join((touched_final or after_errors)[:2]))
        return 1
    diff = difflib.unified_diff(lines, final_lines, fromfile=str(path), tofile=str(path), lineterm="")
    parts: list[str] = []
    if has_tags:
        parts.append(f"{len(clean)} tag(s)")
    if has_prune:
        parts.append(f"{len(prune_sorted)} prune(s)")
    if has_candidates:
        parts.append(f"{len(candidate_ids)} hook candidate(s)")
    if write:
        if has_tags or has_prune:
            path.write_text(final_text, encoding="utf-8")
        if has_tags or has_prune or has_candidates:
            if has_prune or has_candidates:
                print(f"skill_fix: applied {', '.join(parts)} — {path}")
            else:
                print(f"skill_fix: applied {len(clean)} tag(s) — {path}")
        if record_state:
            sp = state_path(path)
            state = load_state(sp, str(path))
            record_apply(
                state,
                clean,
                True,
                prune_lines=prune_sorted,
                hook_candidate_ids=candidate_ids,
            )
            save_state(sp, state)
    else:
        print("\n".join(diff))
        if has_prune or has_candidates:
            print(f"skill_fix: dry-run — {', '.join(parts)} would apply (pass --write) — {path}")
        else:
            print(f"skill_fix: dry-run — {len(clean)} tag(s) would apply (pass --write) — {path}")
    return 0


def self_test() -> int:
    failures = 0
    total = 0

    def record(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures, total
        total += 1
        print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" — {detail}" if detail and not ok else ""))
        if not ok:
            failures += 1

    with tempfile.TemporaryDirectory(prefix="skill_fix_selftest_") as tmp:
        root = Path(tmp)
        (root / "scripts").mkdir()
        (root / "scripts" / "run_partition.py").write_text(
            '#!/usr/bin/env python3\n"""dummy partitioner"""\nimport sys\n'
            'if "--self-test" in sys.argv:\n    print("ok")\n    raise SystemExit(0)\n'
        )
        (root / "scripts" / "orphan.py").write_text(
            '#!/usr/bin/env python3\n"""dummy orphan"""\nimport argparse\nargparse.ArgumentParser().parse_args()\n'
        )
        (root / "scripts" / "other.py").write_text(
            '#!/usr/bin/env python3\n"""dummy referenced script"""\nprint("other")\n'
        )
        skill = root / "SKILL.md"
        skill.write_text(
            "---\nname: fixture\ndescription: fixture skill\n---\n\n"
            "# Fixture\n\n## Steps\n\n"
            "- [P] Run the partition tool to split the suite\n"
            "- Assess the result carefully\n"
            "- [D] Run `scripts/other.py` now\n\n"
            "## Notes\n\n"
            "- See `scripts/missing.py` for the old helper.\n"
            "- Refer to `principles/no-such-slug-xyz.md` for background.\n"
        )
        shim_dir = root / "shimbin"
        shim_dir.mkdir()
        verify_shim = shim_dir / "verify-app"
        verify_shim.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
            "if cmd == 'audit':\n"
            "    print(json.dumps({'stages': [{'stage': 'verify', 'checked_by': 'separate_reviewer'}],"
            " 'sdlc': {}, 'self_checked': [], 'exit': 0}))\n"
            "    raise SystemExit(0)\n"
            "if cmd == 'run':\n"
            "    print(json.dumps({'exit': 0}))\n"
            "    raise SystemExit(0)\n"
            "raise SystemExit(2)\n"
        )
        verify_shim.chmod(0o755)
        hook_shim = root / "hook_audit_shim.py"
        hook_shim.write_text(
            "#!/usr/bin/env python3\n"
            "import json\n"
            "print(json.dumps({'ok': True, 'conflicts': []}))\n"
        )
        report = audit_file(
            skill,
            strict=False,
            verify=True,
            no_trace=True,
            verify_app_cmd=[str(verify_shim)],
            builder_session="ses_builder_selftest",
            guard_root=root,
            hook_audit_cmd=[sys.executable, str(hook_shim)],
        )
        record("untagged-detected", len(report["pass1"]["untagged"]) == 1)
        cands = report["pass1"]["script_candidates"]
        record(
            "script-candidate-detected",
            len(cands) == 1 and cands[0]["script"] == "run_partition.py",
            str(cands),
        )
        record(
            "orphan-script-listed",
            "scripts/orphan.py" in report["pass1"]["unreferenced_scripts"],
        )
        stale = {(r["kind"], r["ref"]) for r in report["pass3"]["stale_refs"]}
        record(
            "stale-refs-detected",
            ("script-token", "scripts/missing.py") in stale
            and ("principle-slug", "principles/no-such-slug-xyz.md") in stale,
            str(stale),
        )
        checks = {c["name"]: c for c in report["pass2"]["checks"]}
        record(
            "verify-runs-self-test",
            checks.get("scripts/run_partition.py", {}).get("ok") is True,
            str(checks.get("scripts/run_partition.py")),
        )
        record(
            "tier-schema-present",
            set(report.get("tiers", {})) == set(TIER_KEYS)
            and all(
                set(t) == {"tier", "status", "evidence", "detail"} and t["tier"] == k
                for k, t in report["tiers"].items()
            ),
            str(report.get("tiers")),
        )
        record(
            "tier-statuses-derived",
            report["tiers"]["1A"]
            == {"tier": "1A", "status": "unconfigured", "evidence": {}, "detail": "disabled by --no-trace"}
            and report["tiers"]["1B"]["status"]
            == ("fail" if report["pass1"]["errors"] else "pass")
            and report["tiers"]["3B"]["status"]
            == ("fail" if report["pass3"]["stale_refs"] else "pass")
            and report["tiers"]["2A"]["status"] == "pass"
            and report["tiers"]["2B"]["status"]
            == (
                "fail"
                if any(c.get("ok") is False for c in report["pass2"]["checks"])
                else "pass"
            )
            and report["tiers"]["3A"]["status"] == "pass"
            and report["tiers"]["3A"]["evidence"].get("ok") is True
            and report["tiers"]["3A"]["evidence"].get("conflicts") == 0
            and report["tiers"]["3A"]["detail"] == "hook_audit: no conflicts",
            str(report.get("tiers")),
        )
        sp = state_path(skill)
        st = load_state(sp, str(skill))
        record_audit(st, report)
        save_state(sp, st)
        record(
            "state-records-open-task",
            any(t["key"] == "untagged:11" for t in st["tasks_open"])
            and not any(t["key"] == "tag-error:11" for t in st["tasks_open"]),
            str(st["tasks_open"]),
        )
        packet_fact = st["facts"].get("check_packet", {}).get("value", {})
        record(
            "check-packet-stamped-and-stored",
            report.get("check_packet", {}).get("builder_session") == "ses_builder_selftest"
            and len(report.get("check_packet", {}).get("sha256", "")) == 64
            and packet_fact.get("builder_session") == "ses_builder_selftest"
            and packet_fact.get("sha256") == report.get("check_packet", {}).get("sha256"),
            str({"report": report.get("check_packet"), "fact": packet_fact}),
        )
        fake_2a_report = {
            **report,
            "tiers": {
                **report["tiers"],
                "2A": {
                    "tier": "2A",
                    "status": "fail",
                    "evidence": {
                        "self_checked": ["build"],
                        "self_checked_stages": ["build"],
                    },
                    "detail": "self-checked stages (checked_by agent/self): build",
                },
            },
        }
        record(
            "self-checked-task-from-2a-fail",
            any(t["key"] == "self-checked:build" for t in _finding_tasks(fake_2a_report)),
            str(_finding_tasks(fake_2a_report)),
        )
        original = skill.read_text()
        rc = apply_decisions(
            skill,
            {"tags": {"11": "P"}, "checker_session": "ses_builder_selftest"},
            write=True,
        )
        record("checker-equal-builder-aborts", rc == 1 and skill.read_text() == original)
        decisions = root / "decisions.json"
        decisions.write_text(json.dumps({"tags": {"11": "P"}}))
        rc = apply_decisions(skill, json.loads(decisions.read_text()), write=False)
        record("dry-run-writes-nothing", rc == 0 and skill.read_text() == original)
        rc = apply_decisions(skill, json.loads(decisions.read_text()), write=True)
        _, errs = ts.evaluate(skill.read_text(), False, root, str(skill))
        record("apply-then-tagcheck-clean", rc == 0 and not errs, str(errs))
        st = load_state(sp, str(skill))
        record(
            "apply-completes-task",
            any(t["key"] == "untagged:11" for t in st["tasks_completed"])
            and not any(t["key"] == "untagged:11" for t in st["tasks_open"]),
            str(st["tasks_open"]),
        )
        before = skill.read_text()
        decisions.write_text(json.dumps({"tags": {"11": "D"}}))
        rc = apply_decisions(skill, json.loads(decisions.read_text()), write=True)
        record("bad-decision-aborts-unchanged", rc == 1 and skill.read_text() == before)
        st = load_state(sp, str(skill))
        record(
            "abort-logs-failure",
            any(e.get("event") == "apply-aborted" for e in st["failure_log"]),
            str(st["failure_log"]),
        )
        before_prune = skill.read_text()
        rc = apply_decisions(
            skill,
            {"prune": {"16": {"expect": "scripts/not-there.py", "action": "delete"}}},
            write=True,
        )
        record("prune-drift-aborts-unchanged", rc == 1 and skill.read_text() == before_prune)
        rc = apply_decisions(
            skill,
            {
                "tags": {"10": "P"},
                "prune": {"10": {"expect": "partition", "action": "delete"}},
            },
            write=True,
        )
        record("tags-prune-overlap-aborts", rc == 1 and skill.read_text() == before_prune)
        prune_decisions = {
            "prune": {
                "16": {"expect": "scripts/missing.py", "action": "delete"},
                "17": {"expect": "principles/no-such-slug-xyz.md", "action": "delete"},
            }
        }
        rc = apply_decisions(skill, prune_decisions, write=False)
        record("prune-dry-run-writes-nothing", rc == 0 and skill.read_text() == before_prune)
        rc = apply_decisions(skill, prune_decisions, write=True)
        pruned_text = skill.read_text()
        record(
            "prune-delete-applies",
            rc == 0
            and "scripts/missing.py" not in pruned_text
            and "principles/no-such-slug-xyz.md" not in pruned_text
            and "Run the partition tool" in pruned_text
            and len(pruned_text.splitlines()) == len(before_prune.splitlines()) - 2,
            pruned_text,
        )
        cand_norm = skill_fix_hooks.normalize_line("- [P] Run the partition tool to split the suite")
        cand_id = skill_fix_hooks.candidate_id(cand_norm)
        before_cand = skill.read_text()
        rc = apply_decisions(
            skill,
            {"hook_candidates": {cand_id: "run the partition tool"}},
            write=True,
        )
        st = load_state(sp, str(skill))
        cand_entries = [d for d in st["decisions"] if d.get("kind") == "hook_candidate"]
        record(
            "hook-candidate-records-ledger-only",
            rc == 0
            and skill.read_text() == before_cand
            and cand_entries
            and cand_entries[-1].get("id") == cand_id
            and set(cand_entries[-1]) == {"kind", "id", "round"},
            str(st["decisions"]),
        )
        rc = apply_decisions(
            skill,
            {"hook_candidates": {"000000000000": "run the partition tool"}},
            write=True,
        )
        st = load_state(sp, str(skill))
        record(
            "hook-candidate-invalid-aborts",
            rc == 1
            and skill.read_text() == before_cand
            and not any(d.get("id") == "000000000000" for d in st["decisions"]),
        )
        rc = apply_decisions(
            skill,
            {"hook_candidates": {cand_id: "run the"}},
            write=True,
        )
        record(
            "hook-candidate-short-prefix-aborts",
            rc == 1 and skill.read_text() == before_cand,
        )

    print(f"self-test: {total - failures}/{total} cases passed")
    return 0 if failures == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skill_fix.py",
        description="Audit a SKILL.md (tag/scriptify, verify-run, stale refs) and apply decided tag fixes.",
    )
    parser.add_argument("--self-test", action="store_true", help="run pass/fail cases in a tempdir")
    sub = parser.add_subparsers(dest="command")
    audit = sub.add_parser("audit", help="report pass1/pass2/pass3 findings for one or more skills")
    audit.add_argument("files", nargs="+", help="SKILL.md files to audit")
    audit.add_argument("--strict", action="store_true", help="treat every list item as a step (tag_steps --strict)")
    audit.add_argument("--strict-tiers", action="store_true", help="exit 1 when any tier is fail or gap (default: exit code is pass-1 only)")
    audit.add_argument("--json", action="store_true", help="print JSON report")
    audit.add_argument("--no-verify", action="store_true", help="skip pass-2 script execution")
    audit.add_argument("--no-state", action="store_true", help="do not update the .skill-fix-state.json ledger")
    audit.add_argument("--no-trace", action="store_true", help="skip tier 1A kem-observe trace check (reports 1A unconfigured)")
    audit.add_argument("--guard-root", default=None, help="guard-hooks skill root for tier 3A hook audit (default: sibling guard-hooks under glitch-cat)")
    audit.add_argument("--fresh-verdict", default=None, help="fresh-judge verdict JSON for tier 2A (default: .skill-fix-fresh.json beside each SKILL.md)")
    audit.add_argument("--since", default=None, help="ISO-8601 lower bound for tier 1A trace lookup (default: 7 days ago)")
    apply_p = sub.add_parser("apply", help="insert/replace tags from decisions.json (dry-run unless --write)")
    apply_p.add_argument("file", help="SKILL.md to edit")
    apply_p.add_argument("--decisions", required=True, help="JSON file: {\"tags\": {...}, \"prune\": {...}, \"hook_candidates\": {...}}")
    apply_p.add_argument("--write", action="store_true", help="actually write (default: print diff only)")
    apply_p.add_argument("--checker-session", default=None, help="fresh checker session id; must differ from the builder session stamped in check_packet at audit")
    apply_p.add_argument("--no-state", action="store_true", help="do not update the state ledger")
    state_p = sub.add_parser("state", help="print the compact handover from the skill's state ledger")
    state_p.add_argument("file", help="SKILL.md whose ledger to print")
    state_p.add_argument("--json", action="store_true", help="print the raw ledger JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.self_test:
        return self_test()
    if args.command == "audit":
        paths = [Path(raw) for raw in args.files]
        for path in paths:
            if not path.is_file():
                print(f"skill_fix: error: no such file: {path}", file=sys.stderr)
                return 2
        reports = audit_batch(
            paths,
            strict=args.strict,
            verify=not args.no_verify,
            no_trace=args.no_trace,
            since_iso=getattr(args, "since", None),
            guard_root=Path(args.guard_root) if getattr(args, "guard_root", None) else None,
            fresh_verdict_path=Path(args.fresh_verdict) if getattr(args, "fresh_verdict", None) else None,
            record_state=not args.no_state,
        )
        exit_code = 0
        for rep in reports:
            if "error" in rep or rep["pass1"]["errors"]:
                exit_code = 1
            if getattr(args, "strict_tiers", False):
                tiers = rep.get("tiers") if isinstance(rep.get("tiers"), dict) else {}
                if any(
                    isinstance(t, dict) and t.get("status") in ("fail", "gap")
                    for t in tiers.values()
                ):
                    exit_code = 1
        dups = duplicate_lines(reports) if len(reports) > 1 else []
        if args.json:
            clean = [
                {k: v for k, v in r.items() if not k.startswith("_")} for r in reports
            ]
            print(json.dumps({"reports": clean, "duplicate_lines": dups}, indent=2, sort_keys=True))
        else:
            print_summary(reports, dups)
        return exit_code
    if args.command == "apply":
        path = Path(args.file)
        dec = Path(args.decisions)
        if not path.is_file() or not dec.is_file():
            print("skill_fix: error: skill file and decisions file must exist", file=sys.stderr)
            return 2
        try:
            decisions = json.loads(dec.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"skill_fix: error: cannot read decisions ({exc})", file=sys.stderr)
            return 2
        return apply_decisions(
            path,
            decisions,
            write=args.write,
            record_state=not args.no_state,
            checker_session=getattr(args, "checker_session", None),
        )
    if args.command == "state":
        path = Path(args.file)
        sp = state_path(path)
        if not sp.is_file():
            print(f"skill_fix: error: no state ledger at {sp} (run audit first)", file=sys.stderr)
            return 2
        state = load_state(sp, str(path))
        if args.json:
            print(json.dumps(state, indent=2, sort_keys=True))
        else:
            print(render_handover(state, sp))
        return 0
    build_parser().print_usage(sys.stderr)
    print("skill_fix: error: a subcommand is required (try 'audit' or 'apply')", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
