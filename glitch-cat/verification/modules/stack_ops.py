from __future__ import annotations

import fnmatch
import json
import re
import shlex
import subprocess
from pathlib import Path, PurePosixPath

from verify_common import (
    Dependency,
    EXIT_DEPENDENCY,
    EXIT_FAIL,
    EXIT_PASS,
    EXIT_UNCONFIGURED,
)
from verify_control import control


def load_pass_from_ref(pass_path: Path, ref: str, repo: Path | None = None) -> tuple[dict, dict]:
    """Load pass.json from an immutable git ref so working-tree edits cannot weaken the gate."""
    base_dir = (repo or Path.cwd()).resolve()
    resolved = (base_dir / pass_path).resolve() if not pass_path.is_absolute() else pass_path.resolve()
    top_proc = subprocess.run(
        ["git", "-C", str(base_dir), "rev-parse", "--show-toplevel"],
        capture_output=True, text=True,
    )
    if top_proc.returncode != 0:
        raise Dependency(f"{base_dir} is not inside a git repository for --from-ref {ref}")
    top = Path(top_proc.stdout.strip()).resolve()
    try:
        rel_path = resolved.relative_to(top).as_posix()
    except ValueError as exc:
        raise Dependency(f"{resolved} is outside git repository {top}") from exc
    show_proc = subprocess.run(
        ["git", "-C", str(top), "show", f"{ref}:{rel_path}"],
        capture_output=True, text=True,
    )
    if show_proc.returncode != 0:
        raise Dependency(f"could not read {rel_path} at git ref {ref!r}: {show_proc.stderr.strip()}")
    blob_proc = subprocess.run(
        ["git", "-C", str(top), "rev-parse", f"{ref}:{rel_path}"],
        capture_output=True, text=True,
    )
    try:
        config = json.loads(show_proc.stdout)
    except json.JSONDecodeError as exc:
        raise Dependency(f"invalid JSON in {ref}:{rel_path}: {exc}") from exc
    return config, {
        "ref": ref,
        "path": rel_path,
        "blob_sha": blob_proc.stdout.strip() if blob_proc.returncode == 0 else None,
    }


def run_repeated(run_fn, runs: int) -> dict:
    """Run the gate multiple times to expose non-deterministic flaky passes or failures."""
    if runs < 1:
        raise Dependency("--runs must be at least 1")
    if runs == 1:
        return run_fn()
    results = [run_fn() for _ in range(runs)]
    summaries = [
        {
            "run": idx,
            "verdict": r.get("verdict"),
            "exit": r.get("exit"),
            "failed": r.get("failed", []),
        }
        for idx, r in enumerate(results, 1)
    ]
    passes = sum(1 for r in results if r.get("verdict") == "pass" and r.get("exit") == EXIT_PASS)
    flaky = 0 < passes < runs
    combined = dict(results[-1])
    combined["runs"] = runs
    combined["passed_runs"] = passes
    combined["flaky"] = flaky
    combined["runs_summary"] = summaries
    if flaky:
        combined["verdict"] = "flaky"
        combined["exit"] = EXIT_FAIL
        failed = list(combined.get("failed") or [])
        if "flake" not in failed:
            failed.append("flake")
        combined["failed"] = failed
    return combined


def _match_glob(rel_path: str, pattern: str) -> bool:
    pat = pattern.strip().removeprefix("./")
    if not pat:
        return False
    if fnmatch.fnmatch(rel_path, pat):
        return True
    try:
        if PurePosixPath(rel_path).match(pat):
            return True
    except ValueError:
        pass
    if pat.endswith("/**"):
        prefix = pat[:-3].rstrip("/")
        return rel_path == prefix or rel_path.startswith(prefix + "/")
    return False


def _git_changed_files(root: Path, base: str | None, staged: bool) -> list[str]:
    changed: set[str] = set()
    if staged:
        res = subprocess.run(
            ["git", "-C", str(root), "diff", "--cached", "--name-only"],
            capture_output=True, text=True,
        )
        if res.returncode != 0:
            raise Dependency(f"git diff --cached failed in {root}: {res.stderr.strip()}")
        changed.update(line.strip() for line in res.stdout.splitlines() if line.strip())
        return sorted(changed)
    if base:
        diff_res = subprocess.run(
            ["git", "-C", str(root), "diff", "--name-only", base],
            capture_output=True, text=True,
        )
        if diff_res.returncode == 0:
            changed.update(line.strip() for line in diff_res.stdout.splitlines() if line.strip())
    untracked = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--others", "--exclude-standard"],
        capture_output=True, text=True,
    )
    if untracked.returncode == 0:
        changed.update(line.strip() for line in untracked.stdout.splitlines() if line.strip())
    return sorted(changed)


def _discover_features_dir(root: Path) -> Path | None:
    for base in (".agents/skills", ".opencode/skills", ".claude/skills"):
        parent = root / base
        if parent.is_dir():
            for child in sorted(parent.glob("verify-*")):
                fdir = child / "features"
                if fdir.is_dir():
                    return fdir
    return None


def affected_checks(repo: Path, base: str | None = "HEAD", staged: bool = False,
                    files: list[str] | None = None, passes_dir: Path = Path(".verify"),
                    features_dir: Path | None = None) -> dict:
    """Map changed repository files against pass watch globs and feature source citations."""
    root = repo.resolve()
    if files is not None:
        changed_files = sorted({str(f).removeprefix("./") for f in files if str(f).strip()})
    else:
        changed_files = _git_changed_files(root, base=base, staged=staged)

    passes_root = passes_dir if passes_dir.is_absolute() else root / passes_dir
    matched_passes: list[dict] = []
    matched_paths: set[str] = set()

    if passes_root.is_dir():
        for pfile in sorted(passes_root.glob("*.json")):
            if pfile.name in ("verify.json", "control.json"):
                continue
            try:
                cfg = json.loads(pfile.read_text())
            except (OSError, ValueError):
                continue
            rel_pass = pfile.relative_to(root).as_posix()
            watches = [str(w) for w in (cfg.get("watch") or [])]
            hits = []
            for f in changed_files:
                if f == rel_pass or any(_match_glob(f, w) for w in watches):
                    hits.append(f)
            if hits:
                matched_paths.update(hits)
                matched_passes.append({"pass": rel_pass, "name": cfg.get("name", pfile.stem), "hits": hits})

    fdir = (features_dir if features_dir.is_absolute() else root / features_dir) if features_dir else _discover_features_dir(root)
    matched_features: list[dict] = []
    if fdir and fdir.is_dir():
        for page in sorted(fdir.glob("*.md")):
            if page.name == "README.md":
                continue
            text = page.read_text(errors="ignore")
            sources = re.findall(r"Source:\s*`([^`]+)`", text)
            stem = page.stem
            hits = []
            for f in changed_files:
                if f in sources or any(f.startswith(s.rstrip("/") + "/") for s in sources) or stem in PurePosixPath(f).parts:
                    hits.append(f)
            if hits:
                matched_paths.update(hits)
                matched_features.append({
                    "feature": page.relative_to(root).as_posix(),
                    "hits": hits,
                })

    unmatched = [f for f in changed_files if f not in matched_paths]
    has_coverage = bool(matched_passes or matched_features or not changed_files)
    return {
        "changed_files": changed_files,
        "matched_passes": matched_passes,
        "matched_features": matched_features,
        "unmatched_files": unmatched,
        "exit": EXIT_PASS if has_coverage else EXIT_UNCONFIGURED,
    }


def replay_incidents(incidents_path: Path, repo: Path, min_recall: float = 1.0) -> dict:
    """Replay historical incident fixtures against the verification gates and compute recall."""
    root = repo.resolve()
    target = incidents_path if incidents_path.is_absolute() else root / incidents_path
    if not target.exists():
        raise Dependency(f"no incidents path at {target}")

    incidents: list[dict] = []
    if target.is_dir():
        for item in sorted(target.glob("*.json")):
            data = json.loads(item.read_text())
            if isinstance(data, list):
                incidents.extend(data)
            elif isinstance(data, dict):
                incidents.append(data)
    else:
        data = json.loads(target.read_text())
        if isinstance(data, list):
            incidents = data
        elif isinstance(data, dict) and isinstance(data.get("incidents"), list):
            incidents = data["incidents"]
        else:
            raise Dependency(f"incidents file {target} must contain a JSON array or {{\"incidents\": [...]}}")

    results: list[dict] = []
    for idx, inc in enumerate(incidents, 1):
        inc_id = str(inc.get("id") or f"incident-{idx}")
        desc = str(inc.get("description") or "")
        if "file" in inc and "find" in inc and "replace" in inc:
            cmd = inc.get("cmd")
            pass_file = Path(inc.get("pass") or ".verify/pass.json")
            try:
                rep = control(
                    root,
                    Path(inc["file"]),
                    inc["find"],
                    inc["replace"],
                    pass_file=pass_file,
                    cmd=cmd,
                    reload_cmd=inc.get("reload_cmd"),
                )
                caught = rep["red"].get("exit") == EXIT_FAIL and bool(rep.get("restored"))
                detail = rep.get("detail", "")
                observed_exit = rep["red"].get("exit")
            except Dependency as exc:
                caught = False
                detail = str(exc)
                observed_exit = EXIT_DEPENDENCY
        elif "command" in inc:
            raw = inc["command"]
            argv = [str(x) for x in raw] if isinstance(raw, list) else shlex.split(str(raw))
            proc = subprocess.run(argv, cwd=str(root), capture_output=True, text=True)
            observed_exit = proc.returncode
            caught = observed_exit == EXIT_FAIL
            detail = f"command exited {observed_exit}"
        else:
            raise Dependency(f"incident {inc_id!r} must specify file/find/replace or command")

        results.append({
            "id": inc_id,
            "description": desc,
            "caught": caught,
            "exit": observed_exit,
            "detail": detail,
        })

    total = len(results)
    caught_count = sum(1 for r in results if r["caught"])
    recall = round(caught_count / total, 4) if total else 0.0
    passed = total > 0 and recall >= min_recall
    return {
        "verdict": "pass" if passed else "fail",
        "exit": EXIT_PASS if passed else EXIT_FAIL,
        "caught": caught_count,
        "total": total,
        "recall": recall,
        "min_recall": min_recall,
        "results": results,
        "detail": f"{caught_count}/{total} incidents caught (recall {recall:.2%}, required {min_recall:.2%})",
    }


def _find_verify_skill_dirs(root: Path) -> list[Path]:
    found: list[Path] = []
    for base in (".agents/skills", ".opencode/skills", ".claude/skills"):
        parent = root / base
        if parent.is_dir():
            found.extend(sorted(p for p in parent.glob("verify-*") if p.is_dir()))
    return found


_SIGNOFF_RE = re.compile(r"signed off|sign-off|signed by|approved by", re.IGNORECASE)
_PLACEHOLDER_RE = re.compile(r"\b(?:todo|tbd|none|n/a)\b", re.IGNORECASE)


def _strip_templates_and_placeholders(text: str) -> str:
    text = re.sub(r"<[^>]*>", " ", text)
    text = text.replace("...", " ")
    return _PLACEHOLDER_RE.sub(" ", text)


def _restatement_filled(line: str) -> bool:
    match = re.search(r"restatement", line, re.IGNORECASE)
    if not match:
        return False
    tail = line[match.end():]
    tail = re.sub(r"^\s*\([^)]*\)", "", tail)
    if "**" in tail:
        content = tail.split("**", 1)[1]
    elif ":" in tail:
        content = tail.split(":", 1)[1]
    else:
        content = tail
    content = _strip_templates_and_placeholders(content)
    return bool(re.findall(r"[A-Za-z0-9]+", content))


def _apiv_alignment_filled(text: str) -> bool:
    in_alignment = False
    for line in text.splitlines():
        if re.match(r"^##\s", line):
            in_alignment = bool(re.match(r"^##\s+Alignment\b", line, re.IGNORECASE))
            continue
        if in_alignment and re.search(r"restatement", line, re.IGNORECASE) and _restatement_filled(line):
            return True
    return False


def _apiv_section7_filled(text: str) -> bool:
    in_section7 = False
    for line in text.splitlines():
        if re.match(r"^##\s", line):
            in_section7 = bool(re.match(r"^##\s+7\.", line))
            continue
        if not in_section7 or line.lstrip().startswith(">") or "Findings:" not in line:
            continue
        after = line.split("Findings:", 1)[1]
        after = _strip_templates_and_placeholders(after).strip().lstrip("*").strip()
        if len(re.sub(r"[^A-Za-z0-9]", "", after)) >= 20:
            return True
    return False


def audit_stack(repo: Path) -> dict:
    """Audit a repository across Kem's 8 verification lifecycle stages and name the checking gaps."""
    root = repo.resolve()
    if not root.is_dir():
        raise Dependency(f"no repository at {root}")

    skill_dirs = _find_verify_skill_dirs(root)
    pass_file = root / ".verify" / "pass.json"
    pkg_text = (root / "package.json").read_text(errors="ignore") if (root / "package.json").is_file() else ""
    py_text = (root / "pyproject.toml").read_text(errors="ignore") if (root / "pyproject.toml").is_file() else ""
    combined_cfg = pkg_text + "\n" + py_text

    stages: list[dict] = []

    plan_ev: list[str] = []
    if (root / ".apiv").is_dir() and any((root / ".apiv").glob("*.md")):
        plan_ev.append(".apiv/*.md")
    if any((root / name).is_file() for name in ("PLAN.md", "AGENTS.md", "CLAUDE.md")):
        for name in ("PLAN.md", "AGENTS.md", "CLAUDE.md"):
            if (root / name).is_file():
                plan_ev.append(name)
    stages.append({
        "stage": "plan",
        "status": "covered" if ".apiv/*.md" in plan_ev else ("partial" if plan_ev else "gap"),
        "checked_by": "separate_reviewer" if ".apiv/*.md" in plan_ev else ("self_only" if plan_ev else "nothing"),
        "evidence": plan_ev,
        "fill_with": "a prototype spike and a fresh-context plan review" if not plan_ev else "",
    })

    has_tests = bool(
        list(root.glob("tests/test_*.py"))
        or list(root.glob("**/test_*.py"))[:1]
        or list(root.glob("**/*.test.*"))[:1]
        or list(root.glob("**/*.spec.*"))[:1]
        or (root / "pytest.ini").is_file()
        or (root / "vitest.config.ts").is_file()
    )
    has_adv = any(k in combined_cfg for k in ("hypothesis", "fast-check", "proptest")) or (root / ".verify" / "control.json").is_file()
    build_ev = []
    if has_tests:
        build_ev.append("test suite")
    if has_adv:
        build_ev.append("property/mutation check")
    stages.append({
        "stage": "build",
        "status": "covered" if (has_tests and has_adv) else ("partial" if has_tests else "gap"),
        "checked_by": "code" if has_tests else "nothing",
        "evidence": build_ev,
        "fill_with": "a test (plus mutation control or property test)" if not (has_tests and has_adv) else "",
    })

    run_ev: list[str] = []
    if pass_file.is_file():
        run_ev.append(".verify/pass.json")
    for sdir in skill_dirs:
        if (sdir / "features").is_dir():
            run_ev.append(f"{sdir.relative_to(root).as_posix()}/features")
    stages.append({
        "stage": "run",
        "status": "covered" if (pass_file.is_file() and skill_dirs) else ("partial" if (pass_file.is_file() or skill_dirs) else "gap"),
        "checked_by": "code" if run_ev else "nothing",
        "evidence": run_ev,
        "fill_with": "a test and `verify-app forge . --apply`" if not run_ev else "",
    })

    lint_ev: list[str] = []
    for marker in ("tsconfig.json", "ruff.toml", ".ruff.toml", ".eslintrc", ".eslintrc.json", "eslint.config.js", "Cargo.toml"):
        if (root / marker).exists():
            lint_ev.append(marker)
    if (root / ".github" / "workflows").is_dir():
        lint_ev.append(".github/workflows")
    stages.append({
        "stage": "before_review",
        "status": "covered" if (lint_ev and has_tests) else ("partial" if (lint_ev or has_tests) else "gap"),
        "checked_by": "code" if (lint_ev or has_tests) else "nothing",
        "evidence": lint_ev + (["tests"] if has_tests else []),
        "fill_with": "deterministic lint, typecheck, and test gates" if not lint_ev else "",
    })

    commit_ev: list[str] = []
    pre_commit = root / ".git" / "hooks" / "pre-commit"
    commit_msg = root / ".git" / "hooks" / "commit-msg"
    if pre_commit.is_file():
        commit_ev.append(".git/hooks/pre-commit")
    if commit_msg.is_file() and ("check-stamp" in commit_msg.read_text(errors="ignore") or "Verified-by" in commit_msg.read_text(errors="ignore")):
        commit_ev.append(".git/hooks/commit-msg (Verified-by)")
    stages.append({
        "stage": "commit",
        "status": "covered" if len(commit_ev) >= 2 else ("partial" if commit_ev else "gap"),
        "checked_by": "code" if commit_ev else "nothing",
        "evidence": commit_ev,
        "fill_with": "a commit-msg stamp hook (`guard-hooks install-git-hook --stamp`)" if len(commit_ev) < 2 else "",
    })

    rev_ev: list[str] = []
    for marker in ("REVIEW.md", ".github/CODEOWNERS"):
        if (root / marker).is_file():
            rev_ev.append(marker)
    stages.append({
        "stage": "review",
        "status": "covered" if "REVIEW.md" in rev_ev else ("partial" if rev_ev else "gap"),
        "checked_by": "separate_reviewer" if rev_ev else "nothing",
        "evidence": rev_ev,
        "fill_with": "a separate reviewer reading REVIEW.md + pass.json from main (`--from-ref origin/main`)" if "REVIEW.md" not in rev_ev else "",
    })

    live_ev: list[str] = []
    if any((root / m).is_file() for m in (".sentryclirc", "sentry.client.config.js", "sentry.server.config.js")):
        live_ev.append("sentry config")
    if pass_file.is_file():
        try:
            cfg = json.loads(pass_file.read_text())
            sentry = (cfg.get("errors") or {}).get("sentry") or {}
            if sentry.get("org") and sentry.get("project"):
                live_ev.append(".verify/pass.json sentry")
        except (OSError, ValueError):
            pass
    stages.append({
        "stage": "live",
        "status": "covered" if live_ev else "gap",
        "checked_by": "code" if live_ev else "nothing",
        "evidence": live_ev,
        "fill_with": "a better tool (production error tracking / Sentry)" if not live_ev else "",
    })

    learn_ev: list[str] = []
    for candidate in (".verify/incidents.json", ".verify/incidents", "tests/regressions"):
        if (root / candidate).exists():
            learn_ev.append(candidate)
    if (root / ".verify" / "artifacts" / "control.json").is_file():
        learn_ev.append(".verify/artifacts/control.json")
    stages.append({
        "stage": "learn",
        "status": "covered" if any("incident" in e for e in learn_ev) else ("partial" if learn_ev else "gap"),
        "checked_by": "code" if learn_ev else "nothing",
        "evidence": learn_ev,
        "fill_with": "replayable past-incident fixtures (`verify-app replay`)" if not learn_ev else "",
    })

    apiv_dir = root / ".apiv"
    apiv_paths = sorted(apiv_dir.glob("*.md")) if apiv_dir.is_dir() else []
    apiv_ev = [f".apiv/{p.name}" for p in apiv_paths]
    apiv_texts = [(p, p.read_text(errors="ignore")) for p in apiv_paths]

    align_filled = False
    align_signed = False
    for _path, text in apiv_texts:
        if _apiv_alignment_filled(text):
            align_filled = True
            if _SIGNOFF_RE.search(text):
                align_signed = True
    if align_signed:
        align_entry = {
            "status": "covered",
            "checked_by": "human",
            "evidence": apiv_ev,
            "fill_with": "",
        }
    elif align_filled:
        align_entry = {
            "status": "partial",
            "checked_by": "self_only",
            "evidence": apiv_ev,
            "fill_with": "sign-off wording (signed off|sign-off|signed by|approved by) in the .apiv plan",
        }
    else:
        align_entry = {
            "status": "gap",
            "checked_by": "nothing",
            "evidence": apiv_ev,
            "fill_with": "a .apiv plan with a filled ## Alignment Restatement",
        }

    plan_only_ev = [name for name in ("PLAN.md", "AGENTS.md") if (root / name).is_file()]
    if any(_apiv_section7_filled(text) for _path, text in apiv_texts):
        plan_entry = {
            "status": "covered",
            "checked_by": "separate_reviewer",
            "evidence": apiv_ev,
            "fill_with": "",
        }
    elif apiv_paths or plan_only_ev:
        plan_entry = {
            "status": "partial",
            "checked_by": "self_only",
            "evidence": apiv_ev + plan_only_ev,
            "fill_with": "a .apiv plan whose ## 7. section has a filled Findings line from a separate reviewer",
        }
    else:
        plan_entry = {
            "status": "gap",
            "checked_by": "nothing",
            "evidence": [],
            "fill_with": "a .apiv plan whose ## 7. section has a filled Findings line from a separate reviewer",
        }

    implement_entry = {
        "status": "covered" if (has_tests and has_adv) else ("partial" if has_tests else "gap"),
        "checked_by": "code" if has_tests else "nothing",
        "evidence": list(build_ev),
        "fill_with": "a test (plus mutation control or property test)" if not (has_tests and has_adv) else "",
    }

    has_review = (root / "REVIEW.md").is_file()
    has_codeowners = (root / ".github" / "CODEOWNERS").is_file()
    has_pass = pass_file.is_file()
    verify_ev: list[str] = []
    if has_review:
        verify_ev.append("REVIEW.md")
    if has_codeowners:
        verify_ev.append(".github/CODEOWNERS")
    if has_pass:
        verify_ev.append(".verify/pass.json")
    verify_fill = "a separate review recorded in REVIEW.md plus `.verify/pass.json`"
    if has_review and has_pass:
        verify_entry = {
            "status": "covered",
            "checked_by": "separate_reviewer",
            "evidence": verify_ev,
            "fill_with": "",
        }
    elif has_review or has_codeowners:
        verify_entry = {
            "status": "partial",
            "checked_by": "separate_reviewer",
            "evidence": verify_ev,
            "fill_with": verify_fill,
        }
    elif has_pass:
        verify_entry = {
            "status": "partial",
            "checked_by": "self_only",
            "evidence": verify_ev,
            "fill_with": verify_fill,
        }
    else:
        verify_entry = {
            "status": "gap",
            "checked_by": "nothing",
            "evidence": verify_ev,
            "fill_with": verify_fill,
        }

    sdlc = {
        "align": align_entry,
        "plan": plan_entry,
        "implement": implement_entry,
        "verify": verify_entry,
    }
    self_checked = [stage for stage, info in sdlc.items() if info["checked_by"] == "self_only"]

    gaps = [s["stage"] for s in stages if s["status"] == "gap"]
    return {
        "repo": str(root),
        "covered": sum(1 for s in stages if s["status"] == "covered"),
        "partial": sum(1 for s in stages if s["status"] == "partial"),
        "gaps": gaps,
        "stages": stages,
        "sdlc": sdlc,
        "self_checked": self_checked,
        "exit": EXIT_PASS if not gaps else EXIT_UNCONFIGURED,
    }
