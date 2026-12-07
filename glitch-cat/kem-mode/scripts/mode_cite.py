#!/usr/bin/env python3
"""mode_cite.py — the /kem-mode citation gate.

A citation is one physical line of the form:

    principle: <slug> — changed: <decision>

where <slug> is the filename stem of a file in principles/ (case-sensitive).
The separator between the slug and ``changed:`` is required: a bare
``principle: x changed: y`` is not a citation.

A slug retired by a rename still resolves through ``ALIASES`` so artifacts
written before the rename keep passing (git history and plan files cannot be
rewritten). Aliases are a compatibility floor, not a second vocabulary: a new
citation should always name the canonical slug. They are read here only — the
JIT hooks match prompts against live slugs, and honouring a retired name there
would re-arm a trigger nobody chose to keep.

Usage:
    mode_cite.py check <file> [--require N] [--json]
    mode_cite.py --self-test

Exit codes: 0 = gate passed, 1 = gate failed, 2 = usage error.

The scan is line-based on purpose: no markdown parsing, so a citation inside a
fenced block still counts. A line that mentions ``principle:`` but does not
match the citation shape is an error, never silently ignored — the gate fails
closed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

PRINCIPLES_DIR = Path(__file__).resolve().parent.parent / "principles"

# The index is generated from the principle files; it is not a principle.
NON_PRINCIPLE_STEMS = {"index", "readme"}

ALIASES = {
    "a-commit-must-say-how-it-was-verified": "verified-commit",
    "a-gate-is-code-that-can-fail": "gates-can-fail",
    "check-the-judge-too": "check-the-judge",
    "isolate-before-you-parallelise": "isolate-before-fan-out",
    "never-let-a-summary-be-the-handoff": "pass-state-not-summary",
    "decide-what-good-looks-like-first": "define-done-first",
    "a-miss-becomes-a-candidate-rule": "earn-the-rule",
    "fix-the-harness-first": "start-with-a-workflow",
    "write-the-route-in-code": "start-with-a-workflow",
    "move-jobs-to-code": "code-decides",
    "narrow-lens-owned-files": "one-lens-per-agent",
}

# Values that are not an answer to "what did it change?".
PLACEHOLDERS = {"tbd", "todo", "none", "n/a"}

# One physical line.
#   principle: <optional backtick><slug><optional backtick> <separator> changed: <text>
# Separator: em dash, or an ASCII dash that has whitespace on at least one side.
# The whitespace requirement makes "slug-changed:" ambiguous input fail closed
# instead of re-reading a trailing slug hyphen as the separator.
CITATION_RE = re.compile(
    r"principle:\s*"
    r"`?(?P<slug>[a-z0-9][a-z0-9-]*)`?"
    r"\s*"
    r"(?:—|(?:(?<=\s)--?|--?(?=\s)))"
    r"\s*changed:\s*"
    r"(?P<text>.*)$"
)


def valid_slugs(principles_dir: Path = PRINCIPLES_DIR) -> set[str]:
    """Slugs are the stems of principles/*.md — never the generated INDEX.md."""
    return {
        path.stem
        for path in principles_dir.glob("*.md")
        if path.stem.lower() not in NON_PRINCIPLE_STEMS
    }


def evaluate(text: str, require: int, slugs: set[str], label: str) -> tuple[list[dict], list[str]]:
    """Scan text line by line; return (citations, errors)."""
    citations: list[dict] = []
    errors: list[str] = []

    for lineno, line in enumerate(text.splitlines(), start=1):
        match = CITATION_RE.search(line)
        if match:
            cited = match.group("slug")
            changed = match.group("text").strip()
            slug = ALIASES.get(cited, cited)
            if slug not in slugs:
                errors.append(f"{label}:{lineno}: unknown principle slug '{cited}'")
            elif not changed:
                errors.append(f"{label}:{lineno}: 'changed:' has no value after it")
            elif changed.lower().rstrip(".") in PLACEHOLDERS:
                errors.append(f"{label}:{lineno}: placeholder 'changed:' value '{changed}'")
            else:
                citation = {"line": lineno, "slug": slug, "changed": changed}
                if cited != slug:
                    citation["cited_as"] = cited
                    print(
                        f"mode_cite: note: '{cited}' is deprecated; cite '{slug}'",
                        file=sys.stderr,
                    )
                citations.append(citation)
        elif "principle:" in line:
            errors.append(
                f"{label}:{lineno}: malformed citation — expected "
                "'principle: <slug> — changed: <text>'"
            )

    if len(citations) < require:
        errors.append(
            f"{label}: need at least {require} valid citation(s), found {len(citations)}"
        )
    return citations, errors


def check_file(path: Path, require: int) -> tuple[int, dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return 2, {
            "ok": False,
            "citations": [],
            "errors": [f"{path}: cannot read ({exc})"],
        }

    slugs = valid_slugs()
    if not slugs:
        return 2, {
            "ok": False,
            "citations": [],
            "errors": [f"{PRINCIPLES_DIR}: no principle files found"],
        }

    citations, errors = evaluate(text, require, slugs, str(path))
    return (0 if not errors else 1), {"ok": not errors, "citations": citations, "errors": errors}


def report(result: dict, require: int, path: Path, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
        return
    for error in result["errors"]:
        print(f"mode_cite: {error}", file=sys.stderr)
    count = len(result["citations"])
    if result["ok"]:
        print(f"mode_cite: OK — {count} citation(s), require {require} — {path}")
    else:
        print(
            f"mode_cite: FAIL — {count} valid citation(s), require {require} — {path}",
            file=sys.stderr,
        )


SELF_TEST_CASES = [
    # name, artifact text, require, expected ok
    (
        "valid-em-dash",
        "# Plan\n\nprinciple: {slug} — changed: made the gate executable\n",
        1,
        True,
    ),
    (
        "valid-ascii-double-dash",
        "principle: {slug} -- changed: locked the scan to one physical line\n",
        1,
        True,
    ),
    (
        "valid-no-space-em-dash",
        "principle:{slug}—changed: rejected placeholder decisions\n",
        1,
        True,
    ),
    (
        "valid-in-fenced-block",
        "```text\nprinciple: {slug} — changed: citations count inside fences\n```\n",
        1,
        True,
    ),
    (
        "unknown-slug",
        "principle: code-desides — changed: guessed the slug\n",
        1,
        False,
    ),
    (
        "deprecated-slug-resolves",
        "principle: a-gate-is-code-that-can-fail — changed: an artifact from before the rename still cites the old name\n",
        1,
        True,
    ),
    (
        "missing-changed",
        "principle: {slug} — the gate is real\n",
        1,
        False,
    ),
    (
        "missing-separator",
        "principle: {slug} changed: flipped the gate\n",
        1,
        False,
    ),
    (
        "placeholder-changed",
        "principle: {slug} — changed: TBD\n",
        1,
        False,
    ),
    (
        "empty-changed-value",
        "principle: {slug} — changed:   \n",
        1,
        False,
    ),
    (
        "no-citation",
        "# Plan\n\nWe will be careful.\n",
        1,
        False,
    ),
    (
        "require-two-with-one",
        "principle: {slug} — changed: only one citation here\n",
        2,
        False,
    ),
    (
        "require-two-with-two",
        "principle: {slug} — changed: first\nprinciple: {slug} — changed: second\n",
        2,
        True,
    ),
]


def self_test() -> int:
    slugs = valid_slugs()
    if not slugs:
        print(f"FAIL setup: no principle files under {PRINCIPLES_DIR}")
        return 1
    slug = "code-decides" if "code-decides" in slugs else sorted(slugs)[0]

    failures = 0
    with tempfile.TemporaryDirectory(prefix="mode_cite_selftest_") as tmp:
        for name, template, require, expected_ok in SELF_TEST_CASES:
            artifact = Path(tmp) / f"{name}.md"
            artifact.write_text(template.replace("{slug}", slug), encoding="utf-8")
            code, result = check_file(artifact, require)
            got_ok = result["ok"]
            passed = got_ok is expected_ok and code == (0 if expected_ok else 1)
            if passed:
                print(f"PASS {name}")
            else:
                failures += 1
                print(
                    f"FAIL {name} (expected ok={expected_ok}, got ok={got_ok}, exit={code})"
                )
                for error in result["errors"]:
                    print(f"     {error}")

    print(f"self-test: {len(SELF_TEST_CASES) - failures}/{len(SELF_TEST_CASES)} cases passed")
    return 0 if failures == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mode_cite.py",
        description="Check that an artifact cites the principle it applied and the choice it changed.",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the pass/fail cases in a tempdir and exit 0 only if all behave",
    )
    subparsers = parser.add_subparsers(dest="command")
    check = subparsers.add_parser("check", help="check one artifact for valid citations")
    check.add_argument("file", help="artifact to scan (line scan, no markdown parsing)")
    check.add_argument(
        "--require",
        type=int,
        default=1,
        metavar="N",
        help="minimum number of valid citations required (default: 1)",
    )
    check.add_argument("--json", action="store_true", help="print {ok, citations, errors}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    if args.command != "check":
        parser.print_usage(sys.stderr)
        print("mode_cite: error: a subcommand is required (try 'check <file>')", file=sys.stderr)
        return 2

    if args.require < 0:
        parser.print_usage(sys.stderr)
        print("mode_cite: error: --require must be >= 0", file=sys.stderr)
        return 2

    path = Path(args.file)
    if not path.is_file():
        print(f"mode_cite: error: no such file: {path}", file=sys.stderr)
        return 2

    code, result = check_file(path, args.require)
    report(result, args.require, path, args.json)
    return code


if __name__ == "__main__":
    sys.exit(main())
