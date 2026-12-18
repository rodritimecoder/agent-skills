"""Pure step-alignment helpers for comparing two kem-observe traces."""

from __future__ import annotations

import datetime as dt
import difflib

STEP_TYPES = ("GENERATION", "TOOL")
GENERATION_DEFAULT_NAME = "opencode.generation"
TOOL_DEFAULT_NAME = "unknown"


def _parse_start(value: object) -> dt.datetime | None:
    if not isinstance(value, str) or not value:
        return None
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed


def _step_rows(rows: list[dict]) -> list[dict]:
    indexed: list[tuple[dt.datetime, int, dict]] = []
    epoch = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    for position, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("type") not in STEP_TYPES:
            continue
        indexed.append((_parse_start(row.get("startTime")) or epoch, position, row))
    indexed.sort(key=lambda item: (item[0], item[1]))
    return [row for _started, _position, row in indexed]


def _step_key(row: dict) -> dict:
    name = row.get("name")
    if isinstance(name, str) and name:
        chosen = name
    elif row.get("type") == "GENERATION":
        chosen = GENERATION_DEFAULT_NAME
    else:
        chosen = TOOL_DEFAULT_NAME
    return {"type": row.get("type"), "name": chosen}


def _row_tokens(row: dict) -> int | None:
    usage = row.get("usageDetails")
    if not isinstance(usage, dict):
        return None
    total = usage.get("total")
    if isinstance(total, (int, float)) and not isinstance(total, bool):
        return int(total)
    parts = [
        value
        for value in usage.values()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    ]
    return int(sum(parts)) if parts else None


def _side_tokens(steps: list[dict]) -> int | None:
    generation_rows = [row for row in steps if row.get("type") == "GENERATION"]
    if not generation_rows:
        return None
    values = [_row_tokens(row) for row in generation_rows]
    if any(value is None for value in values):
        return None
    return sum(value for value in values if value is not None)


def _deltas(steps_a: list[dict], steps_b: list[dict]) -> dict:
    tokens_a = _side_tokens(steps_a)
    tokens_b = _side_tokens(steps_b)
    tools_a = sum(1 for row in steps_a if row.get("type") == "TOOL")
    tools_b = sum(1 for row in steps_b if row.get("type") == "TOOL")
    errors_a = sum(1 for row in steps_a if str(row.get("level", "")).upper() == "ERROR")
    errors_b = sum(1 for row in steps_b if str(row.get("level", "")).upper() == "ERROR")
    return {
        "tokens": {
            "a": tokens_a,
            "b": tokens_b,
            "delta": None if tokens_a is None or tokens_b is None else tokens_b - tokens_a,
        },
        "tools": {"a": tools_a, "b": tools_b, "delta": tools_b - tools_a},
        "errors": {"a": errors_a, "b": errors_b, "delta": errors_b - errors_a},
    }


def align_steps(rows_a: list[dict], rows_b: list[dict]) -> dict:
    """Align two traces' step rows by (type, name) key with resynchronisation.

    Only GENERATION and TOOL rows are steps, taken in start order; the root
    and any other row types are excluded by the caller contract. A step key
    is ``{"type": ..., "name": ...}``: a missing GENERATION name defaults to
    ``"opencode.generation"`` and a missing TOOL name defaults to
    ``"unknown"`` (the nameless-tool convention used by episode tool counts
    in deploy.py). Tool inputs are not part of the key.

    Alignment runs ``difflib.SequenceMatcher`` (``autojunk=False``) over the
    two ``(type, name)`` key sequences and translates its opcodes in walk
    order, so shared steps after an inserted or deleted step resynchronise
    to ``equal`` again. An ``equal`` opcode gives ``equal`` entries per
    paired step (key = the common key); a ``delete`` opcode gives ``delete``
    entries (a-only, ``bIndex`` None, key = the a key); an ``insert`` opcode
    gives ``insert`` entries (b-only, ``aIndex`` None, key = the b key); a
    ``replace`` opcode decomposes by position: a/b steps pair up to
    ``min(len_a, len_b)`` as ``diverge`` entries (key ``{"a": keyA, "b":
    keyB}``), excess a steps as ``delete`` and excess b steps as ``insert``.
    There is no ``replace`` status token. Entries keep opcode walk order
    with sequential ``index``, so steps and deltas ordering is deterministic.

    Returns ``{"steps", "firstDivergence", "deltas", "basis"}``. Each step
    entry is ``{"index", "status", "aIndex", "bIndex", "key"}`` where
    ``index`` is the walk position, ``aIndex``/``bIndex`` are positions
    within each side's step list (None on the absent side of an
    insert/delete), and ``key`` is the common key for equal, the present
    side's key for insert/delete, or ``{"a": keyA, "b": keyB}`` for
    diverge. ``equal`` means key-equal only (same type and name; tool
    inputs are not compared, so differing shell payloads do NOT produce a
    divergence). ``firstDivergence`` is ``{"stepIndex", "a", "b"}`` for the
    first non-equal entry, with ``a``/``b`` holding each side's step key or
    None, or None when every entry is equal. ``basis`` records the key
    fields [``type``, ``name``], that tool inputs are not compared, that
    resynchronisation is via SequenceMatcher opcodes, and the missing-name
    defaults. ``deltas`` covers tokens (summed GENERATION usageDetails
    totals; a side with no GENERATION steps, or with any GENERATION step
    lacking a token count, has tokens None and delta None when either side
    is None), tools (TOOL step counts) and errors (level ERROR step counts)
    only, each as ``{"a": ..., "b": ..., "delta": b - a}``.
    """
    steps_a = _step_rows(rows_a)
    steps_b = _step_rows(rows_b)
    keys_a = [_step_key(row) for row in steps_a]
    keys_b = [_step_key(row) for row in steps_b]
    seq_a = [(key["type"], key["name"]) for key in keys_a]
    seq_b = [(key["type"], key["name"]) for key in keys_b]
    matcher = difflib.SequenceMatcher(a=seq_a, b=seq_b, autojunk=False)
    entries: list[dict] = []
    for tag, a_start, a_end, b_start, b_end in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(a_end - a_start):
                a_index = a_start + offset
                entries.append(
                    {
                        "index": len(entries),
                        "status": "equal",
                        "aIndex": a_index,
                        "bIndex": b_start + offset,
                        "key": dict(keys_a[a_index]),
                    }
                )
        elif tag == "delete":
            for a_index in range(a_start, a_end):
                entries.append(
                    {
                        "index": len(entries),
                        "status": "delete",
                        "aIndex": a_index,
                        "bIndex": None,
                        "key": dict(keys_a[a_index]),
                    }
                )
        elif tag == "insert":
            for b_index in range(b_start, b_end):
                entries.append(
                    {
                        "index": len(entries),
                        "status": "insert",
                        "aIndex": None,
                        "bIndex": b_index,
                        "key": dict(keys_b[b_index]),
                    }
                )
        else:
            paired = min(a_end - a_start, b_end - b_start)
            for offset in range(paired):
                a_index = a_start + offset
                b_index = b_start + offset
                entries.append(
                    {
                        "index": len(entries),
                        "status": "diverge",
                        "aIndex": a_index,
                        "bIndex": b_index,
                        "key": {"a": dict(keys_a[a_index]), "b": dict(keys_b[b_index])},
                    }
                )
            for a_index in range(a_start + paired, a_end):
                entries.append(
                    {
                        "index": len(entries),
                        "status": "delete",
                        "aIndex": a_index,
                        "bIndex": None,
                        "key": dict(keys_a[a_index]),
                    }
                )
            for b_index in range(b_start + paired, b_end):
                entries.append(
                    {
                        "index": len(entries),
                        "status": "insert",
                        "aIndex": None,
                        "bIndex": b_index,
                        "key": dict(keys_b[b_index]),
                    }
                )
    first_divergence: dict | None = None
    for entry in entries:
        if entry["status"] == "equal":
            continue
        first_divergence = {
            "stepIndex": entry["index"],
            "a": dict(keys_a[entry["aIndex"]]) if entry["aIndex"] is not None else None,
            "b": dict(keys_b[entry["bIndex"]]) if entry["bIndex"] is not None else None,
        }
        break
    return {
        "steps": entries,
        "firstDivergence": first_divergence,
        "deltas": _deltas(steps_a, steps_b),
        "basis": {
            "keyFields": ["type", "name"],
            "toolInputsCompared": False,
            "resynchronisation": True,
            "missingNameDefaults": {
                "GENERATION": GENERATION_DEFAULT_NAME,
                "TOOL": TOOL_DEFAULT_NAME,
            },
        },
    }
