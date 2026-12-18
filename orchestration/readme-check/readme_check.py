#!/usr/bin/env python3
"""Config-driven README drift checker for any repo.

Generic core extracted from the my-agent-skills gate: every scanned file
must open with a short H1, contain no broken relative links and no
machine-local absolute paths. An opt-in skills profile additionally
requires a README per marker dir (SKILL.md), per domain, linked domain
table rows (one-way or two-way), a marker link from each skill README,
and domain mentions in the root README. All policy lives in the
consumer repo's readme-check.json; this file holds no repo constants.

Exit codes: 0 clean (or any result with --observe), 1 violations, 2 fatal.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
import urllib.parse
from pathlib import Path

SKIP_SCHEMES = ("http://", "https://", "mailto:", "data:", "tel:")
LINK_RE = re.compile(r"\]\(([^)]*)\)")
REF_DEF_RE = re.compile(r"^[ \t]{0,3}\[(?!\^)[^\]]+\]:[ \t]*(\S+)", re.MULTILINE)
HTML_HREF_RE = re.compile(r"""<a\s[^>]*href=(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
MAX_DEPTH = 32

DEFAULT_SKIP_DIRS = (".venv", "venv", "node_modules", "surface", ".pytest_cache", "__pycache__")
DEFAULT_PRUNE_COMPONENTS = ("archived",)


def default_abs_patterns() -> list[str]:
    return [r"/home/{user}\b", r"/run/media/{user}\b"]


def normalize_config(raw: dict, config_dir: Path) -> dict:
    user = getpass.getuser()
    cfg = {
        "scan_files": list(raw.get("scan_files", ["README.md"])),
        "skip_dirs": frozenset(raw.get("skip_dirs", DEFAULT_SKIP_DIRS)),
        "prune_components": frozenset(raw.get("prune_components", DEFAULT_PRUNE_COMPONENTS)),
        "h1_max_chars": int(raw.get("h1_max_chars", 140)),
        "require_h1": bool(raw.get("require_h1", True)),
        "require_root_readme": bool(raw.get("require_root_readme", False)),
    }
    extra = [p.replace("{user}", re.escape(user)) for p in raw.get("abs_path_patterns", [])]
    if raw.get("abs_patterns_mode", "extend") == "replace":
        patterns = extra
    else:
        patterns = [p.replace("{user}", re.escape(user)) for p in default_abs_patterns()] + extra
    cfg["abs_path_patterns"] = [re.compile(p) for p in patterns]
    skills = raw.get("skills") or {}
    cfg["skills"] = {
        "enabled": bool(skills.get("enabled", False)),
        "marker": skills.get("marker", "SKILL.md"),
        "domains": skills.get("domains"),
        "require_marker_link": bool(skills.get("require_marker_link", False)),
        "domain_table_mode": skills.get("domain_table_mode", "off"),
        "root_domain_mention": bool(skills.get("root_domain_mention", False)),
        "non_skill_row_allowlist": frozenset(skills.get("non_skill_row_allowlist", [])),
    }
    root = raw.get("root")
    cfg["root"] = (config_dir / root) if root else config_dir
    return cfg


def walk_tree(root: Path, cfg: dict) -> tuple[list[Path], list[Path]]:
    scan = set(cfg["scan_files"])
    marker = cfg["skills"]["marker"] if cfg["skills"]["enabled"] else None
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
            if d not in cfg["skip_dirs"]
            and d not in cfg["prune_components"]
            and not d.startswith(".")
        )
        if depth >= MAX_DEPTH:
            dirnames[:] = []
        if marker and marker in filenames:
            real = base.resolve()
            if real not in seen_real:
                seen_real.add(real)
                skills.append(base)
        for name in filenames:
            if name in scan:
                readmes.append(base / name)
    skills.sort()
    readmes.sort()
    return skills, readmes


def rel(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def derive_domains(root: Path, skills: list[Path]) -> list[str]:
    domains = set()
    for skill_dir in skills:
        parts = skill_dir.relative_to(root).parts
        if len(parts) == 2:
            domains.add(parts[0])
    return sorted(domains)


def link_targets(text: str) -> list[str]:
    return (
        LINK_RE.findall(text)
        + REF_DEF_RE.findall(text)
        + [a or b for a, b in HTML_HREF_RE.findall(text)]
    )


def resolves_to(readme: Path, target: str, wanted: Path) -> bool:
    raw = target.strip()
    if raw.startswith("#") or raw.lower().startswith(SKIP_SCHEMES) or not raw:
        return False
    inner = raw.split()[0].strip("<>")
    path_part = urllib.parse.unquote(inner.split("#")[0])
    if not path_part or path_part.startswith("/"):
        return False
    return (readme.parent / path_part).resolve() == wanted.resolve()


def check(root: Path, cfg: dict) -> tuple[list[tuple[str, str, str]], list[Path], list[Path], list[str]]:
    findings: list[tuple[str, str, str]] = []
    skills, readmes = walk_tree(root, cfg)
    scfg = cfg["skills"]
    domains: list[str] = []
    if scfg["enabled"]:
        domains = list(scfg["domains"]) if scfg["domains"] is not None else derive_domains(root, skills)

    if cfg["require_root_readme"] and not (root / "README.md").is_file():
        findings.append(("missing-root-readme", "README.md", "repo root has no README.md"))

    for skill_dir in skills:
        sreadme = skill_dir / "README.md"
        if not sreadme.is_file():
            findings.append(
                ("missing-skill-readme", rel(root, skill_dir), "skill dir has no README.md")
            )
        elif scfg["require_marker_link"]:
            text = sreadme.read_text(encoding="utf-8", errors="ignore")
            marker_path = skill_dir / scfg["marker"]
            if not any(resolves_to(sreadme, t, marker_path) for t in LINK_RE.findall(text)):
                findings.append(
                    (
                        "skill-readme-missing-marker-link",
                        rel(root, sreadme),
                        f"skill README does not link ./{scfg['marker']}",
                    )
                )

    for domain in domains:
        if not (root / domain / "README.md").is_file():
            findings.append(("missing-domain-readme", domain, "domain has no README.md"))

    if scfg["enabled"] and scfg["domain_table_mode"] in ("one_way", "two_way"):
        for domain in domains:
            dpath = root / domain
            dreadme = dpath / "README.md"
            if not dreadme.is_file():
                continue
            try:
                dtext = dreadme.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            linked = {
                target.strip().split("#")[0][2:].split("/")[0]
                for target in LINK_RE.findall(dtext)
                if target.strip().startswith("./")
            }
            direct = {
                s.name: s for s in skills if s.parent == dpath
            }
            for name, skill_dir in sorted(direct.items()):
                if name not in linked:
                    findings.append(
                        (
                            "missing-domain-table-row",
                            rel(root, skill_dir),
                            f"direct-child skill not linked from {domain}/README.md",
                        )
                    )
            if scfg["domain_table_mode"] == "two_way":
                for name in sorted(linked - set(direct) - set(scfg["non_skill_row_allowlist"])):
                    target = dpath / name
                    if target.is_dir() and not (target / scfg["marker"]).is_file():
                        findings.append(
                            (
                                "stale-domain-table-row",
                                f"{domain}/README.md",
                                f"row ./{name} exists on disk but is not a skill (no {scfg['marker']})",
                            )
                        )

    if scfg["enabled"] and scfg["root_domain_mention"]:
        rreadme = root / "README.md"
        if rreadme.is_file():
            rtext = rreadme.read_text(encoding="utf-8", errors="ignore")
            for domain in domains:
                if f"{domain}/" not in rtext:
                    findings.append(
                        (
                            "missing-root-domain-mention",
                            "README.md",
                            f"root README never mentions {domain}/",
                        )
                    )

    for readme in readmes:
        where = rel(root, readme)
        try:
            text = readme.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(("unreadable-readme", where, str(exc)))
            continue
        lines = text.splitlines()
        if cfg["require_h1"]:
            first = next((ln for ln in lines if ln.strip()), "")
            if not first.startswith("# "):
                findings.append(("missing-h1", where, "first non-empty line is not an H1"))
            elif len(first) > cfg["h1_max_chars"]:
                findings.append(
                    (
                        "h1-too-long",
                        where,
                        f"H1 is {len(first)} chars (max {cfg['h1_max_chars']})",
                    )
                )
        for lineno, line in enumerate(lines, 1):
            for pattern in cfg["abs_path_patterns"]:
                hit = pattern.search(line)
                if hit:
                    findings.append(
                        ("absolute-local-path", where, f"line {lineno}: {hit.group(0)!r}")
                    )
                    break
        for target in link_targets(text):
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
    return findings, skills, readmes, domains


def emit(findings, skills, readmes, domains, observe: bool, as_json: bool) -> int:
    if as_json:
        payload = {
            "ok": not findings or observe,
            "findings": [
                {"code": code, "where": where, "detail": detail}
                for code, where, detail in findings
            ],
            "readmes": len(readmes),
            "skills": len(skills),
            "domains": domains,
        }
        print(json.dumps(payload, indent=2))
        return 0 if (not findings or observe) else 1
    label = "WARN" if observe else "FAIL"
    for name, where, detail in findings:
        print(f"{label} {name} {where} {detail}")
    if findings:
        tag = "OBSERVE" if observe else "FAILURES"
        print(
            f"{tag}: {len(findings)} finding(s) across "
            f"{len(readmes)} readmes, {len(skills)} skills, {len(domains)} domains"
        )
        return 0 if observe else 1
    print(
        f"OK readmes: {len(readmes)} readmes, {len(skills)} skills, {len(domains)} domains"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=None, help="readme-check.json (default: ./readme-check.json if present, else plain profile)")
    parser.add_argument("--root", type=Path, default=None, help="repo root (default: config dir, else cwd)")
    parser.add_argument("--observe", action="store_true", help="report findings as WARN and always exit 0 (calibration mode)")
    parser.add_argument("--json", action="store_true", help="emit findings as JSON")
    args = parser.parse_args(argv)

    config_path = args.config
    if config_path is None:
        candidate = Path.cwd() / "readme-check.json"
        if candidate.is_file():
            config_path = candidate
    if config_path is not None:
        config_path = config_path.resolve()
        if not config_path.is_file():
            print(f"FATAL: config is not a file: {config_path}", file=sys.stderr)
            return 2
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"FATAL: unreadable config {config_path}: {exc}", file=sys.stderr)
            return 2
        cfg = normalize_config(raw, config_path.parent)
    else:
        raw = {}
        cfg = normalize_config(raw, Path.cwd())

    root = (args.root or cfg["root"]).resolve()
    if not root.is_dir():
        print(f"FATAL: root is not a directory: {root}", file=sys.stderr)
        return 2
    findings, skills, readmes, domains = check(root, cfg)
    return emit(findings, skills, readmes, domains, args.observe, args.json)


if __name__ == "__main__":
    sys.exit(main())
