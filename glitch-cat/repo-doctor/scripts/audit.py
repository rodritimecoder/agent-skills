#!/usr/bin/env python3
"""Read-only ICM-routing and docs-drift audit for one repository.

Reports, per finding: severity (error|warn), check name, what is wrong, and
the fix. Never writes to the target repo. Exit codes: 0 clean (or warnings
only), 1 error-severity findings, 2 fatal (bad root). `--observe` always
exits 0 -- the calibration mode for a newly adopted profile.
"""

from __future__ import annotations

import argparse
import getpass
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROUTER_LINE_LIMIT = 60
POINTER_LINE_LIMIT = 15
README_CHECK = Path(__file__).resolve().parents[3] / "orchestration" / "readme-check" / "readme_check.py"
SKIP_SKILL_ROOTS = {"archived", "surface", "bench", ".git", ".venv", "node_modules", "__pycache__"}
CONFIG_FILES = ("repo-doctor.json", "kem-icm.json", "repo-fixup.json")
TREE_FILE_RE = re.compile(
    r"[├└]──\s+([A-Za-z0-9_.-]+\.(?:json|mjs|tsx|jsx|ts|js|py|sh|md|toml|yaml|yml|sql|rs|go))\b"
)

Finding = Tuple[str, str, str, str]


def read(root: Path, name: str) -> str:
    try:
        return (root / name).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def section(text: str, heading_fragment: str) -> str:
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.startswith("#") and heading_fragment in line:
            start = i + 1
            break
    if start is None:
        return ""
    out = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        out.append(line)
    return "\n".join(out)


def finding(severity: str, check: str, message: str, fix: str) -> Finding:
    return (severity, check, message, fix)


def check_router(root: Path, agents: str) -> List[Finding]:
    if not (root / "AGENTS.md").is_file():
        return [finding(
            "error", "router-missing",
            "no AGENTS.md at repo root -- the router does not exist",
            "add a small AGENTS.md from assets/AGENTS-router.md (repo-doctor apply)",
        )]
    findings: List[Finding] = []
    lines = agents.splitlines()
    if len(lines) > ROUTER_LINE_LIMIT:
        findings.append(finding(
            "warn", "router-bloated",
            f"AGENTS.md is {len(lines)} lines (limit {ROUTER_LINE_LIMIT}) -- a router routes, it does not hold content",
            "move facts to CONTEXT.md / README.md / shelves; leave pointers (repo-doctor)",
        ))
    mapped = section(agents, "Where Things Live")
    if not mapped:
        findings.append(finding(
            "warn", "router-map-missing",
            "AGENTS.md has no 'Where Things Live' folder map",
            "add the two-column map table (path | purpose) to AGENTS.md",
        ))
        return findings
    for line in mapped.splitlines():
        cells = line.split("|")
        if len(cells) < 3:
            continue
        for token in re.findall(r"`([^`]+)`", cells[1]):
            name = token.strip()
            if not name or " " in name or "<" in name or name.startswith("-"):
                continue
            target = Path(name) if name.startswith("/") else root / name
            if not target.exists():
                findings.append(finding(
                    "error", "router-path",
                    f"AGENTS.md folder map lists `{name}` but it does not exist",
                    "fix the path in the map or restore it on disk",
                ))
    return findings


def check_pointers(root: Path) -> List[Finding]:
    findings: List[Finding] = []
    present = False
    for name in ("GEMINI.md", "CLAUDE.md"):
        path = root / name
        if not path.is_file():
            continue
        present = True
        text = path.read_text(encoding="utf-8", errors="ignore")
        if len(text.splitlines()) > POINTER_LINE_LIMIT:
            findings.append(finding(
                "error", "pointer-copy",
                f"{name} is {len(text.splitlines())} lines -- a pointer stub must stay a stub, never a second copy of AGENTS.md",
                f"replace {name} with the one-line pointer from assets/pointer-stub.md",
            ))
        if "AGENTS.md" not in text:
            findings.append(finding(
                "warn", "pointer-target",
                f"{name} never references AGENTS.md",
                "make it a one-line import/pointer to AGENTS.md",
            ))
    if not present:
        findings.append(finding(
            "warn", "pointer-missing",
            "neither GEMINI.md nor CLAUDE.md exists -- agents reading those names get no route in",
            "add pointer stubs for the agents in use (assets/pointer-stub.md)",
        ))
    return findings


def check_readme(root: Path) -> List[Finding]:
    path = root / "README.md"
    if not path.is_file():
        return [finding(
            "error", "readme-missing",
            "no README.md at repo root",
            "add a front-door README.md (what this is, how to query/run it); detail belongs in CONTEXT.md",
        )]
    text = path.read_text(encoding="utf-8", errors="ignore")
    findings: List[Finding] = []
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if not first.startswith("# "):
        findings.append(finding(
            "warn", "readme-h1",
            "README.md does not open with an H1 heading",
            "start README.md with `# <Repo> — <one-line job>`",
        ))
    for target in re.findall(r"\]\(([^)\s]+)\)", text):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.IGNORECASE) or target.startswith("#"):
            continue
        rel = target.split("#", 1)[0]
        if rel and not (path.parent / rel).exists():
            findings.append(finding(
                "error", "readme-link",
                f"README.md links `{rel}` which does not resolve",
                "fix the link target or restore the file",
            ))
    return findings


def check_readme_trees(root: Path) -> List[Finding]:
    findings: List[Finding] = []
    for readme in sorted(root.rglob("README.md")):
        parts = readme.relative_to(root).parts
        if any(p in SKIP_SKILL_ROOTS or p.startswith(".") for p in parts[:-1]):
            continue
        text = readme.read_text(encoding="utf-8", errors="ignore")
        names: set[str] = set()
        for block in re.findall(r"```[^\n]*\n(.*?)```", text, re.S):
            for line in block.splitlines():
                match = TREE_FILE_RE.search(line)
                if match:
                    names.add(match.group(1))
        if not names:
            continue
        base = readme.parent
        actual = {
            p.name
            for p in base.rglob("*")
            if p.is_file() and not any(x in SKIP_SKILL_ROOTS for x in p.relative_to(base).parts)
        }
        missing = sorted(names - actual - {"README.md", "INDEX.md"})
        rel_dir = readme.relative_to(root).parent
        for name in missing:
            findings.append(finding(
                "warn", "readme-tree-stale",
                f"{readme.relative_to(root)} layout tree lists `{name}` which is not under `{rel_dir}/`",
                "remove the deleted or moved entry from the layout tree, or restore the file",
            ))
    return findings


def check_hooks(root: Path) -> List[Finding]:
    if not (root / ".git").is_dir():
        return []
    findings: List[Finding] = []
    hooks_dir = root / ".git" / "hooks"
    for name, source in (("pre-commit", "guard-hooks"), ("pre-push", "git-sync")):
        hook = hooks_dir / name
        if not hook.is_file():
            findings.append(finding(
                "warn", f"hook-{name}-missing",
                f".git/hooks/{name} is not installed -- {source} gates do not run",
                "run `repo_doctor.py apply --write` to install the missing hook",
            ))
    return findings


def check_abs_paths(root: Path) -> List[Finding]:
    cfg_path = root / "readme-check.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
        if cfg.get("abs_patterns_mode") == "replace" and not cfg.get("abs_path_patterns"):
            return []
    user = re.escape(getpass.getuser())
    patterns = [re.compile(rf"/home/{user}/"), re.compile(rf"/run/media/{user}/")]
    findings: List[Finding] = []
    for name in ("README.md", "AGENTS.md"):
        text = read(root, name)
        if text and any(p.search(text) for p in patterns):
            findings.append(finding(
                "error", "abs-path",
                f"{name} carries a machine-local absolute path",
                "use repo-relative paths, or opt out deliberately via readme-check.json abs_patterns_mode=replace",
            ))
    return findings


def check_owners(root: Path) -> List[Finding]:
    claims = []
    context = read(root, "CONTEXT.md")
    context_lines = context.splitlines()
    if context_lines and "contract" in context_lines[0].lower():
        claims.append("CONTEXT.md")
    readme = read(root, "README.md")
    if re.search(r"README is (the )?(stable )?contract", readme):
        claims.append("README.md")
    agents = read(root, "AGENTS.md")
    if re.search(r"(README/AGENTS|AGENTS) (is|are) (the )?stable contract", agents):
        claims.append("AGENTS.md")
    if len(claims) > 1:
        return [finding(
            "warn", "duplicate-owner",
            f"{' and '.join(claims)} all claim to be the contract -- one home per fact",
            "CONTEXT.md is the contract, README.md the front door, AGENTS.md the router; supersede, never stack",
        )]
    return []


def check_gate(root: Path, agents: str) -> List[Finding]:
    findings: List[Finding] = []
    if not (root / "readme-check.json").is_file():
        findings.append(finding(
            "warn", "gate-missing",
            "no readme-check.json -- the generic README lint leg is not installed",
            "copy assets/readme-check.plain.json (or .skills.json) to the repo root and run it in --observe first",
        ))
    if "readme-check" not in agents:
        findings.append(finding(
            "warn", "gate-unmentioned",
            "AGENTS.md never mentions readme-check -- the next agent will not find the drift loop",
            "add a route-table row: docs drift -> ./readme-check + README-MAINTENANCE.md",
        ))
    return findings


def check_contract_and_hygiene(root: Path) -> List[Finding]:
    findings: List[Finding] = []
    if not (root / "CONTEXT.md").is_file():
        findings.append(finding(
            "warn", "contract-missing",
            "no CONTEXT.md -- schema/conventions have no contract home",
            "add CONTEXT.md only if the repo carries normative schema; otherwise record the decision in AGENTS.md",
        ))
    if (root / ".apiv").is_dir() and ".apiv" not in read(root, ".gitignore"):
        findings.append(finding(
            "warn", "apiv-not-ignored",
            ".apiv/ exists but is not in .gitignore -- disposable plan state would be committed",
            "add `.apiv/` to .gitignore",
        ))
    return findings


def load_ignores(root: Path) -> set[str]:
    path: Optional[Path] = None
    for name in CONFIG_FILES:
        candidate = root / name
        if candidate.is_file():
            path = candidate
            break
    if path is None:
        return set()
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    ignores: set[str] = set()
    for entry in cfg.get("ignore", []):
        if isinstance(entry, dict) and entry.get("check") and entry.get("reason"):
            ignores.add(str(entry["check"]))
    return ignores


def check_readme_gate(root: Path) -> List[Finding]:
    cfg_path = root / "readme-check.json"
    if not cfg_path.is_file() or not README_CHECK.is_file():
        return []
    proc = subprocess.run(
        [sys.executable, str(README_CHECK), "--config", str(cfg_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return []
    findings: List[Finding] = []
    for line in (proc.stdout + "\n" + proc.stderr).splitlines():
        stripped = line.strip()
        if stripped.startswith("FAIL "):
            findings.append(finding(
                "error", "readme-gate",
                stripped,
                "fix the reported README drift and re-run readme_check.py",
            ))
    if not findings:
        findings.append(finding(
            "error", "readme-gate",
            f"readme_check.py exited {proc.returncode}",
            "run readme_check.py --config readme-check.json and fix violations",
        ))
    return findings


def check_skills_readme_coverage(root: Path) -> List[Finding]:
    readme = read(root, "README.md")
    if not readme:
        return []
    active = sorted(
        p.parent.name
        for p in root.glob("*/*/SKILL.md")
        if p.relative_to(root).parts[0] not in SKIP_SKILL_ROOTS
        and not p.relative_to(root).parts[0].startswith(".")
    )
    if not active:
        return []
    mentioned = [name for name in active if name in readme]
    if not mentioned:
        return []
    missing = [name for name in active if name not in readme]
    if not missing:
        return []
    sample = ", ".join(missing[:8]) + (f" (+{len(missing) - 8} more)" if len(missing) > 8 else "")
    return [finding(
        "warn", "readme-skill-omitted",
        f"README.md lists skills but omits {len(missing)} active skill(s): {sample}",
        "update README.md domain summaries to match active skills on disk",
    )]


def check_bundles(root: Path) -> List[Finding]:
    manifest = root / "skills-bundles.json"
    if not manifest.is_file():
        return []
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [finding(
            "error", "bundle-manifest",
            "skills-bundles.json is not valid JSON",
            "repair skills-bundles.json",
        )]
    findings: List[Finding] = []
    for name, meta in sorted(data.items()):
        if not isinstance(meta, dict) or not meta.get("repo_path"):
            continue
        b_root = Path(str(meta["repo_path"])).expanduser()
        if not b_root.is_dir():
            continue
        for sev, chk, msg, fx in check_readme(b_root):
            findings.append(finding(sev, f"bundle-{chk}", f"[{name}] {msg}", fx))
        for sev, chk, msg, fx in check_readme_gate(b_root):
            findings.append(finding(sev, f"bundle-{chk}", f"[{name}] {msg}", fx))
        surf = b_root / "surface"
        if surf.is_dir():
            dangling = sorted(p.name for p in surf.iterdir() if p.is_symlink() and not p.exists())
            if dangling:
                sample = ", ".join(dangling[:6]) + (f" (+{len(dangling) - 6} more)" if len(dangling) > 6 else "")
                findings.append(finding(
                    "error", "bundle-surface-dangling",
                    f"[{name}] surface/ has {len(dangling)} dangling symlink(s): {sample}",
                    "run sync-skills --syndicate-push (or sync_bundle_face.py) to rebuild bundle surface/",
                ))
    return findings


def audit(root: Path) -> List[Finding]:
    agents = read(root, "AGENTS.md")
    findings: List[Finding] = []
    findings += check_router(root, agents)
    findings += check_pointers(root)
    findings += check_readme(root)
    findings += check_readme_trees(root)
    findings += check_readme_gate(root)
    findings += check_skills_readme_coverage(root)
    findings += check_bundles(root)
    findings += check_hooks(root)
    findings += check_abs_paths(root)
    findings += check_owners(root)
    findings += check_gate(root, agents)
    findings += check_contract_and_hygiene(root)
    ignores = load_ignores(root)
    return [f for f in findings if f[1] not in ignores]


def emit(findings: Sequence[Finding], root: Path, as_json: bool, observe: bool) -> int:
    errors = sum(1 for f in findings if f[0] == "error")
    warnings = sum(1 for f in findings if f[0] == "warn")
    if as_json:
        payload: Dict[str, object] = {
            "root": str(root),
            "errors": errors,
            "warnings": warnings,
            "findings": [
                {"severity": s, "check": c, "message": m, "fix": fx}
                for s, c, m, fx in findings
            ],
        }
        print(json.dumps(payload, indent=2))
    elif not findings:
        print(f"repo-doctor audit: OK — {root} routing and docs match disk")
    else:
        print(f"repo-doctor audit: {errors} error(s), {warnings} warning(s) — {root}")
        current = None
        for severity, check, message, fix in findings:
            if check != current:
                current = check
                print(f"\n[{check}]")
            print(f"  - {severity}: {message}")
            print(f"    fix: {fix}")
    if observe:
        return 0
    return 1 if errors else 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only ICM-routing and docs-drift audit for one repo.")
    parser.add_argument("root", nargs="?", default=".", help="repo root to audit (default: cwd)")
    parser.add_argument("--json", action="store_true", help="emit findings as JSON")
    parser.add_argument("--observe", action="store_true", help="report only; always exit 0 (calibration mode)")
    args = parser.parse_args(list(argv) if argv is not None else None)
    root = Path(args.root)
    if not root.is_dir():
        print(f"repo-doctor audit: root {root} is not a directory", file=sys.stderr)
        return 2
    return emit(audit(root.resolve()), root.resolve(), args.json, args.observe)


if __name__ == "__main__":
    sys.exit(main())
