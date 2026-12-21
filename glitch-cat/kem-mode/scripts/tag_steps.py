#!/usr/bin/env python3
"""tag_steps.py — the D/P/H step-tagging gate for skill files.

A step is a list item. By default only list items under a heading matching
/step/i are in scope; with ``check --strict`` every list item in the file is.
Fenced code blocks and YAML frontmatter are always excluded. Each in-scope
step line must carry exactly one tag: ``[D]`` deterministic, ``[P]``
probabilistic, or ``[H]`` human-in-the-loop. Any other bracket tag on a step
line is an error.

A ``[D]`` step must name a script token — a path ending ``.py``/``.sh``/
``.js``/``.mjs``/``.rs`` or containing ``scripts/``/``bin/`` — that resolves
to an existing file under the skill root. The skill root is the directory
containing the checked file, so script tokens resolve relative to that
directory (this also covers a temporary markdown file in a temp skill dir).

Usage:
    tag_steps.py check <SKILL.md> [--strict] [--json]
    tag_steps.py suggest <SKILL.md> [--json]
    tag_steps.py --self-test

Exit codes: 0 = gate passed (for ``suggest``: candidates listed), 1 = gate
failed, 2 = usage error.

The gate proves tag presence and [D]-script resolution. It does not prove
that the D/P/H assignment itself is semantically correct — a [P] step that
should have been code still passes here; that judgement stays with the model
and the operator.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

VALID_TAGS = {"D", "P", "H"}
SCRIPT_ENDINGS = (".py", ".sh", ".js", ".mjs", ".rs")

HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*$")
LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
BRACKET_RE = re.compile(r"\[([^\]]+)\]")


MD_LINK_RE = re.compile(r"\]\(([^)\s]+)\)")


def _is_script_token(tok: str) -> bool:
    parts = re.split(r"[/\\]+", tok)
    return tok.endswith(SCRIPT_ENDINGS) or "scripts" in parts or "bin" in parts


def script_tokens(line: str) -> list[str]:
    tokens: list[str] = []
    for target in MD_LINK_RE.findall(line):
        tok = target.strip()
        if tok and "://" not in tok and _is_script_token(tok):
            tokens.append(tok)
    scrubbed = MD_LINK_RE.sub("]", line)
    for raw in re.split(r"[\s`]+", scrubbed):
        tok = raw.lstrip("`'\"<>()[]{},;:").rstrip("`'\"<>()[]{},;:.")
        if tok.startswith("**"):
            tok = tok.lstrip("*")
        if tok.endswith("**"):
            tok = tok.rstrip("*")
        tok = tok.rstrip("`'\"").rstrip(".")
        if not tok or "://" in tok:
            continue
        if _is_script_token(tok):
            tokens.append(tok)
    return tokens


def resolves(token: str, base: Path) -> bool:
    candidate = Path(token) if Path(token).is_absolute() else base / token
    try:
        resolved = candidate.resolve()
        resolved.relative_to(base.resolve())
    except (OSError, RuntimeError, ValueError):
        return False
    return resolved.is_file()


def repo_root(base: Path) -> Path | None:
    for parent in (base, *base.parents):
        if (parent / ".git").exists():
            return parent
    return None


def resolves_anywhere(token: str, base: Path) -> bool:
    candidate = Path(token).expanduser()
    candidates = [candidate] if candidate.is_absolute() else [base / candidate]
    if not candidate.is_absolute():
        root = repo_root(base)
        if root is not None:
            candidates.append(root / candidate)
    return any(c.exists() for c in candidates)


def in_scope_lines(text: str, strict: bool) -> list[tuple[int, str]]:
    """(lineno, line) for list items in scope; fences/frontmatter excluded."""
    found: list[tuple[int, str]] = []
    in_frontmatter = False
    in_fence = False
    step_level: int | None = None

    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if lineno == 1 and stripped == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if stripped in ("---", "..."):
                in_frontmatter = False
            continue
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        heading = HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            if re.search(r"step", heading.group(2), re.IGNORECASE):
                step_level = level
            elif step_level is not None and level <= step_level:
                step_level = None
            continue

        if not LIST_ITEM_RE.match(line):
            continue
        if strict or step_level is not None:
            found.append((lineno, line))
    return found


MD_LINK_TEXT_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def bracket_tags(line: str) -> tuple[list[str], list[str]]:
    valid: list[str] = []
    unknown: list[str] = []
    scrubbed = MD_LINK_TEXT_RE.sub(r"\1", line)
    for content in BRACKET_RE.findall(scrubbed):
        tag = content.strip()
        if tag in VALID_TAGS:
            valid.append(tag)
        else:
            unknown.append(tag)
    return valid, unknown


def evaluate(text: str, strict: bool, base: Path, label: str) -> tuple[list[dict], list[str]]:
    steps: list[dict] = []
    errors: list[str] = []

    for lineno, line in in_scope_lines(text, strict):
        valid, unknown = bracket_tags(line)
        tag = valid[0] if len(valid) == 1 else None
        steps.append({"line": lineno, "tag": tag, "text": line.strip()})

        for bad in unknown:
            errors.append(
                f"{label}:{lineno}: unknown bracket tag '[{bad}]' (expected [D], [P] or [H])"
            )
        if not valid:
            if not unknown:
                errors.append(f"{label}:{lineno}: in-scope step has no [D]/[P]/[H] tag")
        elif len(valid) > 1:
            errors.append(
                f"{label}:{lineno}: in-scope step has multiple tags "
                f"{' '.join(f'[{v}]' for v in valid)} (expected exactly one)"
            )
        elif valid[0] == "D" and not unknown:
            tokens = script_tokens(line)
            if not tokens:
                errors.append(
                    f"{label}:{lineno}: [D] step has no script token "
                    "(expected a path ending .py/.sh/.js/.mjs/.rs or containing scripts/ or bin/)"
                )
            elif not any(resolves(tok, base) for tok in tokens):
                errors.append(
                    f"{label}:{lineno}: [D] step script does not resolve under {base}: "
                    f"{', '.join(tokens)}"
                )
    return steps, errors


def check_file(path: Path, strict: bool) -> tuple[int, dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return 2, {
            "ok": False,
            "file": str(path),
            "strict": strict,
            "steps": [],
            "errors": [f"{path}: cannot read ({exc})"],
        }
    steps, errors = evaluate(text, strict, path.resolve().parent, str(path))
    result = {"ok": not errors, "file": str(path), "strict": strict, "steps": steps, "errors": errors}
    return (0 if not errors else 1), result


def suggest_file(path: Path, strict: bool = False) -> tuple[int, dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return 2, {
            "ok": False,
            "file": str(path),
            "candidates": [],
            "errors": [f"{path}: cannot read ({exc})"],
        }
    candidates = []
    for lineno, line in in_scope_lines(text, strict=strict):
        valid, _unknown = bracket_tags(line)
        if not valid:
            candidates.append({"line": lineno, "text": line.strip()})
    return 0, {"ok": True, "file": str(path), "strict": strict, "candidates": candidates, "errors": []}


def report_check(result: dict, path: Path, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
        return
    for error in result["errors"]:
        print(f"tag_steps: {error}", file=sys.stderr)
    count = len(result["steps"])
    if result["ok"]:
        print(f"tag_steps: OK — {count} step(s) tagged — {path}")
    else:
        print(
            f"tag_steps: FAIL — {count} in-scope step(s), {len(result['errors'])} error(s) — {path}",
            file=sys.stderr,
        )


def report_suggest(result: dict, path: Path, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
        return
    for error in result["errors"]:
        print(f"tag_steps: {error}", file=sys.stderr)
    for candidate in result["candidates"]:
        print(f"{path}:{candidate['line']}: {candidate['text']}")
    print(f"tag_steps: suggest — {len(result['candidates'])} untagged candidate(s) — {path}")


SELF_TEST_CASES = [
    (
        "valid-d-with-script",
        "## Steps\n\n- [D] Run the checker via `scripts/tool.py`\n",
        False,
        True,
    ),
    (
        "valid-p-without-script",
        "## Steps\n\n- [P] Ask the model to draft the mapping\n",
        False,
        True,
    ),
    (
        "valid-h-without-script",
        "## Steps\n\n- [H] Operator approves the plan\n",
        False,
        True,
    ),
    (
        "untagged-in-scope",
        "## Steps\n\n- Draft the mapping\n",
        False,
        False,
    ),
    (
        "d-without-script",
        "## Steps\n\n- [D] Run the checker carefully\n",
        False,
        False,
    ),
    (
        "d-missing-script",
        "## Steps\n\n- [D] Run `scripts/missing.py`\n",
        False,
        False,
    ),
    (
        "bad-tag",
        "## Steps\n\n- [X] Mystery step\n",
        False,
        False,
    ),
    (
        "multiple-tags",
        "## Steps\n\n- [D] [P] Run `scripts/tool.py`\n",
        False,
        False,
    ),
    (
        "out-of-scope-untagged-default",
        "## Other\n\n- Untagged prose item\n",
        False,
        True,
    ),
    (
        "out-of-scope-untagged-strict",
        "## Other\n\n- Untagged prose item\n",
        True,
        False,
    ),
    (
        "fenced-step-excluded",
        "## Steps\n\n- [P] Real step\n\n```\n- Untagged in fence\n```\n",
        False,
        True,
    ),
    (
        "frontmatter-excluded",
        "---\n- Untagged in frontmatter\n---\n## Steps\n\n- [P] Real step\n",
        False,
        True,
    ),
]


def self_test() -> int:
    failures = 0
    total = 0
    with tempfile.TemporaryDirectory(prefix="tag_steps_selftest_") as tmp:
        root = Path(tmp)
        (root / "scripts").mkdir()
        (root / "scripts" / "tool.py").write_text("# dummy script for the self-test\n", encoding="utf-8")

        for name, text, strict, expected_ok in SELF_TEST_CASES:
            total += 1
            artifact = root / f"{name}.md"
            artifact.write_text(text, encoding="utf-8")
            code, result = check_file(artifact, strict)
            got_ok = result["ok"]
            passed = got_ok is expected_ok and code == (0 if expected_ok else 1)
            if passed:
                print(f"PASS {name}")
            else:
                failures += 1
                print(f"FAIL {name} (expected ok={expected_ok}, got ok={got_ok}, exit={code})")
                for error in result["errors"]:
                    print(f"     {error}")

        total += 1
        artifact = root / "suggest-case.md"
        artifact.write_text(
            "## Steps\n"
            "- [P] Tagged step\n"
            "- Untagged one\n"
            "- Untagged two\n"
            "\n"
            "## Other\n"
            "- Out of scope untagged\n",
            encoding="utf-8",
        )
        code, result = suggest_file(artifact)
        got_lines = [candidate["line"] for candidate in result["candidates"]]
        if code == 0 and got_lines == [3, 4]:
            print("PASS suggest-lists-untagged")
        else:
            failures += 1
            print(f"FAIL suggest-lists-untagged (expected lines [3, 4], got {got_lines}, exit={code})")
            for error in result["errors"]:
                print(f"     {error}")

    print(f"self-test: {total - failures}/{total} cases passed")
    return 0 if failures == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tag_steps.py",
        description="Check that in-scope skill steps carry exactly one [D]/[P]/[H] tag and [D] steps resolve to an in-skill script.",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the pass/fail cases in a tempdir and exit 0 only if all behave",
    )
    subparsers = parser.add_subparsers(dest="command")

    check = subparsers.add_parser("check", help="check one skill file for valid step tags")
    check.add_argument("file", help="skill markdown file to scan")
    check.add_argument(
        "--strict",
        action="store_true",
        help="treat every list item in the file as in scope (default: only items under a /step/i heading)",
    )
    check.add_argument("--json", action="store_true", help="print {ok, file, strict, steps, errors}")

    suggest = subparsers.add_parser("suggest", help="list untagged in-scope step candidates")
    suggest.add_argument("file", help="skill markdown file to scan")
    suggest.add_argument(
        "--strict",
        action="store_true",
        help="treat every list item in the file as a candidate (default: only items under a /step/i heading)",
    )
    suggest.add_argument("--json", action="store_true", help="print {ok, file, strict, candidates, errors}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    if args.command not in ("check", "suggest"):
        parser.print_usage(sys.stderr)
        print(
            "tag_steps: error: a subcommand is required (try 'check <file>' or 'suggest <file>')",
            file=sys.stderr,
        )
        return 2

    path = Path(args.file)
    if not path.is_file():
        print(f"tag_steps: error: no such file: {path}", file=sys.stderr)
        return 2

    if args.command == "check":
        code, result = check_file(path, args.strict)
        report_check(result, path, args.json)
        return code

    code, result = suggest_file(path, args.strict)
    report_suggest(result, path, args.json)
    return code


if __name__ == "__main__":
    sys.exit(main())
