"""Generate a strict bounded worker brief from a slice in .apiv/<slug>.md."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

from plan_check import (
    _extract_bar_value,
    _extract_code_paths,
    _iter_sections,
    _slice_is_parallel,
    _split_slices,
)

EXIT_OK = 0
EXIT_GATE = 1
EXIT_USAGE = 2
DEFAULT_MAX_CHARS = 4000
SLICE_NUM_RE = re.compile(
    r"^\s*(?:###\s+slice\s+|[-*]\s*(?:\[[ xX]\]\s*)?(?:\*\*)?(?:slice\s+)?|\*\*(?:slice\s+)?)(\d+)\b",
    re.IGNORECASE,
)


class BriefError(Exception):
    def __init__(
        self,
        message: str,
        exit_code: int = EXIT_GATE,
        payload: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code
        self.payload = payload


def _parse_goal_summary(sections: list[tuple[int, int, str, str, int]], lines: list[str]) -> str:
    for level, start_idx, _, norm, end_idx in sections:
        if level == 2 and norm.startswith("goal"):
            for idx in range(start_idx + 1, end_idx):
                text = " ".join(lines[idx].split())
                if text:
                    return text if len(text) <= 160 else text[:159] + "…"
    return ""


def _match_slice_index(body: list[str], headers: list[str] | None, fallback_idx: int) -> int:
    first = body[0].strip()
    if headers:
        cells = [cell.strip() for cell in first.strip("|").split("|")]
        for idx, header in enumerate(headers):
            if header in ("slice", "id", "#") and idx < len(cells):
                num_match = re.search(r"(\d+)", cells[idx])
                if num_match:
                    return int(num_match.group(1))
    num_match = SLICE_NUM_RE.match(first)
    if num_match:
        return int(num_match.group(1))
    return fallback_idx


def _extract_task_line(body: list[str], headers: list[str] | None) -> str:
    first = body[0].strip()
    if headers:
        cells = [cell.strip() for cell in first.strip("|").split("|")]
        return " — ".join(cell for cell in cells if cell)
    cleaned = re.sub(r"^\s*[-*]\s*(?:\[[ xX]\]\s*)?", "", first)
    cleaned = cleaned.split("|", 1)[0].strip()
    return " ".join(cleaned.split())


def build_brief(
    plan_path: Path,
    slice_id: int,
    *,
    owner: str | None = None,
    worktree: str | None = None,
    branch: str | None = None,
    slug: str | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> dict[str, Any]:
    if slice_id <= 0:
        raise BriefError("--slice must be a positive integer", exit_code=EXIT_USAGE)
    if max_chars < 1:
        raise BriefError("--max-chars must be >= 1", exit_code=EXIT_USAGE)
    if not plan_path.is_file():
        raise BriefError(f"plan file not found: {plan_path}", exit_code=EXIT_USAGE)

    try:
        lines = plan_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise BriefError(f"failed to read plan file {plan_path}: {exc}", exit_code=EXIT_USAGE) from exc

    sections = _iter_sections(lines)
    top_sections = [s for s in sections if s[0] == 2]
    slice_sections = [s for s in top_sections if re.match(r"^(?:slices|checkpoints)\b", s[3])]
    found: tuple[list[str], list[str] | None] | None = None
    seq_idx = 0
    for _, start_idx, _, _, end_idx in slice_sections:
        section_lines = [(idx + 1, lines[idx]) for idx in range(start_idx + 1, end_idx)]
        for _, body, headers in _split_slices(section_lines):
            seq_idx += 1
            num = _match_slice_index(body, headers, seq_idx)
            if num == slice_id:
                found = (body, headers)
                break
        if found is not None:
            break

    if found is None:
        raise BriefError(
            f"slice #{slice_id} not found in {plan_path}",
            exit_code=EXIT_GATE,
            payload={"ok": False, "plan": str(plan_path), "id": slice_id, "error": "slice_not_found"},
        )

    body, headers = found
    files = sorted(_extract_code_paths(body))
    bar = _extract_bar_value(body, headers)
    parallel = _slice_is_parallel(body, headers)
    missing: list[str] = []
    if not files:
        missing.append("files")
    if not bar:
        missing.append("bar")
    if missing:
        raise BriefError(
            f"slice #{slice_id} missing {', '.join(missing)} in {plan_path}",
            exit_code=EXIT_GATE,
            payload={"ok": False, "plan": str(plan_path), "id": slice_id, "missing": missing},
        )

    resolved_slug = slug.strip() if slug and slug.strip() else plan_path.stem
    resolved_owner = (owner or f"s{slice_id}").strip().lstrip("@").lower()
    if not resolved_owner:
        raise BriefError("--owner must be non-empty", exit_code=EXIT_USAGE)

    ws_parts: list[str] = []
    if worktree and worktree.strip():
        ws_parts.append(f"worktree={worktree.strip()}")
    if branch and branch.strip():
        ws_parts.append(f"branch={branch.strip()}")
    ws_text = " ".join(ws_parts) if ws_parts else "isolated share/branch"
    ref_hint = (branch or resolved_owner).strip()
    task_text = _extract_task_line(body, headers)
    goal_line = _parse_goal_summary(sections, lines)
    if goal_line:
        task_text += f" (goal: {goal_line})"

    brief_lines = [
        f"@{resolved_owner} — Slice #{slice_id}",
        f"TASK: {task_text}",
        f"FILES: {', '.join(files)} (ONLY these; do not edit outside this list)",
        f"BAR: {bar}",
        f"WORKSPACE: {ws_text} (no git; flat — no nested helpers)",
        f"PARALLEL: {'yes' if parallel else 'no'}",
        "FILTER: Run BAR (and a 1-line mutation check if mutating logic) in your isolated worktree before reporting. Do NOT wake @reviewer on red.",
        (
            f"REPORT: python3 glitch-cat/kem-apiv-loop/scripts/board.py post "
            f'.apiv/{resolved_slug}/board.jsonl --from {resolved_owner} '
            f'--text "@reviewer [done] [S{slice_id}] green (bar + mutation) ref={ref_hint}" '
            "then wait (3-round cap; no git)."
        ),
        f"PLAN: {plan_path}",
    ]
    full_text = "\n".join(brief_lines)
    truncated = False
    if len(full_text) > max_chars:
        marker = "\n...[truncated]"
        cut = max(0, max_chars - len(marker))
        full_text = (full_text[:cut] + marker) if max_chars > len(marker) else full_text[:max_chars]
        truncated = True

    return {
        "ok": True,
        "plan": str(plan_path),
        "slug": resolved_slug,
        "id": slice_id,
        "owner": resolved_owner,
        "files": files,
        "bar": bar,
        "parallel": parallel,
        "worktree": worktree.strip() if worktree and worktree.strip() else None,
        "branch": branch.strip() if branch and branch.strip() else None,
        "truncated": truncated,
        "text": full_text,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="brief.py")
    parser.add_argument("plan", metavar="plan.md")
    parser.add_argument("--slice", "--id", dest="slice_id", type=int, required=True)
    parser.add_argument("--owner", default=None)
    parser.add_argument("--worktree", default=None)
    parser.add_argument("--branch", default=None)
    parser.add_argument("--slug", default=None)
    parser.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        payload = build_brief(
            Path(args.plan),
            args.slice_id,
            owner=args.owner,
            worktree=args.worktree,
            branch=args.branch,
            slug=args.slug,
            max_chars=args.max_chars,
        )
    except BriefError as exc:
        if args.json:
            print(json.dumps(exc.payload or {"ok": False, "error": exc.message}))
        else:
            print(f"error: {exc.message}", file=sys.stderr)
        return exc.exit_code
    if args.json:
        print(json.dumps(payload))
    else:
        print(payload["text"])
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
