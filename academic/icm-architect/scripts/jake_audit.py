#!/usr/bin/env python3
"""Jake-mode delivery-factory lint over an ICM workspace.

    python3 jake_audit.py [WORKSPACE] [--json]

WORKSPACE defaults to the current directory. Standard library only.

Checks the calls in references/jake-mode.md that a script can check:
  entry       root AGENTS.md exists (error) and stays a small map (warn over 60 lines);
              CLAUDE.md / GEMINI.md stay one-line pointers, never a second copy.
  borrow      a contract that builds an automation/agent layer (cron, custom email
              automation, deployed service) with no connector/MCP named anywhere in
              the file: borrow the harness primitive instead (jake-mode section 3).
  taste       a non-root CONTEXT.md with no ## Check naming a person, or a check that
              only passes/fails with nobody reading the draft: where quality is
              relative, name the opinion-injection point (jake-mode section 5).
  sync        info only: the workspace is not under a known file-sync root
              (Google Drive, OneDrive, Dropbox); share by sync before building a
              platform (jake-mode section 4).

Exit codes: 0 pass (warnings allowed), 1 an error finding, 2 invalid arguments.
Human findings go to stdout; --json writes one object to stdout instead.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ENTRY_MAX_LINES = 60
SKIP_DIRS = {".git", "node_modules", "_archive", "_templates", "__pycache__", "visuals"}
POINTERS = ("CLAUDE.md", "GEMINI.md")
AUTOMATION = re.compile(
    r"\bcron\b|custom\s+(?:email|automation)|automation\s+service|"
    r"deployed?\s+service|deploy\s+a\s+service|email\s+agent|automation\s+agent|"
    r"build\s+an?\s+(?:email\s+|sync\s+|sharing\s+)?agent\b|agent\s+framework\s+to\s+(?:send|sync|share)",
    re.I,
)
CONNECTOR = re.compile(r"\b(?:mcp|connector|plug-?in|primitive)\b", re.I)
CHECK_HEAD = re.compile(r"^##\s+(?:Human\s+)?[Cc]heck\b")
HEADING = re.compile(r"^##\s+")
TASTE_WORDS = re.compile(r"\b(?:person|human|owner|review|reads?\b|inject\w*|opinion|approv\w*|taste)\b", re.I)
SYNC_ROOTS = ("google drive", "onedrive", "dropbox", "icloud")


def check_section(text):
    """Return (found, section_text) for the first ## Check section."""
    lines, inside, buf = text.splitlines(), False, []
    for line in lines:
        if CHECK_HEAD.match(line):
            inside = True
            continue
        if inside and HEADING.match(line):
            break
        if inside:
            buf.append(line)
    return inside, "\n".join(buf)


def audit(root):
    findings = []

    def add(severity, rule, rel, message):
        findings.append({"severity": severity, "rule": rule, "file": rel, "message": message})

    root = root.resolve()
    entry = root / "AGENTS.md"
    if not entry.is_file():
        add("error", "entry-missing", "AGENTS.md", "no root AGENTS.md map; icm-architect workspaces start from the catalog file")
    else:
        lines = entry.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        if len(lines) > ENTRY_MAX_LINES:
            add("warn", "entry-size", "AGENTS.md",
                f"entry file is {len(lines)} lines (over ~{ENTRY_MAX_LINES}); it routes and never holds content — move payload to a shelf")
    for name in POINTERS:
        p = root / name
        if p.is_file():
            body = [l for l in p.read_text(encoding="utf-8-sig", errors="replace").splitlines() if l.strip()]
            if len(body) > 3 or not any("AGENTS.md" in l for l in body):
                add("warn", "pointer-drift", name,
                    "pointer file carries content or does not point at AGENTS.md; keep it one line (@AGENTS.md), never a second copy")

    files = sorted(f for f in root.rglob("*.md")
                   if not any(part in SKIP_DIRS for part in f.relative_to(root).parts[:-1]))
    for f in files:
        rel = f.relative_to(root).as_posix()
        text = f.read_text(encoding="utf-8-sig", errors="replace")
        if AUTOMATION.search(text) and not CONNECTOR.search(text):
            add("warn", "borrow-layer", rel,
                "builds an automation/agent layer with no connector or MCP named; borrow the harness primitive instead (jake-mode section 3)")
        if f.name == "CONTEXT.md" and rel != "CONTEXT.md":
            found, section = check_section(text)
            if not found:
                add("warn", "taste-gate", rel,
                    "contract has no ## Check section; every step ends at a check a person, script or small model performs")
            elif not TASTE_WORDS.search(section):
                add("warn", "taste-gate", rel,
                    "check is pass/fail only with nobody reading the output; where quality is relative, name the opinion-injection point (jake-mode section 5)")

    if not any(s in str(root).lower() for s in SYNC_ROOTS):
        add("info", "sync-first", ".",
            "workspace is not under a known sync root (Google Drive/OneDrive/Dropbox); share by existing file sync before building a platform")

    counts = {sev: sum(1 for x in findings if x["severity"] == sev) for sev in ("error", "warn", "info")}
    return {"workspace": str(root), "findings": findings, "counts": counts,
            "verdict": "fail" if counts["error"] else "pass"}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("workspace", nargs="?", default=".", help="ICM workspace to audit (default: current directory)")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of lines")
    args = parser.parse_args()
    root = Path(args.workspace)
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        sys.exit(2)
    result = audit(root)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for x in result["findings"]:
            print(f"{x['severity']:5} {x['rule']}: {x['file']}: {x['message']}")
        c = result["counts"]
        print(f"{c['error']} error(s), {c['warn']} warning(s), {c['info']} info — verdict {result['verdict']}")
    sys.exit(1 if result["verdict"] == "fail" else 0)


if __name__ == "__main__":
    main()
