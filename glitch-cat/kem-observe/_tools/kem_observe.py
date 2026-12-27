#!/usr/bin/env python3
"""Operator CLI for local Langfuse tracing through the official OpenCode plugin."""

from __future__ import annotations

import argparse
import importlib
import json
import math
import os
import re
import secrets
import subprocess
import sys
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

UI_URL = "http://127.0.0.1:3000"
LANGFUSE_DUAL_KEY_CONFLICT = (
    "LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY override managed Langfuse credentials"
)
EXIT_PASS = 0
EXIT_RUNTIME = 1
EXIT_USAGE = 2
EXIT_UNCONFIGURED = 3
VERIFY_TIMEOUT_SECONDS = 30
VERIFY_INTERVAL_SECONDS = 1
LATEST_LOOKBACK_MINUTES = 7 * 24 * 60
_TOOL_DIR = Path(__file__).resolve().parent
if str(_TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOL_DIR))


class CliError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code = code
        self.data = data


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kem-observe",
        description="Operate local Langfuse v4 and official OpenCode tracing.",
        epilog=(
            "Exit codes: 0 pass; 1 runtime failure; 2 usage; "
            "3 missing dependency or unconfigured."
        ),
    )
    parser.add_argument("--json", action="store_true", help="Emit one JSON envelope")
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name: str, help_text: str) -> argparse.ArgumentParser:
        child = sub.add_parser(name, help=help_text, description=help_text)
        child.add_argument(
            "--json",
            action="store_true",
            default=argparse.SUPPRESS,
            help="Emit one JSON envelope",
        )
        return child

    setup = command(
        "setup",
        "Preflight, deploy, start, enable OpenCode tracing, and run doctor.",
    )
    setup.add_argument(
        "--force",
        action="store_true",
        help="Back up and replace unowned Langfuse credentials.",
    )
    setup.add_argument(
        "--allow-env-override",
        action="store_true",
        help="Allow explicit LANGFUSE_PUBLIC_KEY/SECRET_KEY environment overrides.",
    )

    command("up", "Create/start the deployment and wait for readiness.")
    command("down", "Stop/remove containers without removing volumes.")
    command("status", "Show read-only deployment and OpenCode configuration status.")
    command("doctor", "Run read-only dependency, health, permission, and config checks.")
    open_command = command("open", "Open the stock Langfuse UI or the newest turn timeline.")
    open_command.add_argument(
        "--last",
        action="store_true",
        help="Open the newest turn directly in Langfuse's timeline view.",
    )
    open_command.add_argument(
        "--trace",
        help="Open this trace id's timeline view (instead of --last).",
    )
    open_command.add_argument(
        "--session",
        help="Open the newest turn for this session id (session-scoped --last).",
    )
    open_command.add_argument(
        "--harness",
        choices=("opencode", "pi", "agy", "all"),
        default="opencode",
        help="Harness turn roots to search when using --last/--session (default: opencode).",
    )

    last = command("last", "Show the newest turn as a ready-to-open timeline link.")
    last.add_argument(
        "--since",
        help="ISO-8601 lower time bound (default: 7 days ago).",
    )
    last.add_argument(
        "--session",
        help="Only the newest turn for this session id (Langfuse-side filter).",
    )
    last.add_argument(
        "--harness",
        choices=("opencode", "pi", "agy", "all"),
        default="opencode",
        help="Harness turn roots to search (default: opencode).",
    )

    episodes_command = command(
        "episodes",
        "Segment recent turns into skill episodes (read-side rollup; no capture change). "
        "Skill matching includes harness-injected skills ([kem mode:skill:<id>], "
        "turn-level, anchorKind skill-injected-turn; injected is not invoked). "
        "With --skill, scans up to the 200 newest traces.",
    )
    episodes_command.add_argument(
        "--since",
        help="ISO-8601 lower time bound (default: 7 days ago).",
    )
    episodes_command.add_argument(
        "--skill",
        help="Only episodes for this skill id (e.g. browser). Includes harness-injected "
        "skills ([kem mode:skill:<id>], turn-level, anchorKind skill-injected-turn; "
        "injected is not invoked). Scans up to the 200 newest traces.",
    )
    episodes_command.add_argument(
        "--trace",
        help="Only this trace id.",
    )
    episodes_command.add_argument(
        "--harness",
        choices=("opencode", "pi", "agy", "all"),
        default="opencode",
        help="Harness turn roots to search (default: opencode).",
    )

    score = command(
        "score",
        "Record an external check result as a score on a trace (value supplied by caller).",
    )
    score.add_argument("--trace", required=True, help="Trace id to score.")
    score.add_argument("--name", required=True, help="Score name, e.g. verification.")
    score.add_argument("--value", required=True, type=float, help="Finite numeric check result.")
    score.add_argument(
        "--comment",
        required=True,
        help="Required provenance note naming the check that produced the value.",
    )
    score.add_argument("--skill", help="Skill id this check belongs to (label only).")
    score.add_argument("--observation", help="Observation id within the trace, if any.")

    diff_command = command(
        "diff",
        "Compare two traces step-by-step (tokens, tools, errors, duration).",
    )
    diff_command.add_argument(
        "--trace",
        action="append",
        dest="traces",
        help="Trace id to compare (repeat exactly twice).",
    )
    diff_command.add_argument(
        "--skill",
        help="Only steps in the first matching episode for this skill id "
        "(inferred anchor span: anchor to next anchor or turn end; "
        "includes trailing same-turn work after the skill step).",
    )

    evaluate_command = command(
        "evaluate",
        "Run a skill's registry check and record it as a trace score.",
    )
    evaluate_command.add_argument("--skill", required=True, help="Registered skill id.")
    evaluate_command.add_argument("--trace", required=True, help="Trace id to score.")
    evaluate_command.add_argument("--observation", help="Observation id within the trace, if any.")
    evaluate_command.add_argument(
        "--force",
        action="store_true",
        help="Allow recording a duplicate score.",
    )

    context_command = command(
        "context",
        "Read the local Pi context ledger (last, history, diff, details; read-only).",
    )
    context_command.add_argument(
        "action",
        nargs="?",
        default="last",
        help="Action: last|history|diff|details (default: last).",
    )
    context_command.add_argument("--session", help="Only rows for this session id.")
    context_command.add_argument(
        "--limit",
        help="Maximum history rows (positive int, default 10).",
    )

    verify = command(
        "verify",
        "Run a nonce prompt and prove its root plus GENERATION through Observations API v2.",
    )
    verify.add_argument(
        "--nonce",
        help="Unique URL-safe nonce (generated when omitted).",
    )
    verify.add_argument(
        "--since",
        help="Inclusive ISO-8601 lower time bound (default: 15 minutes ago).",
    )

    command("disable", "Remove only managed OpenCode tracing configuration.")
    enable = command("enable", "Install/configure the pinned official OpenCode plugin.")
    enable.add_argument(
        "--force",
        action="store_true",
        help="Back up and replace unowned Langfuse credentials.",
    )

    sessions_cmd = command("sessions", "List recent sessions from local JSONL traces (read-only).")
    sessions_cmd.add_argument("--since", default="7d")
    sessions_cmd.add_argument("--harness", default="all")

    session_cmd = command("session", "List local JSONL traces for one session (read-only).")
    session_cmd.add_argument("id")
    session_cmd.add_argument("--harness", default="all")

    show_cmd = command("show", "Show a local JSONL trace's span table or a single span (read-only).")
    show_cmd.add_argument("trace")
    show_cmd.add_argument("--all", action="store_true")
    show_cmd.add_argument("--span")
    show_cmd.add_argument("--harness", default="all")

    artifact_cmd = command("artifact", "Print local artifact file path(s) for a span (read-only).")
    artifact_cmd.add_argument("trace")
    artifact_cmd.add_argument("--span", required=True)
    artifact_cmd.add_argument("--harness", default="all")

    mcp_cmd = command("mcp", "Aggregate MCP calls, latency, and timeouts across local traces (read-only).")
    mcp_cmd.add_argument("--since", default="7d")
    mcp_cmd.add_argument("--group")
    mcp_cmd.add_argument("--harness", default="all")
    mcp_cmd.add_argument("--session")

    capture_cmd = command("capture", "Inspect or toggle the local trace capture kill switch.")
    capture_cmd.add_argument("action", nargs="?", default="status", choices=("on", "off", "status"))

    prune_cmd = command("prune", "Delete old/oversized local trace and artifact files only.")
    prune_cmd.add_argument("--max-days", type=int, default=30)
    prune_cmd.add_argument("--max-mb", type=float, default=500)
    prune_cmd.add_argument("--dry-run", action="store_true")

    return parser


def _load_module(name: str) -> Any:
    try:
        if __package__:
            return importlib.import_module(f"{__package__}.{name}")
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name != name:
            raise
        raise CliError(3, f"missing {name} module; reinstall or repair kem-observe") from exc


def _failure_code(result: Any) -> int:
    if not isinstance(result, dict):
        return EXIT_RUNTIME
    for key in ("exitCode", "exit_code", "exit", "code"):
        value = result.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value in (1, 2, 3):
            return value
    status = str(result.get("status", "")).lower()
    if status in {"unconfigured", "missing", "missing_dependency", "dependency"}:
        return EXIT_UNCONFIGURED
    if str(result.get("errorType", "")).lower() in {
        "dependency",
        "missing_dependency",
        "unconfigured",
    }:
        return EXIT_UNCONFIGURED
    return EXIT_RUNTIME


def _ensure_success(result: Any, label: str) -> dict[str, Any]:
    if result is None:
        return {}
    if isinstance(result, dict):
        status = str(result.get("status", "")).lower()
        failed = (
            result.get("ok") is False
            or result.get("success") is False
            or status in {
                "fail",
                "failed",
                "error",
                "unhealthy",
                "unconfigured",
                "not_configured",
                "missing",
                "missing_dependency",
                "dependency",
            }
        )
        if not failed:
            return result
        detail = result.get("error") or result.get("message") or result.get("detail")
        message = f"{label} failed"
        if detail:
            message += f": {detail}"
        raise CliError(_failure_code(result), message, result)
    if result is False:
        raise CliError(EXIT_RUNTIME, f"{label} failed", result)
    return {"result": result}


def _invoke(function: Callable[..., Any], *args: Any, **kwargs: Any) -> dict[str, Any]:
    label = getattr(function, "__name__", "operation")
    return _ensure_success(function(*args, **kwargs), label)


def _summary(deploy: Any, opencode: Any) -> dict[str, Any]:
    return {
        "deployment": _invoke(deploy.status),
        "opencode": _invoke(opencode.status),
    }


def _doctor(deploy: Any, opencode: Any) -> dict[str, Any]:
    return {
        "deployment": _invoke(deploy.doctor),
        "opencode": _invoke(opencode.status),
    }


def _only_dual_key_conflict(result: Any) -> bool:
    if not isinstance(result, dict) or result.get("ok") is not False:
        return False
    errors = result.get("errors")
    return isinstance(errors, list) and errors == [LANGFUSE_DUAL_KEY_CONFLICT]


def _setup(deploy: Any, opencode: Any, force: bool, allow_env_override: bool) -> dict[str, Any]:
    steps: list[dict[str, Any]] = []

    def run(name: str, function: Callable[..., Any], *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            result = _invoke(function, *args, **kwargs)
        except CliError as exc:
            exc.data = {
                "steps": steps,
                "failedStep": name,
                "result": exc.data,
            }
            raise
        steps.append({"step": name, "result": result})
        return result

    def preflight() -> dict[str, Any]:
        result = deploy.preflight()
        if allow_env_override and _only_dual_key_conflict(result):
            return {
                **result,
                "ok": True,
                "errors": [],
                "allowedConflicts": [LANGFUSE_DUAL_KEY_CONFLICT],
                "envOverrideAllowed": True,
            }
        return _ensure_success(result, "preflight")

    run("preflight", preflight)
    run("ensure_deployment", deploy.ensure_deployment)
    run("up", deploy.up)
    credentials = run("credentials", deploy.credentials)
    run(
        "enable",
        opencode.configure,
        credentials,
        force=force,
        allow_env_override=allow_env_override,
    )
    run("doctor", _doctor, deploy, opencode)
    return {"steps": steps}


def _normalize_since(raw: str | None, default_minutes: int = 15) -> str:
    if raw is None:
        value = datetime.now(timezone.utc) - timedelta(minutes=default_minutes)
    else:
        try:
            value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise CliError(2, "--since must be an ISO-8601 timestamp") from exc
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _validate_id(value: str | None, flag: str) -> str | None:
    if value is None:
        return None
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value):
        raise CliError(2, f"{flag} must be a plain id (letters, digits, '-', '_', '.')")
    return value


def _validate_nonce(nonce: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", nonce):
        raise CliError(2, "--nonce must contain only letters, digits, '-' or '_'")
    return nonce


def _run_opencode_prompt(prompt: str) -> dict[str, Any]:
    completed = subprocess.run(
        ["opencode", "run", prompt],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    result: dict[str, Any] = {
        "ok": completed.returncode == 0,
        "returncode": completed.returncode,
    }
    if completed.stderr:
        result["stderr"] = completed.stderr[-4000:]
    if completed.returncode:
        result["error"] = "opencode run failed"
    return result


def _open_ui(url: str) -> bool:
    return webbrowser.open(url)


def _poll_observation_proof(
    deploy: Any,
    nonce: str,
    since: str,
    prompt_result: dict[str, Any],
) -> dict[str, Any]:
    deadline = time.monotonic() + VERIFY_TIMEOUT_SECONDS
    attempts = 0
    proof: Any = {}
    while True:
        proof = deploy.verify_observations(nonce, since)
        attempts += 1
        if isinstance(proof, dict) and proof.get("ok") is True:
            return proof
        if time.monotonic() >= deadline:
            break
        time.sleep(min(VERIFY_INTERVAL_SECONDS, max(0, deadline - time.monotonic())))
        if time.monotonic() >= deadline:
            break
    raise CliError(
        EXIT_RUNTIME,
        "timed out waiting for the Langfuse nonce trace after 30 seconds",
        {
            "nonce": nonce,
            "since": since,
            "prompt": prompt_result,
            "attempts": attempts,
            "lastProof": proof,
        },
    )


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _duration_ms(start: Any, end: Any) -> int | None:
    start_time = _parse_time(start)
    end_time = _parse_time(end)
    if start_time is None or end_time is None:
        return None
    return max(0, int((end_time - start_time).total_seconds() * 1000))


def _root_duration_ms(root: Any) -> int | None:
    if not isinstance(root, dict):
        return None
    return _duration_ms(root.get("startTime"), root.get("endTime"))


def _scoped_duration_ms(root: Any, rows: list[dict]) -> tuple[int | None, str]:
    starts = [
        parsed
        for parsed in (
            _parse_time(row.get("startTime")) for row in rows if isinstance(row, dict)
        )
        if parsed is not None
    ]
    ends = [
        parsed
        for parsed in (_parse_time(row.get("endTime")) for row in rows if isinstance(row, dict))
        if parsed is not None
    ]
    if starts and ends:
        return max(0, int((max(ends) - min(starts)).total_seconds() * 1000)), "scoped-rows"
    return _root_duration_ms(root), "root-fallback"


def _non_root_rows(root: Any, rows: Any) -> list[dict]:
    if not isinstance(rows, list):
        return []
    root_id = root.get("id") if isinstance(root, dict) else None
    return [
        row
        for row in rows
        if row is not root
        and not (root_id is not None and isinstance(row, dict) and row.get("id") == root_id)
    ]


def _episodes_found(deploy: Any, root: Any, rows: Any, skill: str) -> int:
    segment = getattr(deploy, "_segment_episodes", None)
    if callable(segment):
        episodes = segment(root, rows)
        if isinstance(episodes, list):
            return sum(
                1
                for episode in episodes
                if isinstance(episode, dict) and episode.get("skill") == skill
            )
    spans = getattr(deploy, "_episode_spans", None)
    if callable(spans):
        found = spans(root, rows)
        if isinstance(found, list):
            return sum(
                1
                for span in found
                if isinstance(span, (list, tuple)) and span and span[0] == skill
            )
    raise CliError(
        EXIT_UNCONFIGURED, "deploy module does not expose episode segmentation"
    )


def _diff_result(
    deploy: Any,
    diff_module: Any,
    trace_ids: list[str],
    skill: str | None,
) -> dict[str, Any]:
    if diff_module is None:
        raise CliError(3, "missing diff module; reinstall or repair kem-observe")
    fetched: list[tuple[str, Any, Any]] = []
    for trace_id in trace_ids:
        root, rows = deploy.fetch_trace_rows(trace_id)
        fetched.append((trace_id, root, rows))
    durations: list[int | None] = []
    duration_bases: list[str] = []
    step_rows: list[list[dict]] = []
    span_basis = (
        "inferred anchor span (anchor to next anchor or turn end); "
        "includes trailing same-turn work after the skill step"
        if skill is not None
        else "whole trace"
    )
    if skill is None:
        counts: list[int | None] = [None, None]
        for _trace_id, root, rows in fetched:
            durations.append(_root_duration_ms(root))
            duration_bases.append("root")
            step_rows.append(_non_root_rows(root, rows))
    else:
        counts = [_episodes_found(deploy, root, rows, skill) for _tid, root, rows in fetched]
        failure: Exception | None = None
        for _trace_id, root, rows in fetched:
            try:
                scoped = deploy.scoped_rows(root, rows, skill)
            except CliError:
                raise
            except Exception as exc:
                failure = exc
                break
            scoped_rows = list(scoped)
            step_rows.append(scoped_rows)
            duration, basis = _scoped_duration_ms(root, scoped_rows)
            durations.append(duration)
            duration_bases.append(basis)
        if failure is not None:
            while len(durations) < len(fetched):
                durations.append(None)
                duration_bases.append("unavailable")
            raise CliError(
                EXIT_RUNTIME,
                str(failure) or type(failure).__name__,
                {
                    "ok": False,
                    "traces": [
                        {
                            "traceId": trace_id,
                            "durationMs": durations[index],
                            "durationBasis": duration_bases[index],
                        }
                        for index, trace_id in enumerate(trace_ids)
                    ],
                    "scope": {
                        "skill": skill,
                        "episodesFoundPerTrace": counts,
                        "firstEpisodeOnly": skill is not None,
                        "spanBasis": span_basis,
                    },
                    "alignment": None,
                },
            )
    raw_alignment = diff_module.align_steps(step_rows[0], step_rows[1])
    if isinstance(raw_alignment, dict):
        alignment: dict[str, Any] = dict(raw_alignment)
        if (
            durations[0] is not None
            and durations[1] is not None
            and isinstance(alignment.get("deltas"), dict)
        ):
            alignment["deltas"] = {
                **alignment["deltas"],
                "duration": {
                    "a": durations[0],
                    "b": durations[1],
                    "delta": durations[1] - durations[0],
                },
            }
    else:
        alignment = {"result": raw_alignment}
    return {
        "ok": True,
        "traces": [
            {
                "traceId": trace_id,
                "durationMs": durations[index],
                "durationBasis": duration_bases[index],
            }
            for index, trace_id in enumerate(trace_ids)
        ],
        "scope": {
            "skill": skill,
            "episodesFoundPerTrace": counts,
            "firstEpisodeOnly": skill is not None,
            "spanBasis": span_basis,
        },
        "alignment": alignment,
    }


def _evaluate_result(
    deploy: Any,
    evaluate_module: Any,
    skill: str,
    trace_id: str,
    observation_id: str | None,
    force: bool,
) -> dict[str, Any]:
    if evaluate_module is None:
        raise CliError(3, "missing evaluate module; reinstall or repair kem-observe")
    try:
        registry = evaluate_module.load_registry()
        result = evaluate_module.run_check(skill, registry)
    except CliError:
        raise
    except Exception as exc:
        exit_code = getattr(exc, "exit_code", EXIT_UNCONFIGURED)
        if (
            not isinstance(exit_code, int)
            or isinstance(exit_code, bool)
            or exit_code not in (1, 2, 3)
        ):
            exit_code = EXIT_UNCONFIGURED
        raise CliError(exit_code, str(exc) or type(exc).__name__) from exc
    if not isinstance(result, dict):
        raise CliError(EXIT_RUNTIME, "evaluate check returned an invalid result")
    score_name = result.get("scoreName")
    if not score_name and isinstance(registry, dict):
        entry = registry.get(skill)
        if isinstance(entry, dict):
            score_name = entry.get("scoreName")
    if not isinstance(score_name, str) or not score_name:
        score_name = "verification"
    score_name = _validate_id(score_name, "--name") or "verification"
    recorded = _invoke(
        deploy.record_score,
        trace_id,
        score_name,
        result.get("value"),
        result.get("comment") or "",
        skill,
        observation_id,
        allow_duplicate=force,
    )
    check = {
        key: result[key]
        for key in ("value", "comment", "detail", "command", "cwd", "timeoutSeconds")
        if key in result
    }
    check["scoreName"] = score_name
    return {**recorded, "check": check}


def _span_artifact_entries(span: dict[str, Any]) -> list[dict[str, Any]]:
    raw = span.get("artifacts")
    if not isinstance(raw, list):
        return []
    entries: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        raw_path = item.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            continue
        entries.append(
            {
                "role": item.get("role") or "artifact",
                "path": raw_path,
                "sha256": item.get("sha256"),
                "bytes": item.get("bytes"),
                "exists": os.path.lexists(Path(raw_path)),
            }
        )
    return entries


def _annotate_span_with_mcp(span: dict[str, Any], mcp_tags: Any) -> dict[str, Any]:
    if mcp_tags is None:
        return span
    tag = mcp_tags.classify_span(span)
    if tag is None:
        return span
    annotated = dict(span)
    annotated["mcp"] = tag
    return annotated


def _dispatch(
    args: argparse.Namespace,
    deploy: Any,
    opencode: Any,
    run_prompt: Callable[[str], dict[str, Any]],
    open_url: Callable[[str], bool],
    *,
    evaluate_module: Any = None,
    diff_module: Any = None,
    context_module: Any = None,
    trace_store_module: Any = None,
    mcp_tags_module: Any = None,
) -> dict[str, Any]:
    command = args.command
    if command == "setup":
        return _setup(deploy, opencode, args.force, args.allow_env_override)
    if command == "up":
        return _invoke(deploy.up)
    if command == "down":
        return _invoke(deploy.down)
    if command == "status":
        return _summary(deploy, opencode)
    if command == "doctor":
        return _doctor(deploy, opencode)
    if command == "last":
        since = _normalize_since(args.since, default_minutes=LATEST_LOOKBACK_MINUTES)
        session = _validate_id(getattr(args, "session", None), "--session")
        harness = getattr(args, "harness", "opencode")
        if harness != "opencode":
            return _invoke(deploy.latest_trace, since, session, harness=harness)
        return _invoke(deploy.latest_trace, since, session)
    if command == "open":
        if args.last and getattr(args, "trace", None):
            raise CliError(2, "--last and --trace are mutually exclusive")
        session = _validate_id(getattr(args, "session", None), "--session")
        if session and getattr(args, "trace", None):
            raise CliError(2, "--session and --trace are mutually exclusive")
        status = _invoke(deploy.status)
        if (
            status.get("healthy") is False
            or status.get("ready") is False
            or str(status.get("status", "")).lower() in {"unhealthy", "down", "stopped"}
        ):
            raise CliError(EXIT_RUNTIME, "Langfuse is not healthy; run kem-observe doctor", status)
        url = UI_URL
        trace = None
        if args.last or session:
            since = _normalize_since(None, default_minutes=LATEST_LOOKBACK_MINUTES)
            harness = getattr(args, "harness", "opencode")
            if harness != "opencode":
                found = _invoke(deploy.latest_trace, since, session, harness=harness)
            else:
                found = _invoke(deploy.latest_trace, since, session)
            if not found.get("ok"):
                raise CliError(EXIT_RUNTIME, "no trace found for that session in the lookback window", found)
            trace = found["trace"]
            url = trace["uiUrl"]
        elif getattr(args, "trace", None):
            trace_id = _validate_id(args.trace, "--trace")
            url = f"{UI_URL}/project/local/traces/{trace_id}?view=timeline"
            trace = {"traceId": trace_id, "uiUrl": url}
        opened = open_url(url)
        if opened is False:
            raise CliError(EXIT_RUNTIME, "could not open the Langfuse UI", {"url": url})
        return {"url": url, "opened": bool(opened), "trace": trace}
    if command == "episodes":
        since = _normalize_since(args.since, default_minutes=LATEST_LOOKBACK_MINUTES)
        skill = _validate_id(args.skill, "--skill")
        trace_id = _validate_id(args.trace, "--trace")
        harness = getattr(args, "harness", "opencode")
        if harness != "opencode":
            return _invoke(deploy.episodes, since, skill, trace_id, harness=harness)
        return _invoke(deploy.episodes, since, skill, trace_id)
    if command == "score":
        if not math.isfinite(args.value):
            raise CliError(2, "--value must be a finite number")
        trace_id = _validate_id(args.trace, "--trace")
        name = _validate_id(args.name, "--name")
        if not (args.comment or "").strip():
            raise CliError(2, "--comment is required (name the check that produced the value)")
        skill = _validate_id(args.skill, "--skill")
        observation_id = _validate_id(args.observation, "--observation")
        return _invoke(
            deploy.record_score,
            trace_id,
            name,
            args.value,
            args.comment or "",
            skill,
            observation_id,
        )
    if command == "diff":
        traces = getattr(args, "traces", None) or []
        if len(traces) != 2:
            raise CliError(EXIT_USAGE, "--trace must be given exactly twice")
        trace_ids = [_validate_id(trace, "--trace") for trace in traces]
        skill = _validate_id(args.skill, "--skill")
        return _diff_result(deploy, diff_module, trace_ids, skill)
    if command == "evaluate":
        skill = _validate_id(args.skill, "--skill")
        trace_id = _validate_id(args.trace, "--trace")
        observation_id = _validate_id(args.observation, "--observation")
        return _evaluate_result(
            deploy,
            evaluate_module,
            skill or "",
            trace_id or "",
            observation_id,
            bool(args.force),
        )
    if command == "context":
        if context_module is None:
            raise CliError(3, "missing context module; reinstall or repair kem-observe")
        action = getattr(args, "action", None) or "last"
        if action not in ("last", "history", "diff", "details"):
            raise CliError(2, "context action must be one of: last, history, diff, details")
        session = getattr(args, "session", None)
        if session is not None and (
            not isinstance(session, str) or not session or any(ch.isspace() for ch in session)
        ):
            raise CliError(2, "--session must be a non-empty id")
        raw_limit = getattr(args, "limit", None)
        if raw_limit is None:
            limit = 10
        else:
            text = str(raw_limit)
            if not re.fullmatch(r"[0-9]+", text) or int(text) <= 0:
                raise CliError(2, "--limit must be a positive integer")
            limit = int(text)
        return _invoke(context_module.run, action, session, limit)
    if command == "verify":
        nonce = _validate_nonce(args.nonce if args.nonce is not None else secrets.token_urlsafe(12))
        since = _normalize_since(args.since)
        prompt = f"Reply with exactly: kem-lf-verify-{nonce}"
        prompt_result = _invoke(run_prompt, prompt)
        proof = _poll_observation_proof(deploy, nonce, since, prompt_result)
        return {
            "nonce": nonce,
            "since": since,
            "prompt": prompt_result,
            "proof": proof,
        }
    if command == "disable":
        return _invoke(opencode.disable)
    if command == "enable":
        credentials = _invoke(deploy.credentials)
        return _invoke(opencode.configure, credentials, force=args.force)
    if command in ("sessions", "session", "show", "artifact", "mcp", "capture", "prune"):
        if trace_store_module is None:
            raise CliError(3, "missing local_traces module; reinstall or repair kem-observe")
        if command == "sessions":
            traces = trace_store_module.load_traces(since=args.since, harness=args.harness)
            sessions = trace_store_module.list_sessions(traces)
            return {"since": args.since, "harness": args.harness, "count": len(sessions), "sessions": sessions}
        if command == "session":
            traces = trace_store_module.load_traces(harness=args.harness, session=args.id)
            if not traces:
                raise trace_store_module.ObserveMissingError(f"session not found: {args.id}")
            compact = [{k: v for k, v in t.items() if k != "spans"} for t in traces]
            return {"sessionId": args.id, "harness": args.harness, "count": len(compact), "traces": compact}
        if command == "show":
            traces = trace_store_module.load_traces(harness=args.harness)
            trace = trace_store_module.resolve_trace(traces, args.trace)
            if args.span is not None:
                idx, span = trace_store_module.resolve_span(trace["spans"], args.span)
                return {
                    "traceId": trace["traceId"],
                    "spanIndex": idx,
                    "span": _annotate_span_with_mcp(span, mcp_tags_module),
                }
            annotated = dict(trace)
            annotated["spans"] = [_annotate_span_with_mcp(span, mcp_tags_module) for span in trace.get("spans") or []]
            if not args.all and len(annotated["spans"]) > 37:
                annotated["truncated"] = len(annotated["spans"]) - 37
                annotated["spans"] = annotated["spans"][:37]
            return {"trace": annotated}
        if command == "artifact":
            traces = trace_store_module.load_traces(harness=args.harness)
            trace = trace_store_module.resolve_trace(traces, args.trace)
            idx, span = trace_store_module.resolve_span(trace["spans"], args.span)
            entries = _span_artifact_entries(span)
            if not entries:
                raise trace_store_module.ObserveMissingError(
                    f"no artifacts recorded for trace {trace['traceId']} span #{idx} ({span.get('spanId')})"
                )
            return {
                "traceId": trace["traceId"],
                "spanIndex": idx,
                "spanId": span.get("spanId"),
                "artifacts": entries,
            }
        if command == "mcp":
            if mcp_tags_module is None:
                raise CliError(3, "missing mcp_tags module; reinstall or repair kem-observe")
            home = trace_store_module.observe_home()
            if not os.path.lexists(home):
                raise trace_store_module.ObserveMissingError(f"observe home not found: {home}")
            if home.is_symlink():
                raise trace_store_module.ObserveError(f"refusing symlink observe home: {home}")
            traces = trace_store_module.load_traces(
                home=home,
                since=args.since,
                harness=args.harness,
                session=args.session,
            )
            return mcp_tags_module.aggregate_traces(
                traces,
                group=args.group,
                since=args.since,
                harness=args.harness,
            )
        if command == "capture":
            if args.action == "status":
                flag = trace_store_module.capture_flag_path()
                env_disabled = os.environ.get("KEM_OBSERVE_CAPTURE") == "0"
                flag_exists = os.path.lexists(flag)
                return {
                    "home": str(trace_store_module.observe_home()),
                    "enabled": (not env_disabled) and (not flag_exists),
                    "flagPath": str(flag),
                    "flagExists": flag_exists,
                    "envDisabled": env_disabled,
                }
            return trace_store_module.set_capture(args.action == "on")
        if command == "prune":
            return trace_store_module.prune(
                max_days=args.max_days,
                max_mb=args.max_mb,
                dry_run=bool(args.dry_run),
            )
    raise CliError(EXIT_USAGE, f"unknown command: {command}")


def _sensitive_key(key: str) -> bool:
    compact = re.sub(r"[^a-z0-9]", "", key.lower())
    return (
        "secret" in compact
        or "password" in compact
        or "token" in compact
        or "publickey" in compact
        or "privatekey" in compact
        or "apikey" in compact
        or compact == "authorization"
    )


def _environment_secrets() -> set[str]:
    values: set[str] = set()
    for name, value in os.environ.items():
        upper = name.upper()
        if "LANGFUSE" in upper and any(word in upper for word in ("KEY", "SECRET", "TOKEN", "PASSWORD")):
            if value:
                values.add(value)
    return values


def _collect_secret_values(value: Any, output: set[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if _sensitive_key(str(key)) and isinstance(item, str) and item:
                output.add(item)
            _collect_secret_values(item, output)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _collect_secret_values(item, output)


def _redact(value: Any, secret_values: Iterable[str]) -> Any:
    replacements = sorted((item for item in secret_values if item), key=len, reverse=True)

    def clean(item: Any) -> Any:
        if isinstance(item, dict):
            return {
                str(key): "[REDACTED]" if _sensitive_key(str(key)) and isinstance(val, str) else clean(val)
                for key, val in item.items()
            }
        if isinstance(item, (list, tuple, set)):
            return [clean(part) for part in item]
        if isinstance(item, str):
            for secret in replacements:
                item = item.replace(secret, "[REDACTED]")
            item = re.sub(r"\b(?:pk|sk)-lf-[A-Za-z0-9_-]+\b", "[REDACTED]", item)
        return item

    return clean(value)


def _emit_context_record(record: dict[str, Any], stdout: Any, *, details: bool) -> None:
    print(
        f"{record.get('ts')} · session {record.get('sessionId')} · "
        f"{record.get('provider')}/{record.get('model')} · "
        f"{record.get('usedTokens')}/{record.get('contextWindow')} "
        f"({record.get('percent')}%) · free {record.get('freeTokens')}",
        file=stdout,
    )
    categories = record.get("categories")
    if isinstance(categories, dict):
        for key, value in categories.items():
            if value:
                print(f"  {key}: {value}", file=stdout)
    if not details:
        return
    detail_block = record.get("details")
    if not isinstance(detail_block, dict):
        return
    sections = detail_block.get("sections")
    if isinstance(sections, dict):
        for name, section in sections.items():
            if isinstance(section, dict):
                print(
                    f"  section {name} [{section.get('category')}]: {section.get('tokens')}",
                    file=stdout,
                )
    for kind, field in (
        ("skills", "name"),
        ("contextFiles", "path"),
        ("tools", "name"),
    ):
        items = detail_block.get(kind)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    print(
                        f"  {kind} {item.get(field)}: {item.get('tokens')}",
                        file=stdout,
                    )


def _emit_context_text(data: dict[str, Any], stdout: Any) -> None:
    action = data.get("action")
    print(f"context {action} · {data.get('ledger')} · session {data.get('session')}", file=stdout)
    if action == "last":
        record = data.get("record")
        if isinstance(record, dict):
            _emit_context_record(record, stdout, details=False)
        return
    if action == "details":
        record = data.get("record")
        if isinstance(record, dict):
            _emit_context_record(record, stdout, details=True)
        return
    if action == "history":
        print(f"rows {data.get('count')} (limit {data.get('limit')})", file=stdout)
        for row in data.get("rows") or []:
            if isinstance(row, dict):
                print(
                    f"  {row.get('ts')} · {row.get('sessionId')} · "
                    f"{row.get('usedTokens')}/{row.get('contextWindow')} "
                    f"({row.get('percent')}%) · free {row.get('freeTokens')}",
                    file=stdout,
                )
        return
    if action == "diff":
        from_row = data.get("from") or {}
        to_row = data.get("to") or {}
        print(
            f"from {from_row.get('ts')} {from_row.get('usedTokens')} tokens -> "
            f"to {to_row.get('ts')} {to_row.get('usedTokens')} tokens",
            file=stdout,
        )
        deltas = data.get("deltas") or {}
        changed_deltas = {key: value for key, value in deltas.items() if value}
        if changed_deltas:
            print(
                "deltas: " + ", ".join(f"{key} {value:+d}" for key, value in changed_deltas.items()),
                file=stdout,
            )
        changed = data.get("changed") or {}
        for kind, field in (
            ("skills", "name"),
            ("contextFiles", "path"),
            ("tools", "name"),
        ):
            for item in changed.get(kind) or []:
                if isinstance(item, dict):
                    print(
                        f"  {kind} {item.get(field)}: {item.get('status')} ({item.get('delta'):+d})",
                        file=stdout,
                    )


def _emit(
    envelope: dict[str, Any],
    json_mode: bool,
    stdout: Any,
) -> None:
    if json_mode:
        print(json.dumps(envelope, indent=2, sort_keys=True, default=str), file=stdout)
        return
    state = "ok" if envelope["ok"] else "failed"
    print(f"{envelope['command']}: {state} (exit {envelope['exit']})", file=stdout)
    if envelope["command"] == "context" and envelope["ok"]:
        _emit_context_text(envelope.get("data") or {}, stdout)
        return
    if envelope["command"] == "last" and envelope["ok"]:
        trace = (envelope.get("data") or {}).get("trace") or {}
        duration = trace.get("durationMs")
        tokens = trace.get("tokens")
        facts = [
            str(trace.get("startTime") or "unknown time"),
            f"{duration / 1000:.2f}s" if isinstance(duration, int) else "unknown duration",
            f"{tokens:,} tokens" if isinstance(tokens, int) else "unknown tokens",
        ]
        if isinstance(trace.get("toolCount"), int):
            facts.append(f"{trace['toolCount']} tools")
        if trace.get("errors"):
            facts.append(f"{trace['errors']} errors")
        if isinstance(trace.get("cost"), (int, float)) and trace["cost"]:
            facts.append(f"${trace['cost']:.4f}")
        if trace.get("sessionId"):
            facts.append(str(trace["sessionId"]))
        print(" · ".join(facts), file=stdout)
        if trace.get("label"):
            print(trace["label"], file=stdout)
        print(trace.get("uiUrl", ""), file=stdout)
        return
    if envelope.get("error"):
        print(f"error: {envelope['error']}", file=stdout)
    if envelope.get("data"):
        print(json.dumps(envelope["data"], indent=2, sort_keys=True, default=str), file=stdout)


def main(
    argv: list[str] | None = None,
    *,
    deploy: Any = None,
    opencode: Any = None,
    evaluate: Any = None,
    diff: Any = None,
    context: Any = None,
    trace_store: Any = None,
    mcp_tags: Any = None,
    run_prompt: Callable[[str], dict[str, Any]] | None = None,
    open_url: Callable[[str], bool] | None = None,
    stdout: Any = None,
    stderr: Any = None,
) -> int:
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    args = build_parser().parse_args(argv)
    json_mode = bool(getattr(args, "json", False))
    secret_values = _environment_secrets()
    data: Any = {}
    error: str | None = None
    code = EXIT_PASS
    try:
        needed = {
            "setup": ("deploy", "opencode"),
            "up": ("deploy",),
            "down": ("deploy",),
            "status": ("deploy", "opencode"),
            "doctor": ("deploy", "opencode"),
            "open": ("deploy",),
            "last": ("deploy",),
            "episodes": ("deploy",),
            "score": ("deploy",),
            "diff": ("deploy", "diff"),
            "evaluate": ("deploy", "evaluate"),
            "context": ("context",),
            "verify": ("deploy",),
            "disable": ("opencode",),
            "enable": ("deploy", "opencode"),
            "sessions": ("local_traces",),
            "session": ("local_traces",),
            "show": ("local_traces", "mcp_tags"),
            "artifact": ("local_traces",),
            "mcp": ("local_traces", "mcp_tags"),
            "capture": ("local_traces",),
            "prune": ("local_traces",),
        }[args.command]
        deploy_module = deploy if deploy is not None else (_load_module("deploy") if "deploy" in needed else None)
        opencode_module = (
            opencode if opencode is not None else (_load_module("opencode") if "opencode" in needed else None)
        )
        evaluate_module = (
            evaluate if evaluate is not None else (_load_module("evaluate") if "evaluate" in needed else None)
        )
        diff_module = (
            diff if diff is not None else (_load_module("diff") if "diff" in needed else None)
        )
        context_module = (
            context
            if context is not None
            else (_load_module("context") if "context" in needed else None)
        )
        trace_store_module = (
            trace_store
            if trace_store is not None
            else (_load_module("local_traces") if "local_traces" in needed else None)
        )
        mcp_tags_module = (
            mcp_tags
            if mcp_tags is not None
            else (_load_module("mcp_tags") if "mcp_tags" in needed else None)
        )
        data = _dispatch(
            args,
            deploy_module,
            opencode_module,
            run_prompt or _run_opencode_prompt,
            open_url or _open_ui,
            evaluate_module=evaluate_module,
            diff_module=diff_module,
            context_module=context_module,
            trace_store_module=trace_store_module,
            mcp_tags_module=mcp_tags_module,
        )
    except CliError as exc:
        code = exc.code
        error = str(exc)
        data = exc.data if exc.data is not None else data
    except FileNotFoundError as exc:
        code = EXIT_UNCONFIGURED
        error = str(exc)
    except ModuleNotFoundError as exc:
        code = EXIT_UNCONFIGURED
        error = f"missing dependency: {exc.name}"
    except Exception as exc:  # CLI boundary: stable envelope, never a traceback.
        exit_code = getattr(exc, "exit_code", None)
        if isinstance(exit_code, int) and not isinstance(exit_code, bool) and exit_code in (1, 2, 3):
            code = exit_code
        else:
            kind = type(exc).__name__.lower()
            code = EXIT_UNCONFIGURED if "depend" in kind or "unconfig" in kind else EXIT_RUNTIME
        error = str(exc) or type(exc).__name__

    _collect_secret_values(data, secret_values)
    envelope = {
        "ok": code == EXIT_PASS,
        "command": args.command,
        "exit": code,
        "data": data,
        "error": error,
    }
    _emit(_redact(envelope, secret_values), json_mode, stdout)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
