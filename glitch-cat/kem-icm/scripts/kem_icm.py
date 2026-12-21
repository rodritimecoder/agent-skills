#!/usr/bin/env python3
"""Unified ICM routing + Kem 6-tier + read-only comment census CLI.

`apply` stays `--dry-run` by default; `--write` installs missing mechanical
gates (starter AGENTS.md, pointer stubs, readme-check.json, .apiv/ gitignore,
comment ratchet baseline, guard-hooks pre-commit and git-sync pre-push) and
forwards explicit `--decisions` to `skill_fix.py apply`. It never deletes
source comments, rewrites prose, or moves folders.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
ASSETS_DIR = SKILL_DIR / "assets"
COMMENT_CENSUS = SKILL_DIR.parent / "kem-no-comments" / "scripts" / "comment_census.py"
SKILL_FIX = SCRIPT_DIR / "skill_fix.py"
SKILLS_REPO = SKILL_DIR.parent.parent
GUARD_HOOK = SKILL_DIR.parent / "guard-hooks" / "hooks" / "pre-commit"
GIT_SYNC = SKILLS_REPO / "orchestration" / "github-architect" / "scripts" / "git_sync.py"
IGNORE_DIRS = {".git", "archived", "bench", "surface", ".venv", "node_modules", "__pycache__"}
BASELINE_NAME = ".kem-no-comments-baseline.json"

sys.path.insert(0, str(SCRIPT_DIR))
import audit as icm_audit
import skill_fix as sf
import skill_fix_hooks as sfh


def discover_skills(root: Path, explicit: Optional[str] = None) -> List[Path]:
    """Return sorted SKILL.md files under root, excluding archived/vendored trees."""
    if explicit:
        target = Path(explicit)
        if not target.is_absolute():
            target = root / target
        return [target.resolve()] if target.is_file() else []
    found: List[Path] = []
    for path in sorted(root.rglob("SKILL.md")):
        if any(part in IGNORE_DIRS for part in path.relative_to(root).parts):
            continue
        found.append(path)
    return found


def detect_repo_kind(root: Path, explicit_skill: Optional[str] = None) -> str:
    """Classify a repository as 'skills' or 'code' based on SKILL.md presence."""
    return "skills" if discover_skills(root, explicit_skill) else "code"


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


def _skill_fix_summary(skill_md: Path, *, no_trace: bool, no_verify: bool) -> Dict[str, object]:
    cmd = [sys.executable, str(SKILL_FIX), "audit", str(skill_md), "--json", "--no-state"]
    if no_trace:
        cmd.append("--no-trace")
    if no_verify:
        cmd.append("--no-verify")
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    try:
        payload = json.loads(proc.stdout)
    except ValueError:
        return {"skill": str(skill_md), "exit": proc.returncode, "error": (proc.stderr or proc.stdout).strip()[:300]}
    reports = payload.get("reports") or []
    first = reports[0] if isinstance(reports, list) and reports else payload
    pass1 = first.get("pass1", {}) if isinstance(first, dict) else {}
    return {
        "skill": str(skill_md),
        "exit": proc.returncode,
        "tiers": first.get("tiers", {}) if isinstance(first, dict) else {},
        "tag_errors": pass1.get("errors", []) if isinstance(pass1, dict) else [],
    }


def audit_repo(
    root: Path,
    *,
    explicit_skill: Optional[str] = None,
    no_trace: bool = False,
    no_verify: bool = False,
    census_script: Path = COMMENT_CENSUS,
    max_skills: int = 0,
) -> Dict[str, object]:
    """Run unified ICM routing, Kem 6-tier (skills), and comment census audit."""
    resolved = root.resolve()
    skills = discover_skills(resolved, explicit_skill)
    kind = "skills" if skills else "code"
    findings = [
        {"severity": s, "check": c, "message": m, "fix": fx}
        for s, c, m, fx in icm_audit.audit(resolved)
    ]
    comments = run_comment_census(resolved, census_script=census_script)
    if comments["status"] == "ok" and (comments["total"] or 0) > 0 and not comments["baseline_exists"]:
        findings.append(
            {
                "severity": "warn",
                "check": "comment-baseline-missing",
                "message": f"{comments['total']} comment line(s) found with no {BASELINE_NAME} ratchet",
                "fix": "run `kem_icm.py apply --write --write-comment-baseline` to set the ratchet, or invoke `kem-no-comments` to sort/strip via a fresh reviewer",
            }
        )
    skill_reports: List[Dict[str, object]] = []
    if kind == "skills":
        selected_skills = skills[:max_skills] if max_skills > 0 else skills
        for skill_md in selected_skills:
            skill_reports.append(_skill_fix_summary(skill_md, no_trace=no_trace, no_verify=no_verify))
        hook_status: Optional[Dict[str, object]] = None
    else:
        hook_cmd = sf.resolve_hook_audit_cmd()
        hook_status = sfh.hooks_tier(guard_root=sf.default_guard_root(), hook_audit_cmd=hook_cmd)
    code_checks = {
        "has_verify_dir": (resolved / ".verify").is_dir(),
        "has_review_md": (resolved / "REVIEW.md").is_file(),
        "hook_3a": hook_status,
    }
    errors = sum(1 for f in findings if f["severity"] == "error")
    warnings = sum(1 for f in findings if f["severity"] == "warn")
    return {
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


def plan_safe_apply(
    root: Path,
    *,
    explicit_skill: Optional[str] = None,
    pointers: bool = False,
    write_comment_baseline: bool = True,
) -> List[Dict[str, str]]:
    """Compute mechanical template/gate actions without mutating source files."""
    resolved = root.resolve()
    kind = detect_repo_kind(resolved, explicit_skill)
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
        pre_commit = hooks_dir / "pre-commit"
        pre_push = hooks_dir / "pre-push"
        if not pre_commit.is_file():
            actions.append({"action": "install-pre-commit-hook", "path": str(pre_commit)})
        if not pre_push.is_file():
            actions.append({"action": "install-pre-push-hook", "path": str(pre_push)})

    return actions


def execute_safe_apply(
    root: Path,
    *,
    write: bool = False,
    explicit_skill: Optional[str] = None,
    pointers: bool = False,
    write_comment_baseline: bool = True,
    decisions: Optional[str] = None,
    census_script: Path = COMMENT_CENSUS,
) -> Dict[str, object]:
    """Execute planned safe-auto mechanical changes; defaults to dry-run."""
    resolved = root.resolve()
    if decisions and not explicit_skill:
        return {
            "root": str(resolved),
            "mode": "write" if write else "dry-run",
            "planned": [],
            "applied": [],
            "decisions": None,
            "error": "--decisions requires --skill",
            "exit": 2,
        }
    if explicit_skill:
        skill_check = Path(explicit_skill)
        if not skill_check.is_absolute():
            skill_check = resolved / skill_check
        if not skill_check.is_file():
            return {
                "root": str(resolved),
                "mode": "write" if write else "dry-run",
                "planned": [],
                "applied": [],
                "decisions": None,
                "error": f"skill file not found: {skill_check}",
                "exit": 2,
            }
    actions = plan_safe_apply(
        resolved,
        explicit_skill=explicit_skill,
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
    decisions_result: Optional[Dict[str, object]] = None
    if decisions and explicit_skill:
        skill_path = Path(explicit_skill)
        if not skill_path.is_absolute():
            skill_path = resolved / skill_path
        cmd = [sys.executable, str(SKILL_FIX), "apply", str(skill_path), "--decisions", decisions]
        if write:
            cmd.append("--write")
        proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
        decisions_result = {"exit": proc.returncode, "stdout": proc.stdout.strip(), "stderr": proc.stderr.strip()}
    return {
        "root": str(resolved),
        "mode": "write" if write else "dry-run",
        "planned": actions,
        "applied": applied,
        "decisions": decisions_result,
    }


def _print_audit(report: Dict[str, object]) -> None:
    print(f"kem-icm audit ({report['kind']}): {report['errors']} error(s), {report['warnings']} warning(s) — {report['root']}")
    comments = report["comments"]
    if isinstance(comments, dict):
        print(f"  comments: status={comments.get('status')} total={comments.get('total')} baseline={comments.get('baseline_exists')}")
    if report["kind"] == "skills":
        scanned = report["skills_scanned"]
        total = report["skills_total"]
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
    parser = argparse.ArgumentParser(description="Unified ICM routing, Kem 6-tier, and comment census tool.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Read-only ICM + Kem + comment census audit")
    p_audit.add_argument("root", nargs="?", default=".", help="repo root (default: cwd)")
    p_audit.add_argument("--skill", help="audit one explicit SKILL.md")
    p_audit.add_argument("--max-skills", type=int, default=0, help="max skills scanned in repo mode (0 = all)")
    p_audit.add_argument("--json", action="store_true")
    p_audit.add_argument("--observe", action="store_true")
    p_audit.add_argument("--no-trace", action="store_true")
    p_audit.add_argument("--no-verify", action="store_true")

    p_apply = sub.add_parser("apply", help="Safe-auto mechanical templates/gates (dry-run by default)")
    p_apply.add_argument("root", nargs="?", default=".", help="repo root (default: cwd)")
    p_apply.add_argument("--skill", help="target SKILL.md (for --decisions)")
    p_apply.add_argument("--decisions", help="decisions.json forwarded to skill_fix.py apply")
    p_apply.add_argument("--pointers", action="store_true", help="add missing GEMINI.md/CLAUDE.md pointer stubs")
    p_apply.add_argument("--write-comment-baseline", action="store_true", default=True, help="write .kem-no-comments-baseline.json ratchet if absent (default)")
    p_apply.add_argument("--no-comment-baseline", dest="write_comment_baseline", action="store_false", help="skip writing the comment ratchet baseline")
    p_apply.add_argument("--write", action="store_true", help="apply planned changes (default: dry-run)")
    p_apply.add_argument("--json", action="store_true")

    args = parser.parse_args(list(argv) if argv is not None else None)
    root = Path(args.root)
    if not root.is_dir():
        print(f"kem-icm: root {root} is not a directory", file=sys.stderr)
        return 2

    if args.command == "audit":
        if args.skill:
            skill_target = Path(args.skill)
            if not skill_target.is_absolute():
                skill_target = root / skill_target
            if not skill_target.is_file():
                print(f"kem-icm: skill file not found: {skill_target}", file=sys.stderr)
                return 2
        max_skills = args.max_skills if args.max_skills > 0 else 10000
        report = audit_repo(
            root,
            explicit_skill=args.skill,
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
        explicit_skill=args.skill,
        pointers=args.pointers,
        write_comment_baseline=args.write_comment_baseline,
        decisions=args.decisions,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    elif result.get("error"):
        print(f"kem-icm: {result['error']}", file=sys.stderr)
    else:
        print(f"kem-icm apply ({result['mode']}): {len(result.get('planned', []))} action(s) — {result['root']}")
        for item in result.get("planned", []):
            print(f"  - {item['action']}: {item['path']}")
        for item in result.get("applied", []):
            if not item.get("ok", True):
                detail = item.get("error") or f"exit {item.get('exit')}"
                print(f"  ! failed {item['action']}: {item['path']} ({detail})", file=sys.stderr)
        dec_out = result.get("decisions")
        if isinstance(dec_out, dict):
            if dec_out.get("stdout"):
                print(dec_out["stdout"])
            if dec_out.get("stderr"):
                print(dec_out["stderr"], file=sys.stderr)
    if result.get("exit") == 2:
        return 2
    if any(not item.get("ok", True) for item in result.get("applied", [])):
        return 1
    dec = result.get("decisions")
    if isinstance(dec, dict) and dec.get("exit", 0) != 0:
        return int(dec["exit"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
