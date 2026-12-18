#!/usr/bin/env python3
"""hook_audit.py — inventory + conflict gate for guard-hooks hook writers.

Lists, per git hook point (pre-commit / commit-msg / pre-push), who writes
that hook (the ``hooks/*`` templates, the ``scripts/guard.py`` installer, the
Rust installer in ``guard-rs/src/main.rs``) and the relevant ``config.json``
lists, then reports conflicts. A conflict is any of:

a. governance-critical names ({AGENTS.md, CONTEXT.md, ports.json, ports.py})
   missing from ``config.json`` ``protected_files`` (subset rule; the
   KeepMD asymmetry vs the path tiers is intentional and never flagged);
b. unconditional overwrite: an installer writes a hook file with no
   existence/content guard for that hook point;
c. a hardcoded absolute path (``/run/media/`` or ``/home/``) inside the
   python installer's body;
d. ``--comments`` defined for ``install-git-hook`` in the python argparse
   but not passed at the ``install_git_hook(...)`` dispatch call;
e. SKILL.md claiming (frontmatter compatibility line, or an install-
   description line) that an installer provides a pre-push hook while
   neither installer writes one.

Detectors (b)-(e) are documented source scans of the installer function
bodies — no markdown parsing, no execution:

- Function bodies are extracted textually (python: ``ast`` source segment
  of the ``def``, falling back to the indentation block; Rust: balanced
  braces from the first ``{``, string/comment aware).
- (b) A write call (``.write_text(`` / ``fs::write(``) is attributed to a
  hook point by the hook name nearest the write call, and counts as *guarded*
  only if, in the text preceding that write inside the installer body,
  there is a guard referencing the same hook point: an existence test
  (``exists()`` / ``is_file()``) plus a content read (``read_text`` /
  ``read_to_string``). A write with no such preceding guard is an
  unconditional-overwrite conflict, reported per implementation and
  per hook point.
- (c) Regex search of the python installer body only.
- (d) All non-``def`` ``install_git_hook(`` call sites in guard.py are
  checked for a ``comments`` argument.
- (e) Only the SKILL.md frontmatter and same-line install descriptions are
  treated as claims; negated lines ("never", "no installer", ...) are not
  claims, and SKILL.md legitimately mentions an existing pre-push hook
  elsewhere (e.g. the scoped ``hooks/pre-commit`` keeps it running) — that
  is not an installer claim. A "write" of pre-push is a ``"pre-push"``
  string target inside either installer body.

Usage:
    hook_audit.py [--root DIR] [--json]

Exit codes: 0 = no conflicts, 1 = conflicts found, 2 = usage error.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

GOVERNANCE_CRITICAL = ["AGENTS.md", "CONTEXT.md", "ports.json", "ports.py"]
HOOK_POINTS = ["pre-commit", "commit-msg", "pre-push"]

ABS_PATH_RE = re.compile(r"/(?:run/media|home)/")


def extract_python_function(text: str, name: str) -> str:
    """Return the source text of ``def <name>(...)`` incl. its body.

    ``ast`` first (indentation breaks on multiline strings whose content
    sits at column 0); indentation block as fallback for unparseable text.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        tree = None
    if tree is not None:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
                segment = ast.get_source_segment(text, node)
                if segment:
                    return segment
    lines = text.splitlines()
    start = None
    def_indent = 0
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)def\s+" + re.escape(name) + r"\s*\(", line)
        if m:
            start = i
            def_indent = len(m.group(1))
            break
    if start is None:
        return ""
    body = [lines[start]]
    for line in lines[start + 1 :]:
        if not line.strip():
            body.append(line)
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= def_indent:
            break
        body.append(line)
    return "\n".join(body)


def extract_rust_function(text: str, name: str) -> str:
    """Return ``fn <name>(...) { ... }`` via a string/comment-aware brace scan."""
    m = re.search(r"\bfn\s+" + re.escape(name) + r"\s*\(", text)
    if not m:
        return ""
    start = m.start()
    i = text.find("{", m.end())
    if i < 0:
        return text[start:]
    depth = 0
    n = len(text)
    while i < n:
        c = text[i]
        two = text[i : i + 2]
        if two == "//":
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if two == "/*":
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c == "r" and text[i + 1 : i + 2] in ('"', "#"):
            hashes = 0
            j = i + 1
            while j < n and text[j] == "#":
                hashes += 1
                j += 1
            if j < n and text[j] == '"':
                endmark = '"' + "#" * hashes
                j = text.find(endmark, j + 1)
                i = n if j < 0 else j + len(endmark)
                continue
        if c == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
            i += 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
        i += 1
    return text[start:]


POINT_TOKEN_RE = re.compile(r"pre[-_]commit|commit[-_]msg|pre[-_]push")


def find_writes(body: str, write_re: re.Pattern) -> list[dict]:
    """Each write call in *body*, attributed to the nearest hook-point token.

    Attribution window: 400 chars before to 200 chars after the write call;
    the token closest to the call wins (``pre_commit_file.write_text(`` and
    ``fs::write(&pre_commit_file, ...)`` both resolve this way). The guard
    window is the 2000 characters before the write.
    """
    writes = []
    for m in write_re.finditer(body):
        lo = max(0, m.start() - 400)
        hi = min(len(body), m.end() + 200)
        best_point, best_dist = None, None
        for tm in POINT_TOKEN_RE.finditer(body, lo, hi):
            if tm.end() <= m.start():
                dist = m.start() - tm.end()
            elif tm.start() >= m.end():
                dist = tm.start() - m.end()
            else:
                dist = 0
            if best_dist is None or dist < best_dist:
                best_dist = dist
                best_point = tm.group(0).replace("_", "-")
        point = best_point
        window = body[max(0, m.start() - 2000) : m.start()]
        guarded = False
        if point:
            stem = point.replace("-", "[_-]")
            has_existence = re.search(stem + r"[^\n;]*\.(?:exists\(\)|is_file\(\))", window) or re.search(
                r"(?:exists\(\)|is_file\(\))[^\n;]*" + stem, window
            )
            has_read = re.search(stem + r"[^\n;]*(?:read_text|read_to_string)", window) or re.search(
                r"(?:read_text|read_to_string)[^\n;]*" + stem, window
            )
            guarded = bool(has_existence and has_read)
        writes.append({"point": point, "guarded": guarded, "offset": m.start()})
    return writes


def python_dispatch_passes_comments(text: str) -> bool | None:
    """None if no call site; else True iff every call site passes comments."""
    found = []
    for m in re.finditer(r"install_git_hook\s*\(", text):
        if text[max(0, m.start() - 4) : m.start()].rstrip().endswith("def"):
            continue
        depth = 0
        i = m.end() - 1
        start = i
        while i < len(text):
            if text[i] == "(":
                depth += 1
            elif text[i] == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        found.append(text[start : i + 1])
    if not found:
        return None
    return all("comments" in call for call in found)


def skill_claims_pre_push(skill_text: str) -> str | None:
    """Heuristic claim detector, scoped per the module docstring (e)."""
    lines = skill_text.splitlines()
    negated = ("never", "no installer", "does not", "is not written", "not written", "no pre-push")
    in_frontmatter = False
    seen_first_fence = False
    for idx, line in enumerate(lines):
        if line.strip() == "---":
            if not seen_first_fence:
                seen_first_fence = True
                in_frontmatter = True
                continue
            in_frontmatter = False
        low = line.lower()
        if "pre-push" not in low:
            continue
        if any(neg in low for neg in negated):
            continue
        if in_frontmatter and ("install" in low or "hook" in low):
            return f"SKILL.md:{idx + 1}: {line.strip()}"
        if re.search(r"install[^\n]*pre-push|pre-push[^\n]*install", low):
            return f"SKILL.md:{idx + 1}: {line.strip()}"
    return None


def audit(root: Path) -> dict:
    conflicts: list[dict] = []

    def conflict(cid: str, detail: str) -> None:
        conflicts.append({"id": cid, "detail": detail})

    config_path = root / "config.json"
    protected_files: list = []
    path_tiers: list = []
    if config_path.is_file():
        try:
            cfg = json.loads(config_path.read_text(encoding="utf-8"))
        except Exception as exc:
            cfg = {}
            conflict("config-unreadable", f"config.json: cannot parse ({exc})")
        protected_files = list(cfg.get("protected_files", []))
        path_tiers = list(cfg.get("path_tiers", []))
    else:
        conflict("config-missing", f"config.json not found under {root}")

    missing_gov = [n for n in GOVERNANCE_CRITICAL if n not in protected_files]
    for name in missing_gov:
        conflict(
            f"governance-critical-missing:{name}",
            f"{name} is in the protected path tier but missing from config.json protected_files",
        )

    tier_protected: list = []
    for tier in path_tiers:
        if tier.get("name") == "protected":
            tier_protected = list(tier.get("match", []))

    bodies: dict[str, str] = {}
    py_path = root / "scripts" / "guard.py"
    py_text = py_path.read_text(encoding="utf-8", errors="replace") if py_path.is_file() else ""
    if py_text:
        bodies["guard.py"] = extract_python_function(py_text, "install_git_hook")
    else:
        conflict("installer-missing:scripts/guard.py", "scripts/guard.py not found; cannot audit its installer")

    rs_path = root / "guard-rs" / "src" / "main.rs"
    rs_text = rs_path.read_text(encoding="utf-8", errors="replace") if rs_path.is_file() else ""
    if rs_text:
        bodies["main.rs"] = extract_rust_function(rs_text, "install_git_hook")
    else:
        conflict("installer-missing:guard-rs/src/main.rs", "guard-rs/src/main.rs not found; cannot audit its installer")

    write_res = {
        "guard.py": re.compile(r"\.write_text\s*\("),
        "main.rs": re.compile(r"fs::write\s*\("),
    }
    writers: dict[str, list[str]] = {p: [] for p in HOOK_POINTS}
    for point in HOOK_POINTS:
        if (root / "hooks" / point).is_file():
            writers[point].append(f"hooks/{point} (template)")

    installer_write_points: dict[str, set] = {}
    for label, body in bodies.items():
        points = set()
        for w in find_writes(body, write_res[label]):
            if w["point"]:
                points.add(w["point"])
                writers[w["point"]].append(f"{label} install_git_hook")
                if not w["guarded"]:
                    conflict(
                        f"unconditional-overwrite:{label}:{w['point']}",
                        f"{label} installer writes {w['point']} with no existence/content guard before the write",
                    )
            else:
                conflict(
                    f"unclassified-write:{label}",
                    f"{label} installer has a hook write that mentions no hook point name",
                )
        if re.search(r"""["']pre-push["']""", body):
            points.add("pre-push")
            if f"{label} install_git_hook" not in writers["pre-push"]:
                writers["pre-push"].append(f"{label} install_git_hook")
        installer_write_points[label] = points

    py_body = bodies.get("guard.py", "")
    m = ABS_PATH_RE.search(py_body)
    if m:
        conflict(
            "hardcoded-absolute-path:guard.py",
            f"python installer body contains hardcoded absolute path fragment '{m.group(0)}...'",
        )

    if py_text:
        defines_comments = 'add_argument("--comments"' in py_text or "add_argument('--comments'" in py_text
        if defines_comments:
            passes = python_dispatch_passes_comments(py_text)
            if passes is not True:
                conflict(
                    "comments-parsed-not-passed:guard.py",
                    "guard.py defines --comments for install-git-hook but the install_git_hook dispatch call does not pass comments=",
                )

    skill_path = root / "SKILL.md"
    if skill_path.is_file():
        claim = skill_claims_pre_push(skill_path.read_text(encoding="utf-8", errors="replace"))
        written = any("pre-push" in pts for pts in installer_write_points.values())
        if claim and not written:
            conflict(
                "pre-push-claimed-not-written",
                f"SKILL.md claims an installer-provided pre-push hook ({claim}) but neither installer writes pre-push",
            )
    else:
        conflict("skill-missing", "SKILL.md not found; cannot audit installer claims")

    return {
        "root": str(root),
        "ok": not conflicts,
        "inventory": {
            "hook_points": {p: {"writers": writers[p]} for p in HOOK_POINTS},
            "config": {
                "protected_files": protected_files,
                "path_tiers_protected": tier_protected,
                "path_tiers": path_tiers,
                "governance_critical": GOVERNANCE_CRITICAL,
                "missing_governance_critical": missing_gov,
            },
        },
        "conflicts": conflicts,
    }


def report(result: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
        return
    inv = result["inventory"]
    print(f"hook_audit: root={result['root']}")
    print(f"config protected_files: {inv['config']['protected_files']}")
    print(f"config path_tiers[protected]: {inv['config']['path_tiers_protected']}")
    for point in HOOK_POINTS:
        ws = inv["hook_points"][point]["writers"]
        print(f"hook point {point}: writers: {', '.join(ws) if ws else '(none)'}")
    if result["conflicts"]:
        print(f"conflicts ({len(result['conflicts'])}):")
        for c in result["conflicts"]:
            print(f"  - {c['id']}: {c['detail']}", file=sys.stderr)
        print(f"hook_audit: FAIL — {len(result['conflicts'])} conflict(s)", file=sys.stderr)
    else:
        print("hook_audit: OK — no conflicts")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hook_audit.py",
        description="Inventory guard-hooks hook writers and report hook/config conflicts.",
    )
    parser.add_argument(
        "--root",
        default=None,
        metavar="DIR",
        help="skill root to audit (default: parent of scripts/, i.e. this skill dir)",
    )
    parser.add_argument("--json", action="store_true", help="emit one JSON object {root, ok, inventory, conflicts}")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    if not root.is_dir():
        print(f"hook_audit: error: no such directory: {root}", file=sys.stderr)
        return 2

    result = audit(root)
    report(result, args.json)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
