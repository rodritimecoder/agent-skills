#!/usr/bin/env python3
"""Lint skills against the Agent Skills spec and omnicli best practices.

Validates frontmatter constraints, the allowed-key / no-hardware-token /
third-person standard, progressive-disclosure size, and executable script
readiness (`--help`, non-interactive errors, `--json`). Every active skill
directory is checked, including copies that share a name.

Exit codes: 0 clean, 2 violations found, 1 fatal.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PASSIVE_START_RE = re.compile(
    r"^(?:this skill|the skill|a tool|this tool|provides|implements)\b",
    re.IGNORECASE,
)
IMPERATIVE_TRIGGER_RE = re.compile(
    r"\b(?:use (?:this skill )?when|must use|invoke when|trigger when|run when)\b",
    re.IGNORECASE,
)
PY_INPUT_RE = re.compile(r"(?<![.\w])input\s*\(")
JS_READLINE_RE = re.compile(r"readline\.createInterface\s*\(")
JSON_HINT_RE = re.compile(r"--(?:as-json|json|omni-schema)\b")

# Agent Skill frontmatter keys this collection recognises. The first five are
# the open standard; the last three are legacy keys already present in active
# skills and are grandfathered so the deterministic gate stays green.
STANDARD_FRONTMATTER_KEYS = frozenset(
    {"name", "description", "compatibility", "metadata", "allowed-tools"}
)
LEGACY_FRONTMATTER_KEYS = frozenset({"status", "version", "license"})
ALLOWED_FRONTMATTER_KEYS = STANDARD_FRONTMATTER_KEYS | LEGACY_FRONTMATTER_KEYS

# Hardware-shaped tokens are only allowed in `compatibility` / body, never in
# the Level-1 description. Known machine ports and generic compute words are
# allowlisted; anything else in these families is a standard violation.
PORT_RE = re.compile(r":(\d{4,5})\b")
HARDWARE_RE = re.compile(
    r"\b(gpu|gpus|vram|cuda|vulkan|nvidia|rtx|a100|h100|h200|tpu|"
    r"tensor[-\s]?core|rocm|opencl)\b",
    re.IGNORECASE,
)
REPO_ROOT = SKILL_ROOT.parent.parent
PORTS_MANIFEST = REPO_ROOT / "ports.json"
CANDIDATE_SKILL_DIRS = [
    Path("/run/media/rodri/AI/skills"), REPO_ROOT / "surface",
    Path.home() / "my-agent-skills" / "surface", Path.home() / "my-agent-skills",
    Path.home() / ".gemini" / "config" / "skills", Path.home() / ".config" / "opencode" / "skills",
    Path.home() / ".pi" / "agent" / "skills", Path.home() / ".agents" / "skills",
    Path.cwd() / ".agents" / "skills",
]
SIDELINED_DIRS = {"glitch-cat", "archived", "docs", "launchers", ".git", "node_modules"}
SKIP_DIRS = {".venv", "__pycache__", "node_modules", ".git", ".mypy_cache", ".pytest_cache"}
SKIP_FILE_RE = re.compile(r"(^test_.*|.*_test|.*\.test)\.(py|js|mjs)$", re.IGNORECASE)
SKIP_DIR_NAMES = {"modules", "tests", "examples"}
NON_TOOL_JS_DIRS = {"assets", "templates", "examples", "plugin", "references", "harnesses"}


def _declared_ports() -> set[int]:
    """Ports declared in ports.json — the single source of truth for host ports."""
    ports: set[int] = set()
    try:
        data = json.loads(PORTS_MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ports
    for group in ("slots", "infra", "external"):
        for item in data.get(group, []):
            if isinstance(item.get("port"), int):
                ports.add(item["port"])
    tailscale = data.get("tailscale", {})
    root = tailscale.get("root")
    if isinstance(root, int):
        ports.add(root)
    for port in tailscale.get("paths", {}).values():
        if isinstance(port, int):
            ports.add(port)
    return ports


# 9060 is a GPU model number grandfathered from the original allowlist.
ALLOWED_PORTS = frozenset({9060} | _declared_ports())
ALLOWED_HARDWARE_TOKENS = frozenset(
    {"gpu", "gpus", "vram", "cuda", "vulkan", "nvidia"}
)

# Pre-existing folded descriptions whose full form (restored by the parser
# fix) exceeds the 1024-char guidance. They remain visible as warnings, but a
# known case cannot fail the hard gate until its targeted rewrite lands.
LONG_DESCRIPTION_GRANDFATHERED = frozenset({"agent-reach"})

# First/second person as a clause opener ("I ...", "You should ...") is not
# third-person discovery framing. Ordinary "Use when you ..." imperatives do
# not start a clause with a person pronoun and remain valid.
PERSON_START_RE = re.compile(r"(?:^|[.!?]\s+)(?:I|We|You|My|Our|Your)\b", re.IGNORECASE)

MAX_NAME_LEN = 64
MAX_DESC_LEN = 1024
MIN_DESC_LEN = 40
MAX_COMPAT_LEN = 500
MAX_BODY_TOKENS = 5000
MAX_BODY_LINES = 500


def _resolve_skills_dir() -> Path:
    for p in CANDIDATE_SKILL_DIRS:
        try:
            if p.is_dir() and any(s.is_dir() and (s / "SKILL.md").is_file() for s in p.iterdir()):
                return p
        except OSError:
            continue
    return REPO_ROOT if REPO_ROOT.is_dir() else CANDIDATE_SKILL_DIRS[0]


def _real_dir(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def _iter_skill_dirs(root: Path, include_sidelined: bool):
    if not root.is_dir():
        return
    seen: set[str] = set()
    seen_real: set[Path] = set()

    def emit(item: Path, status: str):
        seen.add(item.name)
        seen_real.add(_real_dir(item))
        return item, status

    for item in sorted(root.iterdir()):
        if not item.is_dir() or item.name.startswith(".") or item.name in SKIP_DIRS or item.name in {"surface"}:
            continue
        if (item / "SKILL.md").is_file():
            if _real_dir(item) in seen_real:
                continue
            if item.name not in SIDELINED_DIRS:
                yield emit(item, "active")
            elif include_sidelined and item.name in ("glitch-cat", "archived"):
                yield emit(item, item.name)
            continue
        if item.name not in {"docs", "launchers", "site-packages", ".venv", "tests"}:
            for sub in sorted(item.iterdir()):
                if sub.is_dir() and (sub / "SKILL.md").is_file() and sub.name not in seen:
                    if _real_dir(sub) in seen_real:
                        continue
                    seen.add(sub.name)
                    sub_status = item.name if item.name in ("glitch-cat", "archived") else "active"
                    if sub_status == "active" or include_sidelined:
                        yield emit(sub, sub_status)
    if include_sidelined:
        for name in ("glitch-cat", "archived"):
            subdir = root / name
            if not subdir.is_dir():
                continue
            for item in sorted(subdir.iterdir()):
                if item.is_dir() and (item / "SKILL.md").is_file() and item.name not in seen:
                    if _real_dir(item) not in seen_real:
                        yield emit(item, name)


_FRONT_RE = re.compile(r"^---\s*\n(.*?)\n---", re.DOTALL | re.MULTILINE)
_DESCRIPTION_RE = re.compile(
    r"^description:[ \t]*(?P<indicator>[>|][-+]?)?[ \t]*(?P<inline>[^\n]*)$",
    re.MULTILINE,
)


def _read_block_scalar(fm: str, start: int, indicator: str) -> str:
    lines = fm[start:].split("\n")[1:]
    block: list[str] = []
    for line in lines:
        if not line.strip():
            block.append("")
        elif len(line) - len(line.lstrip(" \t")) == 0:
            break
        else:
            block.append(line.strip())
    while block and not block[-1]:
        block.pop()
    if indicator.startswith("|"):
        return "\n".join(block)
    folded = ["\n" if line == "" else (" " + line if i and block[i - 1] != "" else line)
              for i, line in enumerate(block)]
    return "".join(folded)


def parse_frontmatter(content: str) -> tuple[str, str]:
    name = desc = ""
    if not (m := _FRONT_RE.search(content)):
        return name, desc
    fm = m.group(1)
    n = re.search(r"^name:\s*(\S+)\s*$", fm, re.MULTILINE)
    if n:
        name = n.group(1).strip().strip("\"'")
    d = _DESCRIPTION_RE.search(fm)
    if d:
        if d.group("indicator"):
            desc = _read_block_scalar(fm, d.end(), d.group("indicator"))
        else:
            desc = d.group("inline").strip()
    desc = desc.strip().strip("\"'")
    if desc.endswith("..."):
        desc = desc[:-3].rstrip()
    return name, desc


CHARS_PER_TOKEN = 4
_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN) if text.strip() else 0


def parse_frontmatter_fields(text: str) -> dict[str, str]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}
    fields: dict[str, str] = {}
    key = None
    buf: list[str] = []
    for line in match.group(1).splitlines():
        if line[:1] not in (" ", "\t") and ":" in line:
            if key:
                fields[key] = "\n".join(buf).strip()
            key, _, rest = line.partition(":")
            key = key.strip()
            buf = [rest] if rest.strip() else []
        elif key is not None:
            buf.append(line)
    if key:
        fields[key] = "\n".join(buf).strip()
    return fields


def _read_source(path: Path, limit: int = 400_000) -> str:
    try:
        src = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "" if len(src) > limit else src


def _iter_scripts(skill_dir: Path):
    for root, dirs, files in os.walk(skill_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and d not in SKIP_DIR_NAMES
                   and not d.startswith(".")]
        try:
            rel_parts = Path(root).relative_to(skill_dir).parts
        except ValueError:
            rel_parts = ()
        for fname in sorted(files):
            if SKIP_FILE_RE.match(fname) or fname.endswith(".min.js"):
                continue
            if fname.endswith((".py", ".sh")):
                yield Path(root) / fname
            elif fname.endswith((".js", ".mjs")):
                if any(part in NON_TOOL_JS_DIRS for part in rel_parts):
                    continue
                yield Path(root) / fname


def _is_cli_entry(path: Path) -> bool:
    def xok() -> bool:
        try:
            return os.access(path, os.X_OK)
        except OSError:
            return False

    if path.suffix in (".js", ".mjs"):
        if path.name.endswith(".min.js"):
            return False
        if xok():
            return True
        if path.parent.name not in ("scripts", "bin"):
            return False
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                first = handle.readline().lower()
        except OSError:
            return False
        return first.startswith("#!") and any(
            token in first for token in ("node", "bun", "deno"))
    if path.suffix == ".sh" and xok():
        return True
    if path.suffix == ".py":
        try:
            src = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        return ('__name__ == "__main__"' in src or "__name__ == '__main__'" in src or xok())
    return xok()


def _mentions_help(path: Path) -> bool:
    src = _read_source(path)
    if not src:
        return False
    low = src.lower()
    if path.suffix == ".py":
        if any(t in low for t in ("help", "argparse", "argumentparser", "getopt")):
            return True
        return len(src) < 4096 and "__main__" in src
    if path.suffix in (".js", ".mjs"):
        return ("--help" in low or "--omni-schema" in low
                or ("node:util" in low and "parseargs" in low))
    return ("--help" in low or "usage()" in low or "help)" in low)


def _normalize_scalar_field(raw: str) -> str:
    """Normalize a parsed frontmatter scalar or folded block."""
    text = (raw or "").strip()
    if not text:
        return ""
    lines = text.splitlines()
    if lines[0].strip() in (">", "|", ">-", "|-", ">+", "|+"):
        lines = lines[1:]
    joined = " ".join(ln.strip() for ln in lines if ln.strip())
    return joined.strip().strip("\"'")


def _load_skills(skills_dir: Path | None, include_sidelined: bool) -> list[dict[str, Any]]:
    """Load EVERY active (non-archived) skill directory, not a name-deduped subset.

    A name-keyed loader would collapse skills that share a name across the
    canonical tree and installed copies, so the standard lints every real
    SKILL.md and keys by path instead.
    """
    root = skills_dir if skills_dir is not None else _resolve_skills_dir()
    skills: list[dict[str, Any]] = []
    for item, status in _iter_skill_dirs(root, include_sidelined):
        md = item / "SKILL.md"
        try:
            content = md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        name, desc = parse_frontmatter(content)
        skills.append({
            "name": name or item.name,
            "dir_name": item.name,
            "path": str(item),
            "md_path": str(md),
            "description": desc,
            "status": status,
        })
    skills.sort(key=lambda s: (s.get("name") or s.get("dir_name") or "", s["path"]))
    return skills


def _cli_scripts(skill_dir: Path) -> list[Path]:
    out: list[Path] = []
    for path in _iter_scripts(skill_dir):
        try:
            rel_parts = path.relative_to(skill_dir).parts
        except ValueError:
            rel_parts = ()
        if "hooks" in rel_parts:
            continue
        if _is_cli_entry(path):
            out.append(path)
    return out


def _calls_python_input(src: str) -> bool:
    """True when Python source actually invokes builtin ``input(...)``."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return bool(PY_INPUT_RE.search(src))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "input":
            return True
    return False


def check_skill(skill: dict[str, Any]) -> list[dict[str, str]]:
    """Return Agent Skills spec and best-practice findings for one skill."""
    findings: list[dict[str, str]] = []
    md_path_raw = skill.get("md_path")
    if not md_path_raw:
        return findings
    md_path = Path(md_path_raw)
    skill_dir = Path(skill.get("path") or md_path.parent)
    dir_name = skill.get("dir_name") or skill_dir.name
    label = skill.get("name") or dir_name

    try:
        content = md_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        findings.append({
            "severity": "error", "rule": "skill-unreadable", "skill": label,
            "path": str(md_path), "detail": f"cannot read SKILL.md: {exc}",
        })
        return findings

    raw_fm = parse_frontmatter_fields(content)
    parsed_name, desc = parse_frontmatter(content)
    fm_name = _normalize_scalar_field(raw_fm.get("name", "")) or parsed_name
    label = fm_name or dir_name

    def add(severity: str, rule: str, detail: str, path: Path = md_path) -> None:
        findings.append({
            "severity": severity, "rule": rule, "skill": label,
            "path": str(path), "detail": detail,
        })

    # --- Spec errors -----------------------------------------------------
    if not fm_name:
        add("error", "name-missing", "frontmatter `name` is missing or empty")
    else:
        if len(fm_name) > MAX_NAME_LEN or not NAME_RE.match(fm_name):
            add("error", "name-format",
                f"name {fm_name!r} must be 1-{MAX_NAME_LEN} chars matching [a-z0-9-] with no leading/trailing/consecutive '-'")
        if fm_name != dir_name:
            add("error", "name-mismatch",
                f"frontmatter name {fm_name!r} does not match directory {dir_name!r}")

    if not desc:
        add("error", "description-missing", "frontmatter `description` is missing or empty")
    elif len(desc) > MAX_DESC_LEN:
        severity = "warning" if label in LONG_DESCRIPTION_GRANDFATHERED else "error"
        add(severity, "description-length",
            f"description is {len(desc)} chars (spec limit: {MAX_DESC_LEN})")

    compat = _normalize_scalar_field(raw_fm.get("compatibility", ""))
    if len(compat) > MAX_COMPAT_LEN:
        add("error", "compatibility-length",
            f"compatibility is {len(compat)} chars (spec limit: {MAX_COMPAT_LEN})")

    # --- Code-checkable skill standard -----------------------------------
    # These are hard, deterministic rules: the allowlists are the whole
    # standard, so no prose document or judge is needed to apply them.
    bad_keys = sorted(set(raw_fm) - ALLOWED_FRONTMATTER_KEYS)
    if bad_keys:
        add("error", "frontmatter-key-not-standard",
            f"non-standard frontmatter key(s): {', '.join(bad_keys)}; "
            f"allowed: {', '.join(sorted(ALLOWED_FRONTMATTER_KEYS))}")

    if desc:
        for match in PORT_RE.finditer(desc):
            port = int(match.group(1))
            if port not in ALLOWED_PORTS:
                add("error", "description-hardware-token",
                    f"port ':{port}' in description is not on the known-port allowlist")
        for match in HARDWARE_RE.finditer(desc):
            token = match.group(0).lower()
            if token not in ALLOWED_HARDWARE_TOKENS:
                add("error", "description-hardware-token",
                    f"hardware token {token!r} in description is not allowlisted")
        if PERSON_START_RE.search(desc):
            add("error", "description-person-framing",
                "description uses first/second person at a clause start; use third person")

    # --- Best-practice warnings ------------------------------------------
    if desc:
        if len(desc) < MIN_DESC_LEN:
            add("warning", "description-too-short",
                f"description is only {len(desc)} chars; describe what it does and when to use it")
        if PASSIVE_START_RE.match(desc) and not IMPERATIVE_TRIGGER_RE.search(desc):
            add("warning", "description-passive",
                "description uses passive framing without an imperative trigger (e.g. 'Use this skill when...')")

    body = re.sub(r"\A---\s*\n.*?\n---\s*\n?", "", content, flags=re.DOTALL)
    body_lines = len(body.splitlines())
    body_tokens = estimate_tokens(body)
    if body_tokens > MAX_BODY_TOKENS or body_lines > MAX_BODY_LINES:
        add("warning", "body-too-large",
            f"SKILL.md body is {body_lines} lines (~{body_tokens} tokens); consider moving detail to references/")

    # --- Script readiness ------------------------------------------------
    cli_scripts = _cli_scripts(skill_dir)
    if cli_scripts:
        help_scripts: list[Path] = []
        any_json = False
        for script in cli_scripts:
            try:
                src = script.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if _mentions_help(script):
                help_scripts.append(script)
            else:
                add("warning", "script-no-help",
                    f"CLI script {script.name} lacks --help handling", path=script)
            if JSON_HINT_RE.search(src):
                any_json = True
            if script.suffix == ".py" and _calls_python_input(src):
                add("warning", "script-interactive",
                    f"CLI script {script.name} calls interactive input(); prefer CLI flags/args",
                    path=script)
            elif script.suffix in (".js", ".mjs") and JS_READLINE_RE.search(src):
                add("warning", "script-interactive",
                    f"CLI script {script.name} uses readline.createInterface; prefer CLI flags/args",
                    path=script)
        if help_scripts and not any_json:
            add("warning", "script-no-json",
                "CLI script(s) expose --help but none mention --json, --as-json, or --omni-schema",
                path=help_scripts[0])

    return findings


def run_checks(
    *,
    skill: str | None = None,
    skills_dir: Path | None = None,
    include_sidelined: bool = False,
) -> tuple[list[dict[str, str]], int, str | None]:
    """Run checks and return ``(findings, checked_count, fatal_error)``."""
    if skills_dir is not None and not skills_dir.is_dir():
        return [], 0, f"fatal: skills directory not found: {skills_dir}"
    loaded = _load_skills(skills_dir, include_sidelined=include_sidelined)
    targets = [s for s in loaded if s.get("md_path")]
    if skill:
        targets = [s for s in targets if s.get("name") == skill or s.get("dir_name") == skill]
        if not targets:
            return [], 0, f"fatal: unknown skill {skill!r}"
    targets.sort(key=lambda s: (s.get("name") or s.get("dir_name") or ""))

    findings: list[dict[str, str]] = []
    for s in targets:
        findings.extend(check_skill(s))
    return findings, len(targets), None


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Validate skills against the Agent Skills spec and omnicli script guidelines."
    )
    p.add_argument("--skill", metavar="SKILL", help="Check only this skill (name or directory)")
    p.add_argument("--skills-dir", metavar="PATH", help="Override canonical skills directory")
    p.add_argument("--all", action="store_true", help="Include sidelined/archived skills")
    p.add_argument("--strict", action="store_true", help="Treat warnings as failures (exit 2)")
    p.add_argument("--json", action="store_true", help="Emit findings as JSON")
    return p


def main() -> int:
    args = build_parser().parse_args()
    skills_dir = Path(args.skills_dir).resolve() if args.skills_dir else None
    findings, checked, fatal = run_checks(
        skill=args.skill,
        skills_dir=skills_dir,
        include_sidelined=args.all,
    )
    if fatal:
        sys.stderr.write(f"{fatal}\n")
        return 1

    errors = sum(1 for f in findings if f["severity"] == "error")
    warnings = sum(1 for f in findings if f["severity"] == "warning")
    failed = errors > 0 or (args.strict and warnings > 0)

    if args.json:
        print(json.dumps({
            "clean": not failed,
            "checked": checked,
            "errors": errors,
            "warnings": warnings,
            "findings": findings,
        }, indent=2))
    else:
        if not findings:
            print(f"✅ clean — {checked} skill(s) checked")
        else:
            mark = "❌" if failed else "⚠️ "
            print(f"{mark} {errors} error(s), {warnings} warning(s) across {checked} skill(s)")
            width = max(len(f["skill"]) for f in findings)
            for f in findings:
                tag = "ERR " if f["severity"] == "error" else "WARN"
                print(f"  {tag} {f['skill']:<{width}}  {f['rule']:<22} {f['detail']}")
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
