#!/usr/bin/env python3
"""ICM routing, README/bundle drift, hook, and read-only comment census CLI.

`apply` stays `--dry-run` by default; `--write` installs missing mechanical
gates (starter AGENTS.md, pointer stubs, readme-check.json, .apiv/ gitignore,
comment ratchet baseline, guard-hooks pre-commit and git-sync pre-push). It
never deletes source comments, rewrites prose, or moves folders. For skills
repos, `audit` delegates 6-tier SKILL.md audits to `kem-skill-fix` over a
subprocess boundary with graceful `unconfigured` fallback.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
ASSETS_DIR = SKILL_DIR / "assets"
COMMENT_CENSUS = SKILL_DIR.parent / "kem-no-comments" / "scripts" / "comment_census.py"
SKILL_FIX = SKILL_DIR.parent / "kem-skill-fix" / "scripts" / "skill_fix.py"
SKILLS_REPO = SKILL_DIR.parent.parent
GUARD_ROOT = SKILL_DIR.parent / "guard-hooks"
GUARD_HOOK = GUARD_ROOT / "hooks" / "pre-commit"
GIT_SYNC = SKILLS_REPO / "orchestration" / "github-architect" / "scripts" / "git_sync.py"
IGNORE_DIRS = {".git", "archived", "bench", "surface", ".venv", "node_modules", "__pycache__"}
BASELINE_NAME = ".kem-no-comments-baseline.json"
SKILL_FIX_TIMEOUT_SECONDS = 300
HOOK_AUDIT_TIMEOUT_SECONDS = 15

sys.path.insert(0, str(SCRIPT_DIR))
import audit as repo_audit


def discover_skills(root: Path) -> List[Path]:
    """Return sorted SKILL.md files under root, excluding archived/vendored trees."""
    found: List[Path] = []
    for path in sorted(root.rglob("SKILL.md")):
        if any(part in IGNORE_DIRS for part in path.relative_to(root).parts):
            continue
        found.append(path)
    return found


def detect_repo_kind(root: Path) -> str:
    """Classify a repository as 'skills' or 'code' based on SKILL.md presence."""
    return "skills" if discover_skills(root) else "code"


def run_comment_census(root: Path, census_script: Path = COMMENT_CENSUS) -> Dict[str, object]:
    """Run read-only comment census and report baseline status."""
    baseline = root / BASELINE_NAME
    if not census_script.is_file():
        return {
            "status": "unconfigured",
            "total": None,
            "baseline_exists": baseline.is_file(),
            "baseline_path": str(baseline),
            "detail": f"comment_census.py not found at {census_script}",
        }
    proc = subprocess.run(
        [sys.executable, str(census_script), "census", ".", "--json"],
        cwd=str(root),
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return {
            "status": "error",
            "total": None,
            "baseline_exists": baseline.is_file(),
            "baseline_path": str(baseline),
            "detail": (proc.stderr or proc.stdout).strip()[:300],
        }
    try:
        data = json.loads(proc.stdout)
    except ValueError as exc:
        return {
            "status": "error",
            "total": None,
            "baseline_exists": baseline.is_file(),
            "baseline_path": str(baseline),
            "detail": f"unparseable census JSON: {exc}",
        }
    total = data.get("total", data.get("comment_lines", 0))
    return {
        "status": "ok",
        "total": int(total) if isinstance(total, (int, float)) else 0,
        "files": len(data.get("counts", {}) or {}),
        "baseline_exists": baseline.is_file(),
        "baseline_path": str(baseline),
        "raw": data,
    }


def _resolve_hook_audit_cmd(guard_root: Path = GUARD_ROOT) -> List[str]:
    override = os.environ.get("SKILL_FIX_HOOK_AUDIT", "").strip()
    if override:
        if Path(override).is_file():
            if override.endswith(".py") and not os.access(override, os.X_OK):
                return [sys.executable, override]
            return [override]
        parts = shlex.split(override)
        if parts:
            return parts
    fallback = Path(guard_root) / "scripts" / "hook_audit.py"
    return [sys.executable, str(fallback)] if fallback.is_file() else []


def _tier_3a(status: str, evidence: Dict[str, object], detail: str) -> Dict[str, object]:
    return {"tier": "3A", "status": status, "evidence": evidence, "detail": detail}


def _hook_3a(
    guard_root: Path = GUARD_ROOT,
    hook_audit_cmd: Optional[Sequence[str]] = None,
) -> Dict[str, object]:
    cmd = [str(p) for p in (_resolve_hook_audit_cmd(guard_root) if hook_audit_cmd is None else hook_audit_cmd)]
    empty_evidence: Dict[str, object] = {
        "ok": False,
        "conflicts": 0,
        "conflict_names": [],
        "names": [],
        "exit": None,
    }
    if not cmd:
        return _tier_3a("unconfigured", empty_evidence, "hook_audit: unconfigured (empty hook_audit_cmd)")
    try:
        proc = subprocess.run(
            [*cmd, "--root", str(guard_root), "--json"],
            capture_output=True,
            text=True,
            timeout=HOOK_AUDIT_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _tier_3a(
            "unconfigured",
            empty_evidence,
            f"hook_audit: unconfigured (timed out after {HOOK_AUDIT_TIMEOUT_SECONDS}s)",
        )
    except OSError as exc:
        return _tier_3a("unconfigured", empty_evidence, f"hook_audit: unconfigured ({exc})")
    if proc.returncode == 2:
        lines = (proc.stderr or proc.stdout).strip().splitlines()
        tail = lines[-1][:200] if lines else ""
        return _tier_3a(
            "fail",
            {**empty_evidence, "exit": 2},
            f"hook_audit usage error (exit 2): {tail}".rstrip(),
        )
    if proc.returncode not in (0, 1):
        lines = (proc.stderr or proc.stdout).strip().splitlines()
        tail = lines[-1][:200] if lines else ""
        return _tier_3a(
            "unconfigured",
            {**empty_evidence, "exit": proc.returncode},
            f"hook_audit: unconfigured (unexpected exit {proc.returncode}: {tail})".rstrip(),
        )
    try:
        payload = json.loads(proc.stdout)
    except (ValueError, TypeError) as exc:
        return _tier_3a(
            "unconfigured",
            {**empty_evidence, "exit": proc.returncode},
            f"hook_audit: unconfigured (unparseable JSON: {exc})",
        )
    if not isinstance(payload, dict) or not isinstance(payload.get("conflicts"), list):
        return _tier_3a(
            "unconfigured",
            {**empty_evidence, "exit": proc.returncode},
            "hook_audit: unconfigured (JSON missing conflicts list)",
        )
    conflicts = payload["conflicts"]
    names = [
        (str(name) if (name := c.get("id", c.get("name", ""))) else json.dumps(c, sort_keys=True))
        if isinstance(c, dict)
        else str(c)
        for c in conflicts
    ]
    evidence: Dict[str, object] = {
        "ok": bool(payload.get("ok", proc.returncode == 0)),
        "conflicts": len(conflicts),
        "conflict_names": names,
        "names": list(names),
        "exit": proc.returncode,
    }
    if proc.returncode == 0:
        return _tier_3a("pass", evidence, "hook_audit: no conflicts")
    joined = ", ".join(names) if names else "(unnamed)"
    return _tier_3a("fail", evidence, f"hook_audit: {len(conflicts)} conflict(s): {joined}")


def _run_skill_fix_audit(
    selected_skills: Sequence[Path],
    *,
    skill_fix_script: Path,
    no_trace: bool,
    no_verify: bool,
) -> Tuple[Optional[List[Dict[str, object]]], Optional[str]]:
    script = Path(skill_fix_script)
    if not script.is_file():
        return None, f"skill_fix.py not found at {script}"
    cmd = [
        sys.executable,
        str(script),
        "audit",
        *(str(p) for p in selected_skills),
        "--json",
        "--no-state",
    ]
    if no_trace:
        cmd.append("--no-trace")
    if no_verify:
        cmd.append("--no-verify")
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=SKILL_FIX_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"skill_fix.py failed: {exc}"
    if proc.returncode not in (0, 1):
        lines = (proc.stderr or proc.stdout).strip().splitlines()
        tail = lines[-1][:200] if lines else ""
        detail = f": {tail}" if tail else ""
        return None, f"skill_fix.py exited {proc.returncode}{detail}"
    try:
        payload = json.loads(proc.stdout)
    except (ValueError, TypeError) as exc:
        return None, f"unparseable skill_fix JSON: {exc}"
    raw_reports = payload.get("reports") if isinstance(payload, dict) else None
    if not isinstance(raw_reports, list):
        return None, "skill_fix JSON missing reports list"
    mapped: List[Dict[str, object]] = []
    for rep in raw_reports:
        if not isinstance(rep, dict) or not isinstance(rep.get("file"), str):
            return None, "malformed skill_fix report entry"
        pass1 = rep.get("pass1")
        pass1_errors = pass1.get("errors", []) if isinstance(pass1, dict) else []
        if not isinstance(pass1_errors, list):
            return None, "malformed skill_fix report pass1.errors"
        tiers = rep.get("tiers", {})
        if not isinstance(tiers, dict):
            return None, "malformed skill_fix report tiers"
        item: Dict[str, object] = {
            "skill": rep["file"],
            "exit": 1 if (rep.get("error") is not None or pass1_errors) else 0,
            "tiers": tiers,
            "tag_errors": pass1_errors,
        }
        if "error" in rep:
            item["error"] = rep["error"]
        mapped.append(item)
    return mapped, None


def audit_repo(
    root: Path,
    *,
    no_trace: bool = False,
    no_verify: bool = False,
    census_script: Path = COMMENT_CENSUS,
    skill_fix_script: Path = SKILL_FIX,
    max_skills: int = 0,
) -> Dict[str, object]:
    """Run ICM routing, comment census, hook audit, and optional kem-skill-fix subprocess."""
    resolved = root.resolve()
    skills = discover_skills(resolved)
    kind = "skills" if skills else "code"
    skill_reports: List[Dict[str, object]] = []
    skill_fix_status: Optional[str] = None
    hook_status: Optional[Dict[str, object]] = None
    if kind == "skills":
        selected_skills = skills[:max_skills] if max_skills > 0 else skills
        with ThreadPoolExecutor(max_workers=3) as pool:
            fut_findings = pool.submit(repo_audit.audit, resolved)
            fut_comments = pool.submit(run_comment_census, resolved, census_script=census_script)
            fut_skills = pool.submit(
                _run_skill_fix_audit,
                selected_skills,
                skill_fix_script=skill_fix_script,
                no_trace=no_trace,
                no_verify=no_verify,
            )
            raw_findings = fut_findings.result()
            comments = fut_comments.result()
            mapped_skills, skill_fix_error = fut_skills.result()
        findings = [
            {"severity": s, "check": c, "message": m, "fix": fx}
            for s, c, m, fx in raw_findings
        ]
        if skill_fix_error is not None:
            skill_fix_status = "unconfigured"
            findings.append(
                {
                    "severity": "warn",
                    "check": "skill-fix-unavailable",
                    "message": skill_fix_error,
                    "fix": "ensure glitch-cat/kem-skill-fix/scripts/skill_fix.py is present and runnable",
                }
            )
        else:
            skill_reports = mapped_skills or []
    else:
        findings = [
            {"severity": s, "check": c, "message": m, "fix": fx}
            for s, c, m, fx in repo_audit.audit(resolved)
        ]
        comments = run_comment_census(resolved, census_script=census_script)
        hook_status = _hook_3a(GUARD_ROOT)
    if comments["status"] == "ok" and (comments["total"] or 0) > 0 and not comments["baseline_exists"]:
        findings.append(
            {
                "severity": "warn",
                "check": "comment-baseline-missing",
                "message": f"{comments['total']} comment line(s) found with no {BASELINE_NAME} ratchet",
                "fix": "run `repo_doctor.py apply --write --write-comment-baseline` to set the ratchet, or invoke `kem-no-comments` to sort/strip via a fresh reviewer",
            }
        )
    code_checks = {
        "has_verify_dir": (resolved / ".verify").is_dir(),
        "has_review_md": (resolved / "REVIEW.md").is_file(),
        "hook_3a": hook_status,
    }
    errors = sum(1 for f in findings if f["severity"] == "error")
    warnings = sum(1 for f in findings if f["severity"] == "warn")
    report: Dict[str, object] = {
        "root": str(resolved),
        "kind": kind,
        "errors": errors,
        "warnings": warnings,
        "findings": findings,
        "comments": {k: v for k, v in comments.items() if k != "raw"},
        "skills_scanned": len(skill_reports),
        "skills_total": len(skills),
        "skill_reports": skill_reports,
        "code_checks": code_checks,
    }
    if skill_fix_status is not None:
        report["skill_fix_status"] = skill_fix_status
    return report


def plan_safe_apply(
    root: Path,
    *,
    pointers: bool = False,
    write_comment_baseline: bool = True,
) -> List[Dict[str, str]]:
    """Compute mechanical template/gate actions without mutating source files."""
    resolved = root.resolve()
    kind = detect_repo_kind(resolved)
    actions: List[Dict[str, str]] = []
    if not (resolved / "AGENTS.md").is_file():
        actions.append({"action": "write-file", "path": str(resolved / "AGENTS.md"), "template": "AGENTS-router.md"})
    rc_path = resolved / "readme-check.json"
    if not rc_path.is_file():
        tpl = "readme-check.skills.json" if kind == "skills" else "readme-check.plain.json"
        actions.append({"action": "write-file", "path": str(rc_path), "template": tpl})
    if pointers or (not (resolved / "GEMINI.md").is_file() and not (resolved / "CLAUDE.md").is_file()):
        for name in ("GEMINI.md", "CLAUDE.md"):
            target = resolved / name
            if not target.is_file():
                actions.append({"action": "write-file", "path": str(target), "template": "pointer-stub.md"})
    if (resolved / ".apiv").is_dir():
        gitignore = resolved / ".gitignore"
        existing = gitignore.read_text(encoding="utf-8", errors="ignore") if gitignore.is_file() else ""
        if ".apiv" not in existing:
            actions.append({"action": "append-gitignore", "path": str(gitignore), "line": ".apiv/"})
    if write_comment_baseline and not (resolved / BASELINE_NAME).is_file():
        actions.append({"action": "write-comment-baseline", "path": str(resolved / BASELINE_NAME)})
    if (resolved / ".git").is_dir():
        hooks_dir = resolved / ".git" / "hooks"
        for action_name, hook_name in (
            ("install-pre-commit-hook", "pre-commit"),
            ("install-pre-push-hook", "pre-push"),
        ):
            hook = hooks_dir / hook_name
            if not hook.is_file():
                actions.append({"action": action_name, "path": str(hook)})
    return actions


def execute_safe_apply(
    root: Path,
    *,
    write: bool = False,
    pointers: bool = False,
    write_comment_baseline: bool = True,
    census_script: Path = COMMENT_CENSUS,
) -> Dict[str, object]:
    """Execute planned safe-auto mechanical changes; defaults to dry-run."""
    resolved = root.resolve()
    actions = plan_safe_apply(
        resolved,
        pointers=pointers,
        write_comment_baseline=write_comment_baseline,
    )
    applied: List[Dict[str, object]] = []
    if write:
        for item in actions:
            act = item["action"]
            target = Path(item["path"])
            if act == "write-file":
                template_text = (ASSETS_DIR / item["template"]).read_text(encoding="utf-8")
                if item["template"] == "AGENTS-router.md":
                    template_text = template_text.replace("<Repo name>", target.parent.name).replace("<repo-root>", ".")
                target.write_text(template_text, encoding="utf-8")
                applied.append({"path": str(target), "action": act, "ok": True})
            elif act == "install-pre-commit-hook":
                if not GUARD_HOOK.is_file():
                    applied.append({"path": str(target), "action": act, "ok": False, "error": f"missing {GUARD_HOOK}"})
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(GUARD_HOOK.read_text(encoding="utf-8"), encoding="utf-8")
                    target.chmod(0o755)
                    applied.append({"path": str(target), "action": act, "ok": True})
            elif act == "install-pre-push-hook":
                if not GIT_SYNC.is_file():
                    applied.append({"path": str(target), "action": act, "ok": False, "error": f"missing {GIT_SYNC}"})
                else:
                    proc = subprocess.run(
                        [sys.executable, str(GIT_SYNC), "install-hook", "--repo", str(resolved)],
                        text=True,
                        capture_output=True,
                        check=False,
                    )
                    applied.append({
                        "path": str(target),
                        "action": act,
                        "ok": proc.returncode == 0,
                        "exit": proc.returncode,
                        "error": (proc.stderr or proc.stdout).strip()[:200] if proc.returncode else None,
                    })
            elif act == "append-gitignore":
                prev = target.read_text(encoding="utf-8", errors="ignore") if target.is_file() else ""
                sep = "" if (not prev or prev.endswith("\n")) else "\n"
                target.write_text(f"{prev}{sep}{item['line']}\n", encoding="utf-8")
                applied.append({"path": str(target), "action": act, "ok": True})
            elif act == "write-comment-baseline":
                if not census_script.is_file():
                    applied.append({"path": str(target), "action": act, "ok": False, "error": "comment_census.py missing"})
                else:
                    proc = subprocess.run(
                        [
                            sys.executable,
                            str(census_script),
                            "gate",
                            ".",
                            "--baseline",
                            str(target),
                            "--write-baseline",
                            "--json",
                        ],
                        cwd=str(resolved),
                        text=True,
                        capture_output=True,
                        check=False,
                    )
                    applied.append({"path": str(target), "action": act, "ok": proc.returncode == 0, "exit": proc.returncode})
    return {
        "root": str(resolved),
        "mode": "write" if write else "dry-run",
        "planned": actions,
        "applied": applied,
    }


def _print_audit(report: Dict[str, object]) -> None:
    print(f"repo-doctor audit ({report['kind']}): {report['errors']} error(s), {report['warnings']} warning(s) — {report['root']}")
    comments = report["comments"]
    if isinstance(comments, dict):
        print(f"  comments: status={comments.get('status')} total={comments.get('total')} baseline={comments.get('baseline_exists')}")
    if report["kind"] == "skills":
        scanned = report["skills_scanned"]
        total = report["skills_total"]
        if report.get("skill_fix_status") == "unconfigured":
            print(f"  skill-fix: unconfigured ({scanned}/{total} skills scanned)")
        else:
            suffix = " (truncated; pass --max-skills to scan more)" if isinstance(scanned, int) and isinstance(total, int) and scanned < total else ""
            print(f"  skills scanned: {scanned}/{total}{suffix}")
        failed_skills = [r for r in report.get("skill_reports", []) if isinstance(r, dict) and r.get("exit", 0) != 0]
        if failed_skills:
            print(f"  skills failing tag/tier audit: {len(failed_skills)}")
            for item in failed_skills:
                print(f"    - {item.get('skill')} (exit {item.get('exit')})")
    else:
        cc = report["code_checks"]
        if isinstance(cc, dict):
            print(f"  code checks: .verify={cc.get('has_verify_dir')} REVIEW.md={cc.get('has_review_md')}")
    for f in report["findings"]:
        print(f"  - [{f['severity']}] {f['check']}: {f['message']}")
        print(f"    fix: {f['fix']}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="ICM routing, README/bundle drift, hook, and comment census tool.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Read-only ICM, README, hook, and comment census audit")
    p_audit.add_argument("root", nargs="?", default=".", help="repo root (default: cwd)")
    p_audit.add_argument("--max-skills", type=int, default=0, help="max skills scanned in repo mode (0 = all)")
    p_audit.add_argument("--json", action="store_true")
    p_audit.add_argument("--observe", action="store_true")
    p_audit.add_argument("--no-trace", action="store_true")
    p_audit.add_argument("--no-verify", action="store_true")

    p_apply = sub.add_parser("apply", help="Safe-auto mechanical templates/gates (dry-run by default)")
    p_apply.add_argument("root", nargs="?", default=".", help="repo root (default: cwd)")
    p_apply.add_argument("--pointers", action="store_true", help="add missing GEMINI.md/CLAUDE.md pointer stubs")
    p_apply.add_argument("--write-comment-baseline", action="store_true", default=True, help="write .kem-no-comments-baseline.json ratchet if absent (default)")
    p_apply.add_argument("--no-comment-baseline", dest="write_comment_baseline", action="store_false", help="skip writing the comment ratchet baseline")
    p_apply.add_argument("--write", action="store_true", help="apply planned changes (default: dry-run)")
    p_apply.add_argument("--json", action="store_true")

    args = parser.parse_args(list(argv) if argv is not None else None)
    root = Path(args.root)
    if not root.is_dir():
        print(f"repo-doctor: root {root} is not a directory", file=sys.stderr)
        return 2

    if args.command == "audit":
        max_skills = args.max_skills if args.max_skills > 0 else 0
        report = audit_repo(
            root,
            no_trace=args.no_trace,
            no_verify=args.no_verify,
            max_skills=max_skills,
        )
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            _print_audit(report)
        if args.observe:
            return 0
        return 1 if report["errors"] else 0

    result = execute_safe_apply(
        root,
        write=args.write,
        pointers=args.pointers,
        write_comment_baseline=args.write_comment_baseline,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"repo-doctor apply ({result['mode']}): {len(result.get('planned', []))} action(s) — {result['root']}")
        for item in result.get("planned", []):
            print(f"  - {item['action']}: {item['path']}")
        for item in result.get("applied", []):
            if not item.get("ok", True):
                detail = item.get("error") or f"exit {item.get('exit')}"
                print(f"  ! failed {item['action']}: {item['path']} ({detail})", file=sys.stderr)
    if any(not item.get("ok", True) for item in result.get("applied", [])):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
