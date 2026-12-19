#!/usr/bin/env python3
"""skill_fix_trace.py — tier 1A trace proof for the skill_fix six-tiers plan.

Source reel: [00:24]-[01:12].

Read-only delegation to ``kem-observe`` (see ``glitch-cat/kem-observe/SKILL.md``):
this module only ever runs ``kem-observe status --json`` and
``kem-observe last --since <iso> --json``. It never runs ``kem-observe verify``
(that spawns a nonce prompt — a mutation target, not a read-only check).

Usage:
    skill_fix_trace.py [--since <ISO-8601-UTC-Z>] [--session-id <id>]
                       [--kem-observe <cmd>]

Exit codes: 0 = tier pass, 1 = tier fail, 3 = unconfigured. (2 = usage, from
argparse.) The JSON result is always printed to stdout.

Tier result shape (exact):
    {"tier": "1A", "status": "pass|fail|unconfigured|gap",
     "evidence": {...}, "detail": str}

Evidence is drawn only from the allowlisted trace fields
{traceId, uiUrl, sessionId, tokens, durationMs, errors, toolCount} — never
credentials or raw payloads. Pass requires: status exit 0 with ok=true and
healthy=true, plus last exit 0 parseable with ok=true and (no expected
session, or trace.sessionId matches it). Delegation exit 1/2 is fail;
exit 3, timeout/OSError, missing binary, unparseable JSON, session mismatch,
or healthy != true is unconfigured.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone

TIER = "1A"
TIMEOUT_SECONDS = 15
EVIDENCE_FIELDS = ("traceId", "uiUrl", "sessionId", "tokens", "durationMs", "errors", "toolCount")
LINK_FIELDS = ("traceId", "uiUrl", "sessionId", "tokens", "durationMs")
EXIT_BY_STATUS = {"pass": 0, "fail": 1, "gap": 1, "unconfigured": 3}


def _result(status: str, evidence: dict, detail: str) -> dict:
    return {"tier": TIER, "status": status, "evidence": evidence, "detail": detail}


def _run_delegation(
    cmd: list[str], *, no_trace_unconfigured: bool = False
) -> tuple[dict | None, dict | None]:
    """Run one kem-observe subcommand (pattern: skill_fix.run_check).

    Returns (payload, failure): exactly one is not None. ``failure`` is a
    finished tier result; ``payload`` is the parsed JSON envelope.
    """
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    except FileNotFoundError:
        return None, _result("unconfigured", {}, "kem-observe unavailable")
    except subprocess.TimeoutExpired:
        return None, _result("unconfigured", {}, "kem-observe timed out")
    except OSError:
        return None, _result("unconfigured", {}, "kem-observe unavailable")
    if proc.returncode == 3:
        return None, _result("unconfigured", {}, "kem-observe unconfigured (exit 3)")
    if proc.returncode in (1, 2):
        if no_trace_unconfigured and proc.returncode == 1:
            try:
                payload = json.loads(proc.stdout)
            except (ValueError, TypeError):
                payload = None
            if isinstance(payload, dict):
                data = payload.get("data")
                if isinstance(data, dict):
                    reason = data.get("reason")
                    if isinstance(reason, str) and "no opencode.turn trace found" in reason:
                        return None, _result("unconfigured", {}, reason)
        return None, _result("fail", {}, f"kem-observe exited {proc.returncode}")
    if proc.returncode != 0:
        return None, _result("unconfigured", {}, f"kem-observe exited {proc.returncode}")
    try:
        payload = json.loads(proc.stdout)
    except (ValueError, TypeError):
        return None, _result("unconfigured", {}, "unparseable kem-observe JSON")
    if not isinstance(payload, dict):
        return None, _result("unconfigured", {}, "unparseable kem-observe JSON")
    return payload, None


def _healthy_value(status_payload: dict):
    data = status_payload.get("data")
    if isinstance(data, dict):
        deployment = data.get("deployment")
        if isinstance(deployment, dict) and "healthy" in deployment:
            return deployment["healthy"]
        if "healthy" in data:
            return data["healthy"]
    if "healthy" in status_payload:
        return status_payload["healthy"]
    return None


def _trace_value(last_payload: dict):
    data = last_payload.get("data")
    if isinstance(data, dict) and isinstance(data.get("trace"), dict):
        return data["trace"]
    if isinstance(last_payload.get("trace"), dict):
        return last_payload["trace"]
    return None


def trace_tier(*, since_iso: str, session_id: str | None, kem_observe_cmd: list[str]) -> dict:
    """Run tier 1A: read-only status + last checks against kem-observe.

    Runs only ``status --json`` and ``last --since <since_iso> --json``.
    ``since_iso`` is passed verbatim (ISO-8601 UTC with Z, e.g.
    ``2026-12-12T00:00:00Z``); kem-observe has no --session filter, so the
    session match is checked here against trace.sessionId.
    """
    if not kem_observe_cmd:
        return _result("unconfigured", {}, "kem-observe unavailable")

    status_payload, failure = _run_delegation([*kem_observe_cmd, "status", "--json"])
    if failure is not None:
        return failure
    assert status_payload is not None
    if status_payload.get("ok") is not True:
        return _result("unconfigured", {}, "kem-observe status not ok")
    if _healthy_value(status_payload) is not True:
        return _result("unconfigured", {}, "kem-observe not healthy")

    last_payload, failure = _run_delegation(
        [*kem_observe_cmd, "last", "--since", since_iso, "--json"],
        no_trace_unconfigured=True,
    )
    if failure is not None:
        return failure
    assert last_payload is not None
    if last_payload.get("ok") is not True:
        return _result("unconfigured", {}, "kem-observe last not ok")
    trace = _trace_value(last_payload)
    if trace is None:
        return _result("unconfigured", {}, "kem-observe last returned no trace")
    if session_id is not None and trace.get("sessionId") != session_id:
        return _result("unconfigured", {}, "session mismatch")
    evidence = {k: trace[k] for k in EVIDENCE_FIELDS if k in trace}
    return _result("pass", evidence, "kem-observe trace found")


def round_trace_link(tier_result: dict) -> dict | None:
    """Extract the ledger-safe trace link subset from a pass tier result.

    Returns {traceId, uiUrl, sessionId, tokens, durationMs} (only fields
    present in evidence) when the tier passed, else None. No secrets or raw
    payloads are carried through.
    """
    if not isinstance(tier_result, dict) or tier_result.get("status") != "pass":
        return None
    evidence = tier_result.get("evidence")
    if not isinstance(evidence, dict):
        return {}
    return {k: evidence[k] for k in LINK_FIELDS if k in evidence}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--since",
        default=None,
        help="ISO-8601 UTC timestamp with Z (default: now)",
    )
    parser.add_argument("--session-id", default=None, help="expected session id to match")
    parser.add_argument(
        "--kem-observe",
        default="kem-observe",
        help="kem-observe command (default: kem-observe)",
    )
    args = parser.parse_args(argv)
    since_iso = args.since or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    result = trace_tier(
        since_iso=since_iso,
        session_id=args.session_id,
        kem_observe_cmd=[args.kem_observe],
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return EXIT_BY_STATUS.get(result["status"], 1)


if __name__ == "__main__":
    sys.exit(main())
