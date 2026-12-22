from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
DEFAULT_LIMIT = 10
ACTIONS = ("last", "history", "diff", "details")
CATEGORY_KEYS = (
    "toolResults",
    "assistant",
    "systemTools",
    "skills",
    "systemPrompt",
    "userRules",
    "mcpTools",
    "userInput",
    "checkpoint",
)
CHANGED_KINDS = (
    ("skills", "name"),
    ("contextFiles", "path"),
    ("tools", "name"),
)


class ContextError(RuntimeError):
    """A read-side context ledger failure (exit 1)."""

    exit_code = 1


class ContextUsageError(ValueError):
    """A context command argument error (exit 2)."""

    exit_code = 2


def ledger_path() -> Path:
    configured = os.environ.get("KEM_OBSERVE_CONTEXT_LEDGER", "").strip()
    if configured:
        return Path(os.path.expanduser(configured))
    return Path.home() / ".local" / "share" / "kem-observe" / "langfuse" / "context.jsonl"


def load_records(path: Path | None = None) -> list[dict[str, Any]]:
    """Read the JSONL ledger without creating or modifying anything."""
    ledger = path if path is not None else ledger_path()
    try:
        data = ledger.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ContextError(f"context ledger not found: {ledger}") from exc
    except IsADirectoryError as exc:
        raise ContextError(f"context ledger is not a regular file: {ledger}") from exc
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(data.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except (TypeError, ValueError) as exc:
            raise ContextError(f"corrupt context ledger line {ledger}:{line_number}") from exc
        if not isinstance(record, dict):
            raise ContextError(f"corrupt context ledger line {ledger}:{line_number}")
        records.append(record)
    if not records:
        raise ContextError(f"context ledger is empty: {ledger}")
    return records


def _validate_session(session: Any) -> str | None:
    if session is None:
        return None
    if not isinstance(session, str) or not session or any(ch.isspace() for ch in session):
        raise ContextUsageError("--session must be a non-empty id")
    return session


def _validate_limit(limit: Any) -> int:
    if isinstance(limit, bool):
        raise ContextUsageError("--limit must be a positive integer")
    if isinstance(limit, int):
        value = limit
    elif isinstance(limit, str) and limit.isdigit():
        value = int(limit)
    else:
        raise ContextUsageError("--limit must be a positive integer")
    if value <= 0:
        raise ContextUsageError("--limit must be a positive integer")
    return value


def _newest_first(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return list(reversed(records))


def _matching(records: list[dict[str, Any]], session: str | None) -> list[dict[str, Any]]:
    newest = _newest_first(records)
    if session is None:
        return newest
    matched = [record for record in newest if record.get("sessionId") == session]
    if not matched:
        raise ContextError(f"unknown session: {session}")
    return matched


def _summary(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "ts": row.get("ts"),
        "sessionId": row.get("sessionId"),
        "provider": row.get("provider"),
        "model": row.get("model"),
        "usedTokens": row.get("usedTokens"),
        "contextWindow": row.get("contextWindow"),
        "percent": row.get("percent"),
        "freeTokens": row.get("freeTokens"),
    }


def _categories(row: dict[str, Any]) -> dict[str, int]:
    raw = row.get("categories")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, int] = {}
    for key, value in raw.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[str(key)] = int(value)
    return out


def _detail_map(row: dict[str, Any], kind: str, key: str) -> dict[str, int]:
    details = row.get("details")
    if not isinstance(details, dict):
        return {}
    items = details.get(kind)
    if not isinstance(items, list):
        return {}
    out: dict[str, int] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get(key)
        tokens = item.get("tokens")
        if not isinstance(name, str) or isinstance(tokens, bool) or not isinstance(tokens, (int, float)):
            continue
        out[name] = int(tokens)
    return out


def _changed_entries(from_row: dict[str, Any], to_row: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    changed: dict[str, list[dict[str, Any]]] = {}
    for kind, key in CHANGED_KINDS:
        before = _detail_map(from_row, kind, key)
        after = _detail_map(to_row, kind, key)
        entries: list[dict[str, Any]] = []
        for name in sorted(set(before) | set(after)):
            if name not in before:
                entries.append({key: name, "delta": after[name], "status": "added"})
            elif name not in after:
                entries.append({key: name, "delta": -before[name], "status": "removed"})
            else:
                delta = after[name] - before[name]
                if delta != 0:
                    entries.append({key: name, "delta": delta, "status": "changed"})
        changed[kind] = entries
    return changed


def _diff(records: list[dict[str, Any]], session: str | None, ledger_text: str) -> dict[str, Any]:
    newest = _newest_first(records)
    effective_session = session
    if effective_session is None:
        effective_session = newest[0].get("sessionId")
        if not isinstance(effective_session, str):
            effective_session = None
    if effective_session is not None:
        session_rows = [row for row in newest if row.get("sessionId") == effective_session]
    else:
        session_rows = newest
    if len(session_rows) < 2:
        raise ContextError(
            f"context diff requires at least two rows for session {effective_session}"
        )
    to_row = session_rows[0]
    from_row = session_rows[1]
    from_categories = _categories(from_row)
    to_categories = _categories(to_row)
    bucket_order = [*CATEGORY_KEYS]
    for key in (*from_categories.keys(), *to_categories.keys()):
        if key not in bucket_order:
            bucket_order.append(key)
    deltas = {
        key: to_categories.get(key, 0) - from_categories.get(key, 0)
        for key in bucket_order
    }
    return {
        "ok": True,
        "action": "diff",
        "ledger": ledger_text,
        "session": effective_session,
        "from": _summary(from_row),
        "to": _summary(to_row),
        "deltas": deltas,
        "changed": _changed_entries(from_row, to_row),
    }


def run(
    action: str = "last",
    session: str | None = None,
    limit: int = DEFAULT_LIMIT,
    *,
    ledger: str | Path | None = None,
) -> dict[str, Any]:
    if action not in ACTIONS:
        raise ContextUsageError(
            f"context action must be one of: {', '.join(ACTIONS)}"
        )
    session = _validate_session(session)
    limit = _validate_limit(limit)
    path = Path(ledger) if ledger is not None else ledger_path()
    records = load_records(path)
    ledger_text = str(path)

    if action == "last":
        rows = _matching(records, session)
        return {
            "ok": True,
            "action": "last",
            "ledger": ledger_text,
            "session": session,
            "record": rows[0],
        }

    if action == "history":
        rows = _matching(records, session)
        selected = rows[:limit]
        return {
            "ok": True,
            "action": "history",
            "ledger": ledger_text,
            "session": session,
            "limit": limit,
            "count": len(selected),
            "rows": [
                {
                    **_summary(row),
                    "categories": _categories(row),
                }
                for row in selected
            ],
        }

    if action == "details":
        rows = _matching(records, session)
        record = rows[0]
        return {
            "ok": True,
            "action": "details",
            "ledger": ledger_text,
            "session": session,
            "record": {
                "ts": record.get("ts"),
                "sessionId": record.get("sessionId"),
                "usedTokens": record.get("usedTokens"),
                "contextWindow": record.get("contextWindow"),
                "percent": record.get("percent"),
                "freeTokens": record.get("freeTokens"),
                "details": record.get("details") or {},
            },
        }

    return _diff(records, session, ledger_text)
