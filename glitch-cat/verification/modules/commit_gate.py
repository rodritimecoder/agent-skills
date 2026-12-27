from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from common import (
    EXIT_FAIL,
    EXIT_PASS,
    SCHEMA_VERSION,
    git_has_staged_changes,
    git_has_unstaged_changes,
    git_tree_sha,
    is_git_repo,
)


def _fail(
    reason: str,
    *,
    mode: str,
    verify_path: Path,
    current_tree: str | None = None,
    recorded_tree: str | None = None,
    unstaged_changes: bool = False,
) -> dict[str, Any]:
    return {
        "schema": SCHEMA_VERSION,
        "verdict": "fail",
        "exit": EXIT_FAIL,
        "mode": mode,
        "treeSha": current_tree,
        "recordedTreeSha": recorded_tree,
        "verifyJson": str(verify_path),
        "unstagedChanges": unstaged_changes,
        "detail": reason,
    }


def check_commit(
    *,
    repo: Path,
    verify_json: Path | None = None,
    staged: bool = False,
    head: bool = False,
    tool_name: str = "kem-verify",
) -> dict[str, Any]:
    root = repo.resolve()
    verify_path = (
        (verify_json if verify_json.is_absolute() else root / verify_json)
        if verify_json is not None
        else (root / ".verify" / "artifacts" / "verify.json")
    )
    in_git = is_git_repo(root)
    if staged:
        mode = "staged"
    elif head:
        mode = "head"
    elif in_git and git_has_staged_changes(root):
        mode = "staged"
    else:
        mode = "head"

    unstaged = git_has_unstaged_changes(root) if in_git else False
    if not verify_path.is_file():
        return _fail(
            f"verify.json not found: {verify_path}",
            mode=mode,
            verify_path=verify_path,
            unstaged_changes=unstaged,
        )
    try:
        data = json.loads(verify_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return _fail(
            f"malformed verify.json: {exc}",
            mode=mode,
            verify_path=verify_path,
            unstaged_changes=unstaged,
        )
    if not isinstance(data, dict):
        return _fail(
            "verify.json must be a JSON object",
            mode=mode,
            verify_path=verify_path,
            unstaged_changes=unstaged,
        )
    if data.get("schema") != SCHEMA_VERSION:
        return _fail(
            f"unsupported verify.json schema: {data.get('schema')!r}",
            mode=mode,
            verify_path=verify_path,
            unstaged_changes=unstaged,
        )

    recorded_tree = data.get("treeSha")
    if data.get("verdict") != "pass" or data.get("exit") != EXIT_PASS:
        return _fail(
            f"verify.json did not pass (verdict={data.get('verdict')!r}, exit={data.get('exit')!r})",
            mode=mode,
            verify_path=verify_path,
            recorded_tree=recorded_tree if isinstance(recorded_tree, str) else None,
            unstaged_changes=unstaged,
        )
    if not isinstance(recorded_tree, str) or not recorded_tree.strip():
        return _fail(
            "verify.json is missing a non-null treeSha",
            mode=mode,
            verify_path=verify_path,
            unstaged_changes=unstaged,
        )
    if not in_git:
        return _fail(
            f"not a git repository: {root}",
            mode=mode,
            verify_path=verify_path,
            recorded_tree=recorded_tree,
        )
    current_tree = git_tree_sha(root, mode=mode)
    if not current_tree:
        return _fail(
            f"cannot compute git tree SHA for mode '{mode}'",
            mode=mode,
            verify_path=verify_path,
            recorded_tree=recorded_tree,
            unstaged_changes=unstaged,
        )
    if recorded_tree != current_tree:
        return _fail(
            f"stale verify.json treeSha {recorded_tree} != current {mode} tree {current_tree}",
            mode=mode,
            verify_path=verify_path,
            current_tree=current_tree,
            recorded_tree=recorded_tree,
            unstaged_changes=unstaged,
        )
    return {
        "schema": SCHEMA_VERSION,
        "verdict": "pass",
        "exit": EXIT_PASS,
        "mode": mode,
        "treeSha": current_tree,
        "recordedTreeSha": recorded_tree,
        "verifyJson": str(verify_path),
        "unstagedChanges": unstaged,
        "trailer": f"Verified-by: {tool_name} tree={current_tree}",
    }
