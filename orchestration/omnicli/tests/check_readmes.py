#!/usr/bin/env python3
"""Lint the public README face of this checkout.

Every active skill directory (one holding SKILL.md) and every skill domain
must carry a sibling README.md landing page; every README.md in the tree
must open with a short H1, contain no broken relative links, and contain no
machine-local absolute paths. DOMAINS pins the six skill-grouping top-level
dirs; launchers/ and pages/ hold no skills so they are not pinned. The
filesystem walk is the scope (not the git
index) so the gate works on a dirty tree mid-batch; generated and vendored
trees (surface/, .venv, node_modules, dot-dirs) and any `archived` subtree
at any depth are pruned.

Exit codes: 0 clean (or any result with --observe), 1 violations, 2 fatal.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import urllib.parse
from pathlib import Path

SKIP_DIRS = frozenset(
    {
        ".venv",
        "venv",
        "node_modules",
        "surface",
        ".pytest_cache",
        "__pycache__",
    }
)
DOMAINS = ("academic", "engineering", "glitch-cat", "hardware", "multimodal", "orchestration")
ABS_PATTERNS = (
    re.compile(r"/home/rodri\b"),
    re.compile(r"/run/media/rodri\b"),
    re.compile(r"~/\.gemini/config/skills"),
    re.compile(r"~/\.pi/agent/skills"),
    re.compile(r"(?:\$HOME|/home/\$USER)/\.(?:gemini/config|pi/agent)/skills"),
)
LINK_RE = re.compile(r"\]\(([^)]*)\)")
REF_DEF_RE = re.compile(r"^[ \t]{0,3}\[(?!\^)[^\]]+\]:[ \t]*(\S+)", re.MULTILINE)
HTML_HREF_RE = re.compile(r"""<a\s[^>]*href=(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
SKIP_SCHEMES = ("http://", "https://", "mailto:", "data:", "tel:")
MAX_DEPTH = 32
H1_MAX_CHARS = 140


def default_root() -> Path:
    return Path(__file__).resolve().parents[3]


def walk_tree(root: Path) -> tuple[list[Path], list[Path]]:
    """Return (skill dirs, README paths) under root, pruned per the header."""
    skills: list[Path] = []
    readmes: list[Path] = []
    seen_real: set[Path] = set()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        try:
            depth = len(base.relative_to(root).parts)
        except ValueError:
            depth = MAX_DEPTH + 1
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in SKIP_DIRS and d != "archived" and not d.startswith(".")
        )
        if depth >= MAX_DEPTH:
            dirnames[:] = []
        if "SKILL.md" in filenames:
            real = base.resolve()
            if real not in seen_real:
                seen_real.add(real)
                skills.append(base)
        if "README.md" in filenames:
            readmes.append(base / "README.md")
    skills.sort()
    readmes.sort()
    return skills, readmes


def rel(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def check(root: Path) -> tuple[list[tuple[str, str, str]], list[Path], list[Path]]:
    findings: list[tuple[str, str, str]] = []
    skills, readmes = walk_tree(root)

    for skill_dir in skills:
        if not (skill_dir / "README.md").is_file():
            findings.append(
                ("missing-skill-readme", rel(root, skill_dir), "skill dir has no README.md")
            )
    for domain in DOMAINS:
        if not (root / domain / "README.md").is_file():
            findings.append(
                ("missing-domain-readme", domain, "domain has no README.md")
            )

    for readme in readmes:
        where = rel(root, readme)
        try:
            text = readme.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(("unreadable-readme", where, str(exc)))
            continue
        lines = text.splitlines()
        first = next((ln for ln in lines if ln.strip()), "")
        if not first.startswith("# "):
            findings.append(("missing-h1", where, "first non-empty line is not an H1"))
        elif len(first) > H1_MAX_CHARS:
            findings.append(
                ("h1-too-long", where, f"H1 is {len(first)} chars (max {H1_MAX_CHARS})")
            )
        for lineno, line in enumerate(lines, 1):
            for pattern in ABS_PATTERNS:
                hit = pattern.search(line)
                if hit:
                    findings.append(
                        (
                            "absolute-local-path",
                            where,
                            f"line {lineno}: {hit.group(0)!r}",
                        )
                    )
                    break
        targets = (
            LINK_RE.findall(text)
            + REF_DEF_RE.findall(text)
            + [a or b for a, b in HTML_HREF_RE.findall(text)]
        )
        for target in targets:
            raw = target.strip()
            if raw.startswith("#") or raw.lower().startswith(SKIP_SCHEMES):
                continue
            if not raw:
                findings.append(("broken-relative-link", where, "empty link target"))
                continue
            inner = raw.split()[0].strip("<>")
            path_part = urllib.parse.unquote(inner.split("#")[0])
            if not path_part:
                findings.append(
                    ("broken-relative-link", where, f"empty link target {raw!r}")
                )
                continue
            if path_part.startswith("/"):
                findings.append(
                    ("broken-relative-link", where, f"absolute link target {inner!r}")
                )
                continue
            if not (readme.parent / path_part).exists():
                findings.append(
                    ("broken-relative-link", where, f"target {inner!r} does not exist")
                )
    return findings, skills, readmes


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=default_root())
    parser.add_argument(
        "--observe",
        action="store_true",
        help="report findings as WARN and always exit 0 (calibration mode)",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if not root.is_dir():
        print(f"FATAL: root is not a directory: {root}", file=sys.stderr)
        return 2
    findings, skills, readmes = check(root)
    label = "WARN" if args.observe else "FAIL"
    for name, where, detail in findings:
        print(f"{label} {name} {where} {detail}")
    if findings:
        tag = "OBSERVE" if args.observe else "FAILURES"
        print(
            f"{tag}: {len(findings)} finding(s) across "
            f"{len(readmes)} readmes, {len(skills)} skills, {len(DOMAINS)} domains"
        )
        return 0 if args.observe else 1
    print(f"OK readmes: {len(readmes)} readmes, {len(skills)} skills, {len(DOMAINS)} domains")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
