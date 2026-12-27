"""Check .apiv/<slug>.md plans against the kem-apiv-loop contract.

Defaults to observe mode (exit 0 while reporting what would block).
Pass --enforce or --mode enforce to exit 1 when findings exist.
Pass --strict to require bar commands and ## Proof entries on serial plans too.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

CODE_EXTENSIONS = (
    "py",
    "ts",
    "tsx",
    "js",
    "jsx",
    "mjs",
    "cjs",
    "rs",
    "go",
    "sh",
    "java",
    "c",
    "h",
    "cpp",
    "rb",
    "kt",
    "swift",
)

SOURCE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])"
    r"([A-Za-z0-9_./-]+\.(?:" + "|".join(CODE_EXTENSIONS) + r"))"
    r"(?![A-Za-z0-9_.-])"
)

HEADING_RE = re.compile(r"^(#{2,6})\s+(.*)$")
PREFIX_RE = re.compile(r"^(?:§\s*\d+(?:\.\d+)*\.?|\d+\.)\s*")
CHECKBOX_OPEN_RE = re.compile(r"^\s*[-*]\s*\[\s\]")
TODO_RE = re.compile(r"\btodo\b", re.IGNORECASE)
OPEN_OR_UNRESOLVED_RE = re.compile(r"\b(?:open|unresolved)\b", re.IGNORECASE)
NEGATION_PREFIX_RE = re.compile(r"(?:\bno|\b0|\bzero|\bnone)\s+$", re.IGNORECASE)

SLICE_LIST_START_RE = re.compile(
    r"^\s*(?:"
    r"[-*]\s*(?:\[[ xX]\]\s*)?(?:\*\*)?(?:slice\s+)?\d+[.):]"
    r"|\d+[.)]\s+"
    r"|\*\*(?:slice\s+)?\d+\b"
    r"|[-*]\s+\*\*"
    r")",
    re.IGNORECASE,
)
TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")
DOC_EXTENSIONS = (".md", ".txt")
TEST_BASENAME_RE = re.compile(r"^(?:test_.*|.*_test\.[^.]+|.*\.test\.[^.]+|.*\.spec\.[^.]+)$")

PARALLEL_YES_RE = re.compile(r"\bparallel\s*[:=]\s*yes\b", re.IGNORECASE)
BAR_FIELD_RE = re.compile(r"\bbar\s*[:=]\s*(?!tbd\b|todo\b|-?(?:\s|$))\S", re.IGNORECASE)
TRAILING_PARALLEL_RE = re.compile(r"\(\s*parallel\s*[:=].*?\)\s*$", re.IGNORECASE)
PROOF_HEADING_RE = re.compile(r"^proof(?:\s*\(.*\))?\b")
PLACEHOLDER_BAR_VALUES = frozenset({"", "-", "tbd", "todo", "none", "n/a"})

REQUIRED_SECTIONS = (
    ("Goal", re.compile(r"^goal(?:\s+and\s+done)?\b")),
    ("How it runs", re.compile(r"^how\s+it\s+runs\b")),
    ("Slices", re.compile(r"^(?:slices|checkpoints)\b")),
    ("Progress", re.compile(r"^progress\b")),
)


def _normalize_heading(text: str) -> str:
    return PREFIX_RE.sub("", text.strip()).strip().lower()


def _is_test_or_doc(path_str: str) -> bool:
    normalized = path_str.replace("\\", "/").lstrip("./")
    lower = normalized.lower()
    if lower.endswith(DOC_EXTENSIONS):
        return True
    parts = [p for p in lower.split("/") if p]
    if "tests" in parts[:-1]:
        return True
    basename = os.path.basename(lower)
    return bool(TEST_BASENAME_RE.match(basename))


def _extract_source_modules(lines: list[str]) -> set[str]:
    modules: set[str] = set()
    for line in lines:
        for match in SOURCE_PATH_RE.finditer(line):
            candidate = match.group(1).lstrip("./")
            if not _is_test_or_doc(candidate):
                modules.add(candidate)
    return modules


def _extract_code_paths(lines: list[str]) -> set[str]:
    paths: set[str] = set()
    for line in lines:
        for match in SOURCE_PATH_RE.finditer(line):
            candidate = match.group(1).lstrip("./")
            if not candidate.lower().endswith(DOC_EXTENSIONS):
                paths.add(candidate)
    return paths


def _parse_table_cells(row: str) -> list[str]:
    trimmed = row.strip()
    if trimmed.startswith("|"):
        trimmed = trimmed[1:]
    if trimmed.endswith("|"):
        trimmed = trimmed[:-1]
    return [cell.strip() for cell in trimmed.split("|")]


def _extract_bar_value(body: list[str], table_headers: list[str] | None = None) -> str:
    if table_headers:
        cells = _parse_table_cells(body[0])
        for idx, header in enumerate(table_headers):
            if header == "bar" and idx < len(cells):
                val = TRAILING_PARALLEL_RE.sub("", cells[idx]).strip().strip("`")
                return "" if val.lower() in PLACEHOLDER_BAR_VALUES else val
    for line in body:
        match = re.search(r"\bbar\s*[:=]\s*(.+)", line, re.IGNORECASE)
        if match:
            val = TRAILING_PARALLEL_RE.sub("", match.group(1)).strip().strip("`")
            if val.lower() not in PLACEHOLDER_BAR_VALUES:
                return val
        if "|" in line and not line.strip().startswith("|"):
            rhs = line.split("|", 1)[1]
            cleaned = TRAILING_PARALLEL_RE.sub("", rhs).strip().strip("`")
            if cleaned.lower() not in PLACEHOLDER_BAR_VALUES:
                return cleaned
    return ""


def _slice_has_bar(body: list[str], table_headers: list[str] | None = None) -> bool:
    if table_headers:
        return bool(_extract_bar_value(body, table_headers))
    for line in body:
        if BAR_FIELD_RE.search(line):
            return True
        if "|" in line and not line.strip().startswith("|"):
            rhs = line.split("|", 1)[1]
            cleaned = TRAILING_PARALLEL_RE.sub("", rhs).strip().strip("`").lower()
            if cleaned not in PLACEHOLDER_BAR_VALUES:
                return True
    return False


def _slice_is_parallel(body: list[str], table_headers: list[str] | None = None) -> bool:
    if table_headers:
        cells = _parse_table_cells(body[0])
        for idx, header in enumerate(table_headers):
            if header == "parallel" and idx < len(cells):
                if cells[idx].strip().lower() in ("yes", "true", "1"):
                    return True
    return any(PARALLEL_YES_RE.search(line) for line in body)


def _has_proof_entries(sections: list[tuple[int, int, str, str, int]], lines: list[str]) -> bool:
    proof_sections = [s for s in sections if PROOF_HEADING_RE.match(s[3])]
    for _, start_idx, _, _, end_idx in proof_sections:
        in_fence = False
        for idx in range(start_idx + 1, end_idx):
            line = lines[idx]
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            stripped = re.sub(r"^\s*[-*]\s*(?:\[[ xX]\]\s*)?", "", line).strip()
            if stripped and stripped.lower() not in PLACEHOLDER_BAR_VALUES and not TODO_RE.search(stripped):
                return True
    return False


def _finding(code: str, message: str, line: int | None = None) -> dict[str, Any]:
    return {"code": code, "message": message, "line": line}


def _iter_sections(lines: list[str]) -> list[tuple[int, int, str, str, int]]:
    """Return (level, start_line_idx, raw_title, norm_title, end_line_idx) for headings."""
    headings: list[tuple[int, int, str, str]] = []
    in_fence = False
    for idx, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = HEADING_RE.match(line)
        if match:
            level = len(match.group(1))
            raw = match.group(2).strip()
            headings.append((level, idx, raw, _normalize_heading(raw)))

    sections: list[tuple[int, int, str, str, int]] = []
    for i, (level, start_idx, raw, norm) in enumerate(headings):
        end_idx = len(lines)
        for next_level, next_idx, _, _ in headings[i + 1 :]:
            if next_level <= level:
                end_idx = next_idx
                break
        sections.append((level, start_idx, raw, norm, end_idx))
    return sections


def _line_unresolved_marker(line: str) -> str | None:
    if CHECKBOX_OPEN_RE.match(line):
        return "- [ ]"
    todo_match = TODO_RE.search(line)
    if todo_match:
        return todo_match.group(0)
    for match in OPEN_OR_UNRESOLVED_RE.finditer(line):
        prefix = line[: match.start()]
        if NEGATION_PREFIX_RE.search(prefix):
            continue
        return match.group(0)
    return None


def _split_slices(
    section_lines: list[tuple[int, str]],
) -> list[tuple[int, list[str], list[str] | None]]:
    slices: list[tuple[int, list[str], list[str] | None]] = []
    current_line: int | None = None
    current_body: list[str] = []
    in_fence = False
    table_seen = False
    table_headers: list[str] | None = None

    def flush() -> None:
        nonlocal current_line, current_body
        if current_line is not None and current_body:
            slices.append((current_line, current_body, None))
        current_line = None
        current_body = []

    for line_no, text in section_lines:
        stripped = text.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        if re.match(r"^###\s+", text):
            flush()
            table_seen = False
            table_headers = None
            current_line = line_no
            current_body = [text]
            continue

        if stripped.startswith("|") and stripped.endswith("|"):
            if TABLE_SEP_RE.match(stripped):
                table_seen = True
                continue
            if not table_seen:
                table_seen = True
                table_headers = [cell.lower() for cell in _parse_table_cells(stripped)]
                continue
            flush()
            slices.append((line_no, [text], table_headers))
            continue

        table_seen = False
        table_headers = None
        if SLICE_LIST_START_RE.match(text):
            flush()
            current_line = line_no
            current_body = [text]
        elif current_line is not None and stripped:
            current_body.append(text)

    flush()
    return slices


def check_plan_text(text: str, *, strict: bool = False) -> list[dict[str, Any]]:
    """Validate plan markdown content and return structured findings."""
    lines = text.splitlines()
    sections = _iter_sections(lines)
    top_sections = [s for s in sections if s[0] == 2]
    findings: list[dict[str, Any]] = []

    for label, pattern in REQUIRED_SECTIONS:
        if not any(pattern.match(norm) for _, _, _, norm, _ in top_sections):
            findings.append(
                _finding("missing_section", f"missing required section '## {label}'", None)
            )

    review_sections = [
        s
        for s in sections
        if "review" in s[3] or (re.search(r"(?:§\s*7|\b7\.)", s[2]) and "review" in s[2].lower())
    ]
    if not review_sections:
        findings.append(
            _finding("missing_review", "missing fresh-context plan review section", None)
        )
    else:
        for _, start_idx, raw, _, end_idx in review_sections:
            in_fence = False
            for idx in range(start_idx + 1, end_idx):
                line = lines[idx]
                if line.lstrip().startswith("```"):
                    in_fence = not in_fence
                    continue
                if in_fence:
                    continue
                marker = _line_unresolved_marker(line)
                if marker is not None:
                    findings.append(
                        _finding(
                            "unresolved_review",
                            f"unresolved marker '{marker}' in review section '{raw}'",
                            idx + 1,
                        )
                    )

    parallel_slices: list[tuple[int, set[str]]] = []
    any_parallel = False
    slice_sections = [s for s in top_sections if re.match(r"^(?:slices|checkpoints)\b", s[3])]
    for _, start_idx, _, _, end_idx in slice_sections:
        section_lines = [(idx + 1, lines[idx]) for idx in range(start_idx + 1, end_idx)]
        for slice_line, body, headers in _split_slices(section_lines):
            modules = _extract_source_modules(body)
            if len(modules) > 2:
                listed = ", ".join(sorted(modules))
                findings.append(
                    _finding(
                        "slice_too_broad",
                        f"slice lists {len(modules)} source modules (max 2): {listed}",
                        slice_line,
                    )
                )
            is_par = _slice_is_parallel(body, headers)
            if is_par:
                any_parallel = True
                parallel_slices.append((slice_line, _extract_code_paths(body)))
            if (strict or is_par) and not _slice_has_bar(body, headers):
                findings.append(
                    _finding(
                        "missing_bar",
                        "slice is missing a proving bar command (add '| <cmd>' or 'bar: <cmd>')",
                        slice_line,
                    )
                )

    for i in range(len(parallel_slices)):
        line_a, files_a = parallel_slices[i]
        for j in range(i + 1, len(parallel_slices)):
            line_b, files_b = parallel_slices[j]
            overlap = sorted(files_a & files_b)
            if overlap:
                findings.append(
                    _finding(
                        "parallel_file_overlap",
                        f"parallel slices at lines {line_a} and {line_b} share file(s): {', '.join(overlap)}",
                        line_b,
                    )
                )

    if (strict or any_parallel) and not _has_proof_entries(sections, lines):
        findings.append(
            _finding(
                "missing_proof",
                "missing '## Proof' (mutations) entries required for parallel/strict plans",
                None,
            )
        )

    return findings


def check_plan_file(path: Path, *, strict: bool = False) -> dict[str, Any]:
    """Read and check a single plan file."""
    content = path.read_text(encoding="utf-8")
    findings = check_plan_text(content, strict=strict)
    return {
        "path": str(path),
        "ok": len(findings) == 0,
        "findings": findings,
    }


def format_findings_text(result: dict[str, Any], mode: str) -> list[str]:
    """Format check findings for human-readable CLI output."""
    if result["ok"]:
        return [f"OK: {result['path']}"]
    prefix = "OBSERVE: would block" if mode == "observe" else "ERROR:"
    lines: list[str] = []
    for finding in result["findings"]:
        loc = f"{result['path']}:{finding['line']}" if finding["line"] else result["path"]
        lines.append(f"{prefix} {loc}: {finding['code']} — {finding['message']}")
    return lines


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for plan_check."""
    parser = argparse.ArgumentParser(
        description="Check .apiv/<slug>.md plans against the kem-apiv-loop contract."
    )
    parser.add_argument(
        "--mode",
        choices=("observe", "enforce"),
        default=None,
        help="observe exits 0 with warnings (default); enforce exits 1 on findings.",
    )
    parser.add_argument(
        "--enforce",
        action="store_true",
        help="Shorthand for --mode enforce.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Require bar commands and ## Proof entries on all slices, not only parallel plans.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON results.",
    )
    parser.add_argument(
        "plans",
        nargs="+",
        metavar="plan.md",
        help="Path(s) to .apiv plan markdown files.",
    )
    args = parser.parse_args(argv)

    if args.enforce and args.mode == "observe":
        parser.error("cannot combine --enforce with --mode observe")
    mode = "enforce" if (args.enforce or args.mode == "enforce") else "observe"

    missing = [p for p in args.plans if not Path(p).is_file()]
    if missing:
        for p in missing:
            print(f"ERROR: plan file not found: {p}", file=sys.stderr)
        return 2

    try:
        results = [check_plan_file(Path(p), strict=args.strict) for p in args.plans]
    except (OSError, UnicodeDecodeError) as exc:
        print(f"ERROR: failed to read plan file: {exc}", file=sys.stderr)
        return 2

    has_findings = any(not r["ok"] for r in results)

    if args.json:
        print(json.dumps({"mode": mode, "files": results}, indent=2))
        if mode == "observe" and has_findings:
            print(
                f"OBSERVE: would block {sum(len(r['findings']) for r in results)} finding(s)",
                file=sys.stderr,
            )
    else:
        for result in results:
            for line in format_findings_text(result, mode):
                print(line)

    if mode == "enforce" and has_findings:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
