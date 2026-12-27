from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from common import (
    DependencyError,
    EXIT_PASS,
    SCHEMA_VERSION,
    atomic_write_text,
    git_diff,
    git_has_head,
    is_git_repo,
)

INLINE_DIFF_LIMIT = 16000


def _bound_diff(full_diff: str, limit: int = INLINE_DIFF_LIMIT) -> tuple[str, bool]:
    if len(full_diff) <= limit:
        return full_diff, False
    cut = full_diff.rfind("\n", 0, limit)
    if cut < limit // 2:
        cut = limit
    return full_diff[:cut], True


def _summarize_verify(verify_path: Path | None) -> list[str]:
    if verify_path is None or not verify_path.is_file():
        return ["No `verify.json` provided."]
    try:
        data = json.loads(verify_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return [f"Could not read `{verify_path}`: {exc}"]
    if not isinstance(data, dict):
        return [f"Invalid `{verify_path}`: expected JSON object."]
    lines = [
        f"- File: `{verify_path}`",
        f"- Verdict: `{data.get('verdict')}` (exit `{data.get('exit')}`)",
        f"- Tree SHA: `{data.get('treeSha')}`",
        f"- From ref: `{data.get('fromRef')}`",
        f"- Runs: `{data.get('runs')}`",
    ]
    failed = data.get("failed") or []
    lines.append(f"- Failed: `{', '.join(str(x) for x in failed) if failed else 'none'}`")
    checks = data.get("checks") or []
    if isinstance(checks, list) and checks:
        lines.append("")
        lines.append("| Check | Kind | Status | Exit | Duration (ms) |")
        lines.append("| --- | --- | --- | --- | --- |")
        for check in checks:
            if not isinstance(check, dict):
                continue
            lines.append(
                f"| `{check.get('name', '')}` | `{check.get('kind', '')}` | "
                f"`{check.get('status', '')}` | `{check.get('exit', '')}` | "
                f"`{check.get('durationMs', '')}` |"
            )
    return lines


def _list_logs(logs_dir: Path | None) -> tuple[list[str], int]:
    if logs_dir is None or not logs_dir.is_dir():
        return ["No log directory provided."], 0
    files = sorted(path for path in logs_dir.rglob("*") if path.is_file())
    if not files:
        return [f"No log files in `{logs_dir}`."], 0
    lines = [f"- `{path}` ({path.stat().st_size} bytes)" for path in files]
    return lines, len(files)


def build_review_brief(
    *,
    repo: Path,
    plan_file: Path,
    out_file: Path,
    base: str | None = None,
    logs_dir: Path | None = None,
    verify_json: Path | None = None,
) -> dict[str, Any]:
    root = repo.resolve()
    plan_path = plan_file if plan_file.is_absolute() else (root / plan_file)
    if not plan_path.is_file():
        raise DependencyError(f"plan file not found: {plan_path}")
    out_path = out_file if out_file.is_absolute() else (root / out_file)
    diff_path = Path(f"{out_path}.diff")

    plan_text = plan_path.read_text(encoding="utf-8")
    diffstat = ""
    full_diff = ""
    resolved_base = base
    if resolved_base is None and is_git_repo(root) and git_has_head(root):
        resolved_base = "HEAD"
    if resolved_base is not None:
        diffstat = git_diff(root, resolved_base, stat_only=True)
        full_diff = git_diff(root, resolved_base, stat_only=False)

    atomic_write_text(diff_path, full_diff)
    inline_diff, truncated = _bound_diff(full_diff, INLINE_DIFF_LIMIT)

    effective_verify = (
        (verify_json if verify_json.is_absolute() else root / verify_json)
        if verify_json is not None
        else (root / ".verify" / "artifacts" / "verify.json")
    )
    if verify_json is None and not effective_verify.is_file():
        effective_verify = None

    effective_logs: Path | None
    if logs_dir is not None:
        effective_logs = logs_dir if logs_dir.is_absolute() else (root / logs_dir)
    elif effective_verify is not None:
        candidate = effective_verify.parent / "logs"
        effective_logs = candidate if candidate.is_dir() else None
    else:
        effective_logs = None

    verify_lines = _summarize_verify(effective_verify)
    log_lines, log_count = _list_logs(effective_logs)

    diff_note = (
        f"Inline diff truncated at {len(inline_diff)} chars; full diff ({len(full_diff)} chars) at `{diff_path}`."
        if truncated
        else f"Full diff ({len(full_diff)} chars) written to `{diff_path}`."
    )

    sections = [
        "# Review Brief",
        "",
        "Transcript-free review input. Judge strictly from the plan, diff, verification summary, and log pointers.",
        "",
        "## Plan",
        "",
        plan_text.rstrip(),
        "",
        "## Diffstat",
        "",
        f"Base ref: `{resolved_base or 'none'}`",
        "",
        "```text",
        diffstat.rstrip() or "(no diffstat)",
        "```",
        "",
        "## Diff",
        "",
        diff_note,
        "",
        "```diff",
        inline_diff.rstrip() or "(empty diff)",
        "```",
        "",
        "## Verification Summary",
        "",
        *verify_lines,
        "",
        "## Log Pointers",
        "",
        *log_lines,
        "",
        "## Required `review.json` Schema",
        "",
        "```json",
        json.dumps(
            {
                "verdict": "approve|changes_requested",
                "findings": [
                    {
                        "severity": "high|medium|low",
                        "file": "path/to/file",
                        "line": 1,
                        "issue": "concrete defect",
                        "fix": "required change",
                    }
                ],
                "evidence": [
                    "file, line, check, or log path supporting the verdict"
                ],
            },
            indent=2,
        ),
        "```",
        "",
    ]
    atomic_write_text(out_path, "\n".join(sections))
    return {
        "schema": SCHEMA_VERSION,
        "verdict": "pass",
        "exit": EXIT_PASS,
        "out": str(out_path),
        "diffFile": str(diff_path),
        "base": resolved_base,
        "diffBytes": len(full_diff.encode("utf-8")),
        "diffTruncated": truncated,
        "logCount": log_count,
    }
