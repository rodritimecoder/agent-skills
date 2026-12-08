#!/usr/bin/env python3
"""agy_kem_mode_hook.py — Antigravity lifecycle hooks for [kem mode].

Integrates with ~/.gemini/config/hooks.json under "kem-mode":
  - PreInvocation / SessionStart:
      * Injects the 4-line [kem mode] preamble once per session (re-injecting
        on compaction, every 25 invocations, or on session restart).
      * Detects explicit /kem-mode invocations in lastUserInput and injects the
        omnicli-routed six-moves contract once per command turn.
      * Performs JIT name-to-context injection (up to 3 items per turn) when the
        user prompt explicitly names a principle slug or active Kem skill.
  - PreToolUse:
      * Intercepts shell tools and enforces `guard-hooks check -- <command>`,
        failing closed if the guard binary is unavailable.
  - Logs receipts with harness="antigravity" to
    ~/.local/share/kem-mode/injections.jsonl (or $KEM_MODE_LOG).
  - KEM_MODE_OFF=1 disables both hooks and logging; KEM_MODE_GUARD_OFF=1
    bypasses only the PreToolUse guard.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ID = "agy-kem-mode"
HARNESS = "antigravity"
MARKER = "[kem mode]"
REINJECT_EVERY = 25

MAX_JIT_ITEMS = 3
# Budget, not a slice: matches opencode-plugin/kem-mode.js (test_loader_budget.py
# enforces the corpus fits without silent truncation).
MAX_PRINCIPLE_CHARS = 4000
MAX_SKILL_CHARS = 10000

DEFAULT_EXCLUDED_SKILLS = frozenset(
    {"kem-mode", "design-tokens", "output-meter", "semantic-cache"}
)

SHELL_TOOLS = frozenset(
    {"run_command", "bash", "shell", "execute_command", "run_terminal_command"}
)

PREAMBLE = "\n".join(
    [
        f"{MARKER} This session runs in kem mode: state decisions as principles, not vibes.",
        "- Cite what you change: `principle: <slug> — changed: <decision>` in the plan or the report; in code, the commit message carries it — `mode_cite.py` gates artifacts, not source files.",
        '- Load a principle before leaning on it: `omnicli exec -c \'text(await readResource("kem-mode", "principles/<slug>.md"))\'`.',
        "- Never claim done without a control run: run the check that can fail, against the change.",
    ]
)

COMMAND_CONTRACT = "\n".join(
    [
        f"{MARKER} Explicit /kem-mode invocation: load and apply Kem's operating contract on the user's task.",
        '1. Load the contract in ONE Code Mode plan (never read/cat/grep ~/src/my-agent-skills directly): `omnicli exec -c \'text(await readSkill("kem-mode"))\'`.',
        "2. Run the six moves in order: name the job and actor (you/agent/code); tag steps (deterministic/probabilistic/human-in-the-loop); decide what good looks like first; fix the harness first; state the done-check and control; cite every principle leaned on.",
        '3. Load individual principles on demand by slug: `omnicli exec -c \'text(await readResource("kem-mode", "principles/<slug>.md"))\'`.',
        "4. Cite every decision that leaned on a principle in exact form — `principle: <slug> — changed: <decision>` — in the plan or the report, never as a code comment; code carries it in the commit message.",
    ]
)

_KEM_CMD_RE = re.compile(r"^/kem-mode(?:\s|$)", re.IGNORECASE)
_OUTER_USER_REQ_RE = re.compile(
    r"^\s*<user_request>(.*)</user_request>\s*$", re.DOTALL | re.IGNORECASE
)
_INNER_USER_REQ_RE = re.compile(
    r"<user_request>(.*?)</user_request>", re.DOTALL | re.IGNORECASE
)
_USER_MSG_TAIL_RE = re.compile(r"^(?:.*\n)?User message:\s*\n(.*)$", re.DOTALL)


def kem_mode_root() -> Path:
    return Path(__file__).resolve().parent.parent


def skills_root() -> Path:
    override = os.environ.get("KEM_MODE_SKILLS_ROOT")
    if override:
        return Path(override).expanduser()
    return kem_mode_root().parent


def guard_bin() -> Path:
    override = os.environ.get("GUARD_BIN")
    if override:
        return Path(override).expanduser()
    repo_bin = skills_root() / "guard-hooks" / "bin" / "guard-hooks"
    if repo_bin.exists():
        return repo_bin
    return Path("~/.local/bin/guard-hooks").expanduser()


def log_path() -> Path:
    raw = os.environ.get("KEM_MODE_LOG") or "~/.local/share/kem-mode/injections.jsonl"
    return Path(raw).expanduser()


def state_dir() -> Path:
    raw = os.environ.get("KEM_MODE_STATE_DIR") or "~/.local/share/kem-mode/agy_sessions"
    return Path(raw).expanduser()


def _coerce_int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return int(value)  # type: ignore[arg-type]
    except Exception:
        return 0


def _get_session_id(payload: dict) -> str:
    val = (
        payload.get("conversationId")
        or payload.get("conversation_id")
        or (
            payload.get("common", {}).get("conversationId")
            if isinstance(payload.get("common"), dict)
            else ""
        )
        or ""
    )
    return str(val).strip()


def _state_file(session_id: str) -> Path | None:
    if not session_id:
        return None
    safe_id = re.sub(r"[^A-Za-z0-9._-]", "_", session_id)
    if safe_id in ("", ".", ".."):
        safe_id = "session"
    return state_dir() / f"{safe_id}.json"


def _read_state(session_id: str) -> dict | None:
    path = _state_file(session_id)
    if path is None:
        return None
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except Exception:
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _write_state(session_id: str, state: dict) -> None:
    path = _state_file(session_id)
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
    except Exception:
        pass


def _transcript_size(payload: dict) -> int:
    transcript_path = payload.get("transcriptPath")
    if isinstance(transcript_path, str) and transcript_path:
        try:
            if os.path.exists(transcript_path):
                return os.path.getsize(transcript_path)
        except Exception:
            return 0
    return 0


def _extract_user_message(text: object) -> str:
    """Return only the current user prompt text, stripping wrappers and handoff logs."""
    if not isinstance(text, str):
        return ""
    candidate = text.strip()
    if not candidate:
        return ""

    outer_match = _OUTER_USER_REQ_RE.match(candidate)
    if outer_match:
        candidate = outer_match.group(1).strip()
        inner_matches = _INNER_USER_REQ_RE.findall(candidate)
        if inner_matches:
            candidate = inner_matches[-1].strip()

    tail_match = _USER_MSG_TAIL_RE.match(candidate)
    if tail_match:
        candidate = tail_match.group(1).strip()

    return candidate


def _is_kem_mode_command(text: object) -> bool:
    user_msg = _extract_user_message(text)
    return bool(user_msg and _KEM_CMD_RE.match(user_msg))


def _first_principle_match(user_text: str, slug: str) -> int | None:
    joined = r"[-\s]+".join(re.escape(part) for part in slug.split("-"))
    pattern = re.compile(
        rf"(?<![A-Za-z0-9_-]){joined}(?![A-Za-z0-9_-])", re.IGNORECASE
    )
    match = pattern.search(user_text)
    return match.start() if match else None


def _first_skill_match(user_text: str, name: str) -> int | None:
    escaped = re.escape(name)
    if "-" in name:
        joined = r"[-\s]+".join(re.escape(part) for part in name.split("-"))
        pattern = re.compile(
            rf"(?<![A-Za-z0-9_-]){joined}(?![A-Za-z0-9_-])", re.IGNORECASE
        )
        match = pattern.search(user_text)
        return match.start() if match else None

    # Single-word skills (e.g. "verification", "memory") need an explicit cue
    # so everyday prose ("memory leak", "email verification") does not inject.
    cue_pattern = re.compile(
        rf"(?<![A-Za-z0-9_/-])/{escaped}(?![A-Za-z0-9_-])"
        rf"|`{escaped}`"
        rf"|\b(?:use|run|load|apply|with|invoke)\s+(?:the\s+)?{escaped}\b"
        rf"|\b{escaped}\s+skill\b",
        re.IGNORECASE,
    )
    match = cue_pattern.search(user_text)
    return match.start() if match else None


def resolve_jit_targets(user_text: str) -> list[tuple[str, str, str]]:
    """Find up to MAX_JIT_ITEMS explicitly named principles or active Kem skills."""
    if not isinstance(user_text, str) or not user_text.strip():
        return []

    hits: list[tuple[int, str, str, str]] = []

    principles_dir = kem_mode_root() / "principles"
    if principles_dir.is_dir():
        for path in sorted(principles_dir.glob("*.md")):
            if path.name == "INDEX.md":
                continue
            slug = path.stem
            pos = _first_principle_match(user_text, slug)
            if pos is None:
                continue
            try:
                raw = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            body = raw
            formatted = f"{MARKER[:-1]}:principle:{slug}]\n{body}"
            hits.append((pos, f"principle:{slug}", slug, formatted))

    root = skills_root()
    if root.is_dir():
        custom_root = bool(os.environ.get("KEM_MODE_SKILLS_ROOT"))
        excluded = {"kem-mode"} if custom_root else DEFAULT_EXCLUDED_SKILLS
        for entry in sorted(root.iterdir()):
            if not entry.is_dir():
                continue
            name = entry.name
            if name in excluded:
                continue
            skill_md = entry / "SKILL.md"
            if not skill_md.is_file():
                continue
            pos = _first_skill_match(user_text, name)
            if pos is None:
                continue
            try:
                raw = skill_md.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            body = raw
            formatted = f"{MARKER[:-1]}:skill:{name}]\n{body}"
            hits.append((pos, f"skill:{name}", name, formatted))

    hits.sort(key=lambda item: (item[0], item[1]))
    results: list[tuple[str, str, str]] = []
    seen_kinds: set[str] = set()
    for _, kind, name, formatted in hits:
        if kind in seen_kinds:
            continue
        seen_kinds.add(kind)
        results.append((kind, name, formatted))
        if len(results) >= MAX_JIT_ITEMS:
            break
    return results


def _log_injection(session_id: str, kind: str) -> None:
    try:
        file_path = log_path()
        file_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "marker": MARKER,
            "harness": HARNESS,
            "session": session_id or "global",
            "kind": kind,
        }
        with open(file_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
    except Exception:
        # Observability must never break the hook.
        pass


def handle_pre_invocation(payload: dict) -> dict:
    if os.environ.get("KEM_MODE_OFF") == "1":
        return {"terminationBehavior": ""}

    if not isinstance(payload, dict):
        payload = {}

    session_id = _get_session_id(payload)
    invocation_num = _coerce_int(payload.get("invocationNum") or 0)
    initial_num_steps = _coerce_int(payload.get("initialNumSteps") or 0)
    transcript_size = _transcript_size(payload)
    raw_input = payload.get("lastUserInput")
    user_text = _extract_user_message(raw_input)

    state = _read_state(session_id)
    saved_inv = _coerce_int(state.get("invocation") or 0) if state else 0
    saved_size = _coerce_int(state.get("transcript_size") or 0) if state else 0
    last_cmd_key = state.get("last_cmd_key") if state else None
    last_jit_key = state.get("last_jit_key") if state else None

    inject_steps: list[dict] = []
    log_kinds: list[str] = []
    state_dirty = False

    if user_text and _KEM_CMD_RE.match(user_text):
        digest = hashlib.sha256(user_text.strip().encode("utf-8")).hexdigest()[:16]
        cmd_key = f"{initial_num_steps}:{digest}"
        if not session_id or state is None or last_cmd_key != cmd_key:
            last_cmd_key = cmd_key
            saved_inv = invocation_num
            saved_size = transcript_size
            state_dirty = True
            inject_steps.append({"systemMessage": {"systemMessage": COMMAND_CONTRACT}})
            log_kinds.append("command")
    else:
        if not session_id or state is None:
            should_inject = True
        else:
            compacted = (
                transcript_size > 0
                and saved_size > 0
                and transcript_size < saved_size
            )
            advanced = (
                invocation_num >= REINJECT_EVERY
                and (invocation_num - saved_inv) >= REINJECT_EVERY
            )
            restarted = invocation_num == 1 and saved_inv > 1
            should_inject = compacted or advanced or restarted

        if should_inject:
            saved_inv = invocation_num
            saved_size = transcript_size
            state_dirty = True
            inject_steps.append({"systemMessage": {"systemMessage": PREAMBLE}})
            log_kinds.append("preamble")

    if user_text:
        jit_digest = hashlib.sha256(user_text.strip().encode("utf-8")).hexdigest()[:16]
        jit_key = f"{initial_num_steps}:{jit_digest}"
        if not session_id or state is None or last_jit_key != jit_key:
            jit_targets = resolve_jit_targets(user_text)
            if jit_targets:
                last_jit_key = jit_key
                state_dirty = True
                for kind, _, formatted in jit_targets:
                    inject_steps.append({"systemMessage": {"systemMessage": formatted}})
                    log_kinds.append(kind)

    if state_dirty:
        _write_state(
            session_id,
            {
                "invocation": saved_inv,
                "transcript_size": saved_size,
                "last_cmd_key": last_cmd_key,
                "last_jit_key": last_jit_key,
            },
        )
        for kind in log_kinds:
            _log_injection(session_id, kind)

    if not inject_steps:
        return {"terminationBehavior": ""}

    return {
        "injectSteps": inject_steps,
        "terminationBehavior": "",
    }


def _extract_tool_info(payload: dict) -> tuple[str, dict]:
    pre_args = payload.get("preToolHookArgs")
    pre_snake = payload.get("pre_tool_hook_args")
    tool_call = (
        payload.get("toolCall")
        or (pre_args.get("toolCall") if isinstance(pre_args, dict) else None)
        or payload.get("tool_call")
        or (pre_snake.get("tool_call") if isinstance(pre_snake, dict) else None)
        or payload.get("toolRequest")
        or {}
    )
    if not isinstance(tool_call, dict):
        tool_call = {}

    name = (
        tool_call.get("name")
        or tool_call.get("toolName")
        or tool_call.get("tool_name")
        or payload.get("toolName")
        or payload.get("tool")
        or ""
    )

    args = (
        tool_call.get("args")
        or tool_call.get("arguments")
        or payload.get("args")
        or {}
    )
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            args = {"raw": args}

    return str(name), args if isinstance(args, dict) else {"raw": args}


def handle_pre_tool_use(payload: dict) -> dict:
    if (
        os.environ.get("KEM_MODE_OFF") == "1"
        or os.environ.get("KEM_MODE_GUARD_OFF") == "1"
    ):
        return {"decision": "allow"}

    if not isinstance(payload, dict):
        return {"decision": "allow"}

    tool_name, args = _extract_tool_info(payload)
    if tool_name not in SHELL_TOOLS:
        return {"decision": "allow"}

    command = args.get("CommandLine") or args.get("command") or ""
    if not isinstance(command, str) or not command.strip():
        return {"decision": "allow"}

    session_id = _get_session_id(payload)
    binary = guard_bin()

    try:
        # `--` is mandatory: without it a command starting with `-h` would be
        # parsed as a clap flag, print help, and exit 0.
        proc = subprocess.run(
            [str(binary), "check", "--", command],
            capture_output=True,
            text=True,
            timeout=4,
        )
    except Exception as exc:
        _log_injection(session_id, "guard:unavailable")
        return {
            "decision": "deny",
            "reason": (
                f"Denied by kem-mode/guard-hooks: guard-hooks unavailable ({exc}); "
                "refusing at the execution boundary"
            ),
        }

    if proc.returncode == 0:
        return {"decision": "allow"}

    if proc.returncode == 1:
        detail = (
            proc.stdout or proc.stderr or "guard-hooks refused this command"
        ).strip()[:400]
        _log_injection(session_id, "guard:deny")
        return {
            "decision": "deny",
            "reason": f"Denied by kem-mode/guard-hooks: {detail}",
        }

    detail = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:400]
    _log_injection(session_id, "guard:unavailable")
    return {
        "decision": "deny",
        "reason": (
            f"Denied by kem-mode/guard-hooks: guard-hooks unavailable ({detail}); "
            "refusing at the execution boundary"
        ),
    }


def main() -> int:
    event = (
        sys.argv[1]
        if len(sys.argv) > 1
        else os.environ.get("ORCA_ANTIGRAVITY_EVENT", "")
    )

    payload: dict = {}
    if not sys.stdin.isatty():
        try:
            raw = sys.stdin.read()
            if raw.strip():
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    payload = parsed
        except Exception:
            payload = {}

    if not event:
        event = str(payload.get("hookEventName") or "PreInvocation")

    if event in ("PreInvocation", "SessionStart"):
        result = handle_pre_invocation(payload)
    elif event == "PreToolUse":
        result = handle_pre_tool_use(payload)
    else:
        result = {"terminationBehavior": ""}

    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
