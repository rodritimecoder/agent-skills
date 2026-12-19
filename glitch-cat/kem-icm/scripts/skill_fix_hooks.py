#!/usr/bin/env python3
"""skill_fix_hooks.py — Tier 3A hook audit and prune drift guard for skill_fix.

Source contract [02:18]:
- ``hook_audit.py [--root DIR] [--json]`` emits one JSON object
  ``{root, ok, inventory, conflicts}``; exit 0 = no conflicts,
  1 = conflicts found, 2 = usage error.
- Line normalization byte-matches ``duplicate_lines`` in ``skill_fix.py``:
  strip ``[D]``/``[P]``/``[H]`` tags, lowercase, non-alnum to space,
  collapse whitespace, strip a leading enumerator.
- Visibility byte-matches ``visible_lines`` in ``skill_fix.py``: YAML
  frontmatter and fenced code blocks are excluded, and only list-item
  lines are prunable.

This module only reads guard-hooks state through ``hook_audit``; it has
no file-mutation helpers of its own.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

_TAG_STRIP_RE = re.compile(r"\[(?:D|P|H)\]\s*")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9 ]")
_WHITESPACE_RE = re.compile(r"\s+")
_ENUMERATOR_RE = re.compile(r"^\d+ ")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")

_HOOK_AUDIT_TIMEOUT_SECONDS = 15


def normalize_line(line: str) -> str:
    """Normalize *line* exactly as ``duplicate_lines`` does [02:18].

    Strip ``[D]``/``[P]``/``[H]`` tags, lowercase, map non-alnum to space,
    collapse whitespace, then strip a leading enumerator.
    """
    norm = _TAG_STRIP_RE.sub("", line)
    norm = _NON_ALNUM_RE.sub(" ", norm.lower())
    norm = _WHITESPACE_RE.sub(" ", norm).strip()
    norm = _ENUMERATOR_RE.sub("", norm)
    return norm


def candidate_id(normalized_text: str) -> str:
    """Return the 12-char sha1 id of the full *normalized_text* [02:18]."""
    return hashlib.sha1(normalized_text.encode()).hexdigest()[:12]


def _visible_list_item_lines(lines: list[str]) -> dict[int, str]:
    """Map 1-based line numbers to lines that are visible list items.

    Mirrors ``visible_lines`` in skill_fix.py (frontmatter/fence gate)
    combined with the list-item gate used by ``duplicate_lines``.
    """
    out: dict[int, str] = {}
    in_frontmatter = False
    in_fence = False
    for lineno, line in enumerate(lines, start=1):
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
        if not in_fence and _LIST_ITEM_RE.match(line):
            out[lineno] = line
    return out


def _prune_entries(prune: object) -> list[object] | None:
    """Extract the entry list from a prune dict, or None if unrecognised."""
    if isinstance(prune, list):
        return list(prune)
    if not isinstance(prune, dict):
        return None
    for key in ("entries", "prune", "items", "deletes"):
        if key in prune:
            value = prune[key]
            if isinstance(value, list):
                return list(value)
            if isinstance(value, dict):
                entries: list[object] = []
                for raw_line, entry in value.items():
                    if isinstance(entry, dict):
                        merged = dict(entry)
                        merged.setdefault("line", raw_line)
                        entries.append(merged)
                    else:
                        entries.append(entry)
                return entries
            return None
    if "line" in prune or "expect" in prune or "action" in prune:
        return [prune]
    return None


def validate_prune(lines: list[str], prune: dict) -> list[str]:
    """Drift-guard a prune plan against *lines* without mutating either [02:18].

    Each entry needs an ``int`` line naming a visible list-item line, an
    ``expect`` substring present in that line, and ``action`` equal to
    ``"delete"``. Returns error strings; an empty list means valid.
    """
    errors: list[str] = []
    entries = _prune_entries(prune)
    if entries is None:
        return ["prune: expected a dict with an 'entries' list or a single entry"]
    visible = _visible_list_item_lines(lines)
    for index, entry in enumerate(entries):
        where = f"prune entry {index}"
        if not isinstance(entry, dict):
            errors.append(f"{where}: entry is not an object")
            continue
        action = entry.get("action")
        if action != "delete":
            errors.append(f"{where}: action must be 'delete', got {action!r}")
        lineno = entry.get("line")
        if isinstance(lineno, bool) or not isinstance(lineno, int):
            errors.append(f"{where}: line must be an int, got {lineno!r}")
            continue
        where = f"prune entry {index} (line {lineno})"
        if lineno not in visible:
            errors.append(f"{where}: line is not a visible list-item line")
            continue
        expect = entry.get("expect", entry.get("expected"))
        if not isinstance(expect, str) or not expect:
            errors.append(f"{where}: expect must be a non-empty string")
            continue
        if expect not in visible[lineno]:
            errors.append(f"{where}: expect {expect!r} not found in line (drift)")
    return errors


def _tier(status: str, evidence: dict, detail: str) -> dict:
    return {"tier": "3A", "status": status, "evidence": evidence, "detail": detail}


def _conflict_names(conflicts: list) -> list[str]:
    names: list[str] = []
    for conflict in conflicts:
        if isinstance(conflict, dict):
            name = conflict.get("id", conflict.get("name", ""))
            names.append(str(name) if name else json.dumps(conflict, sort_keys=True))
        else:
            names.append(str(conflict))
    return names


def hooks_tier(*, guard_root: Path, hook_audit_cmd: list[str]) -> dict:
    """Run hook_audit bounded and map its exit contract to a Tier 3A result [02:18].

    Exit 0 -> pass, 1 -> fail (evidence carries the conflict count and
    names), 2 -> fail with a usage detail. Timeout, OSError, a missing
    command, or unparseable JSON -> unconfigured.
    """
    cmd = [str(part) for part in hook_audit_cmd]
    if not cmd:
        return _tier(
            "unconfigured",
            {"ok": False, "conflicts": 0, "conflict_names": [], "names": [], "exit": None},
            "hook_audit: unconfigured (empty hook_audit_cmd)",
        )
    try:
        proc = subprocess.run(
            [*cmd, "--root", str(guard_root), "--json"],
            capture_output=True,
            text=True,
            timeout=_HOOK_AUDIT_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return _tier(
            "unconfigured",
            {"ok": False, "conflicts": 0, "conflict_names": [], "names": [], "exit": None},
            f"hook_audit: unconfigured (timed out after {_HOOK_AUDIT_TIMEOUT_SECONDS}s)",
        )
    except OSError as exc:
        return _tier(
            "unconfigured",
            {"ok": False, "conflicts": 0, "conflict_names": [], "names": [], "exit": None},
            f"hook_audit: unconfigured ({exc})",
        )

    if proc.returncode == 2:
        snippet = (proc.stderr or proc.stdout).strip().splitlines()
        tail = snippet[-1][:200] if snippet else ""
        return _tier(
            "fail",
            {"ok": False, "conflicts": 0, "conflict_names": [], "names": [], "exit": 2},
            f"hook_audit usage error (exit 2): {tail}".rstrip(),
        )

    if proc.returncode not in (0, 1):
        snippet = (proc.stderr or proc.stdout).strip().splitlines()
        tail = snippet[-1][:200] if snippet else ""
        return _tier(
            "unconfigured",
            {"ok": False, "conflicts": 0, "conflict_names": [], "names": [], "exit": proc.returncode},
            f"hook_audit: unconfigured (unexpected exit {proc.returncode}: {tail})".rstrip(),
        )

    try:
        payload = json.loads(proc.stdout)
    except (ValueError, TypeError) as exc:
        return _tier(
            "unconfigured",
            {"ok": False, "conflicts": 0, "conflict_names": [], "names": [], "exit": proc.returncode},
            f"hook_audit: unconfigured (unparseable JSON: {exc})",
        )
    if not isinstance(payload, dict) or not isinstance(payload.get("conflicts"), list):
        return _tier(
            "unconfigured",
            {"ok": False, "conflicts": 0, "conflict_names": [], "names": [], "exit": proc.returncode},
            "hook_audit: unconfigured (JSON missing conflicts list)",
        )

    conflicts = payload["conflicts"]
    names = _conflict_names(conflicts)
    ok = payload.get("ok", proc.returncode == 0)
    evidence = {
        "ok": bool(ok),
        "conflicts": len(conflicts),
        "conflict_names": names,
        "names": list(names),
        "exit": proc.returncode,
    }
    if proc.returncode == 0:
        return _tier("pass", evidence, "hook_audit: no conflicts")
    joined = ", ".join(names) if names else "(unnamed)"
    return _tier("fail", evidence, f"hook_audit: {len(conflicts)} conflict(s): {joined}")
