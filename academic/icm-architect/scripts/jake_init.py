#!/usr/bin/env python3
"""Scaffold a Jake-mode delivery starter inside an ICM workspace (recipes in references/jake-mode.md).

    python3 jake_init.py brand|cohort TARGET [--name NAME] [--force]

    brand    blank folder -> brand agent (Part 1), from assets/templates/jake-brand/
    cohort   one-folder cohort ops (Part 3, Lyceum pattern), from assets/templates/jake-cohort/

Run from this skill; the starter trees live beside this script under assets/templates/,
so copy those too if you copy the script into a workspace _tools/. TARGET must be
empty or absent unless --force. The scaffold writes stubs only. Standard library only.

Exit codes: 0 scaffolded, 1 runtime error, 2 invalid arguments.
"""
import argparse
import sys
from pathlib import Path

TEMPLATE_DIRS = {"brand": "jake-brand", "cohort": "jake-cohort"}
POINTERS = {"CLAUDE.md": "@AGENTS.md\n", "GEMINI.md": "@./AGENTS.md\n"}
NEXT = {
    "brand": [
        "fill brand/ with the real rules, logos, fonts and assets (point a model at the company site and let it pull and label assets into brand/)",
        "fill knowledge/ with sourced company facts; unknown stays unknown",
        "copy jobs/brief-template.md for the first job and run the walk test: swap model or tool, ask a brand question, confirm it walks to brand/ unaided",
    ],
    "cohort": [
        "copy learners/record-template.md per learner and fill learners.csv from the same roster",
        "copy sessions/session-template/ per session as sessions run",
        "run ops/ once with one test recipient; a person reads the draft before anything is sent",
    ],
}


def scaffold(kind: str, target: Path, name: str, force: bool) -> list[str]:
    source = Path(__file__).resolve().parent.parent / "assets" / "templates" / TEMPLATE_DIRS[kind]
    if not source.is_dir():
        raise SystemExit(f"starter templates not found: {source}")
    if target.exists() and any(target.iterdir()) and not force:
        raise SystemExit(f"target is not empty (use --force to scaffold anyway): {target}")
    created = []
    for src in sorted(p for p in source.rglob("*") if p.is_file()):
        rel = src.relative_to(source).as_posix()
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(src.read_text(encoding="utf-8").replace("{name}", name), encoding="utf-8")
        created.append(rel)
    for rel, body in POINTERS.items():
        (target / rel).write_text(body, encoding="utf-8")
        created.append(rel)
    return sorted(created)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kind", choices=("brand", "cohort"), help="starter recipe (see references/jake-mode.md)")
    parser.add_argument("target", help="folder to create")
    parser.add_argument("--name", default=None, help="workspace name for headings (default: target folder name)")
    parser.add_argument("--force", action="store_true", help="scaffold into a non-empty folder, overwriting same-name files")
    args = parser.parse_args()
    target = Path(args.target)
    name = args.name or target.resolve().name
    try:
        created = scaffold(args.kind, target, name, args.force)
    except (OSError, SystemExit) as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"scaffolded {args.kind} workspace '{name}' at {target.resolve()} ({len(created)} files)")
    for rel in created:
        print(f"  {rel}")
    print("\nNext:")
    for i, step in enumerate(NEXT[args.kind], 1):
        print(f"  {i}. {step}")
    sys.exit(0)


if __name__ == "__main__":
    main()
