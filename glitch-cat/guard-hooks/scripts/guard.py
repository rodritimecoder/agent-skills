#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

GUARD_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = GUARD_DIR / "config.json"

RM_TRIGGER = re.compile(r"\brm\s+")
GUARD_ENV_TOKEN = re.compile(r"\$\{(\w+)\}|\$(\w+)")
ABSOLUTE_ISH_PREFIXES = ("/", "~", "$HOME", "$TMPDIR", "*")
TIER_RANK = {"allow-audit": 0, "escalate": 1, "deny": 2}


def severity(verdict: Dict[str, Any]) -> Tuple[int, int]:
    # A tier-matched escalate outranks an unclassified one, so a mixed
    # home+unclassified rm keeps its worst target (home) and `allow`
    # stays refused for the whole command.
    return (TIER_RANK[verdict["decision"]], 1 if verdict["matched"] else 0)

def load_config(workspace_dir: Optional[str] = None) -> Dict[str, Any]:
    base_cfg = {}
    if CONFIG_PATH.is_file():
        try:
            with open(CONFIG_PATH) as f:
                base_cfg = json.load(f)
        except Exception:
            pass

    ws = Path(workspace_dir) if workspace_dir else Path.cwd()
    ws_cfg_path = ws / ".guard-hooks.json"
    if ws_cfg_path.is_file():
        try:
            with open(ws_cfg_path) as f:
                ws_cfg = json.load(f)
                if "protected_files" in ws_cfg:
                    base_cfg.setdefault("protected_files", []).extend(ws_cfg["protected_files"])
                if "forbidden_commands" in ws_cfg:
                    base_cfg.setdefault("forbidden_commands", []).extend(ws_cfg["forbidden_commands"])
                if "path_tiers" in ws_cfg:
                    base_cfg["path_tiers"] = ws_cfg["path_tiers"]
                if "stamp_mode" in ws_cfg:
                    base_cfg["stamp_mode"] = ws_cfg["stamp_mode"]
                if "stamp_escape_after" in ws_cfg:
                    base_cfg["stamp_escape_after"] = ws_cfg["stamp_escape_after"]
                if "exam_files" in ws_cfg:
                    base_cfg.setdefault("exam_files", []).extend(ws_cfg["exam_files"])
        except Exception:
            pass

    return base_cfg

def is_protected_file(file_path: str, config: Dict[str, Any]) -> bool:
    name = Path(file_path).name
    full = str(file_path)
    protected = config.get("protected_files", [])
    for p in protected:
        if fnmatch.fnmatch(name, p) or fnmatch.fnmatch(full, p):
            return True
        if name.lower() == p.lower():
            return True
    return False

def check_file_action(action: str, file_path: str, workspace_dir: Optional[str] = None) -> Tuple[bool, str]:
    cfg = load_config(workspace_dir)
    if action in ("delete", "remove", "overwrite", "truncate"):
        if is_protected_file(file_path, cfg):
            return False, f"🛑 [GUARD-HOOK ERROR] Protected file '{file_path}' cannot be {action}d! (Kem Glitch Law: hooks always run regardless of prompt)"
    return True, "OK"

def expand_guard_vars(text: str) -> str:
    def repl(m: Any) -> str:
        name = m.group(1) or m.group(2)
        if name == "TMPDIR":
            return os.environ.get("TMPDIR") or "/tmp"
        if name == "HOME":
            home = os.environ.get("HOME")
            if home:
                return home
        return m.group(0)

    return GUARD_ENV_TOKEN.sub(repl, text)

def normalize_path_token(token: str) -> str:
    t = token.strip("\"'")
    if t.startswith("~"):
        home = os.environ.get("HOME")
        if home:
            t = home + t[1:]
    t = expand_guard_vars(t)
    while len(t) > 1 and t.endswith("/"):
        t = t[:-1]
    return t

def tier_for_path(path: str, tiers: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    name = os.path.basename(path)
    for tier in tiers:
        for raw_pattern in tier.get("match", []):
            pat = normalize_path_token(raw_pattern)
            if "/" in pat:
                if fnmatch.fnmatchcase(path, pat):
                    return tier
            elif (fnmatch.fnmatchcase(name, pat)
                  or fnmatch.fnmatchcase(path, pat)
                  or name.lower() == pat.lower()):
                return tier
    return None

def evaluate_path_tiers(cmd: str, config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    tiers = config.get("path_tiers")
    if not tiers:
        return None
    trigger = RM_TRIGGER.search(cmd)
    if trigger is None:
        return None
    tokens = cmd[trigger.end():].split()
    flags = [t for t in tokens if t.startswith("-") and t != "--"]
    if not any("r" in f.lower() for f in flags):
        return None

    worst: Optional[Dict[str, Any]] = None
    for tok in tokens:
        if tok.startswith("-"):
            continue
        if not tok.strip("\"'").startswith(ABSOLUTE_ISH_PREFIXES):
            continue
        path = normalize_path_token(tok)
        tier = tier_for_path(path, tiers)
        if tier is None:
            cand = {"decision": "escalate", "tier": "unclassified", "target": path, "matched": False}
        else:
            decision = tier.get("decision", "escalate")
            if decision not in TIER_RANK:
                decision = "escalate"
            cand = {
                "decision": decision,
                "tier": str(tier.get("name", "unclassified")),
                "target": path,
                "matched": True,
            }
        if worst is None or severity(cand) > severity(worst):
            worst = cand
    return worst

def append_audit(decision: str, tier: str, command: str, reason: str) -> None:
    try:
        target = os.environ.get("GUARD_AUDIT_LOG") or str(
            Path.home() / ".local/state/guard-hooks/decisions.jsonl"
        )
        path = Path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "decision": decision,
            "tier": tier,
            "command": command,
            "reason": reason,
        }
        with open(path, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception:
        pass

def classic_gates(cmd: str, config: Dict[str, Any]) -> Tuple[bool, str]:
    for item in config.get("forbidden_commands", []):
        pat = item.get("pattern", "")
        reason = item.get("reason", "Forbidden destructive pattern")
        if re.search(pat, cmd, re.I):
            return False, f"🛑 [GUARD-HOOK BLOCKED] Command halted by deterministic hook: {reason} (Pattern: '{pat}')"

    rm_match = re.search(r"\brm\s+.*", cmd)
    if rm_match:
        tokens = cmd.split()
        for t in tokens:
            cleaned = t.strip("\"'")
            if is_protected_file(cleaned, config):
                return False, f"🛑 [GUARD-HOOK BLOCKED] Attempting to delete protected file '{cleaned}'! Intercepted before execution."

    for sec_pat in config.get("secret_leak_patterns", []):
        if re.search(sec_pat, cmd):
            return False, "🛑 [GUARD-HOOK BLOCKED] Command contains exposed plaintext API key or private key! (Masked by secret shield)"

    return True, "OK"

def check_command(cmd: str, workspace_dir: Optional[str] = None) -> Tuple[bool, str]:
    cfg = load_config(workspace_dir)
    verdict = evaluate_path_tiers(cmd, cfg)

    if verdict is not None and verdict["decision"] in ("deny", "escalate"):
        if verdict["decision"] == "deny":
            reason = (
                f"🛑 [GUARD-HOOK BLOCKED] Tier '{verdict['tier']}' denies destructive "
                f"deletion of '{verdict['target']}': protected path. (Kem Glitch Law: "
                "hooks always run regardless of prompt)"
            )
        else:
            reason = (
                f"🛑 [GUARD-HOOK ESCALATE] Destructive deletion of '{verdict['target']}' "
                f"(tier '{verdict['tier']}') is not auto-approved: ask the operator "
                "before running it."
            )
        append_audit(verdict["decision"], verdict["tier"], cmd, reason)
        return False, reason

    allowed, msg = classic_gates(cmd, cfg)
    if not allowed:
        return False, msg

    if verdict is not None:
        append_audit(
            "allow-audit",
            verdict["tier"],
            cmd,
            f"tier '{verdict['tier']}' permits '{verdict['target']}' with audit",
        )
    return True, "OK"

def wrap_execution(cmd_tokens: List[str], workspace_dir: Optional[str] = None) -> int:
    cmd_str = " ".join(cmd_tokens)
    allowed, msg = check_command(cmd_str, workspace_dir)
    if not allowed:
        print(msg, file=sys.stderr)
        return 1

    try:
        proc = subprocess.run(cmd_str, shell=True)
        return proc.returncode
    except Exception as e:
        print(f"[guard-hooks] Execution failed: {e}", file=sys.stderr)
        return 1

def allow_execution(cmd_tokens: List[str], reason: str, workspace_dir: Optional[str] = None) -> int:
    cmd_str = " ".join(cmd_tokens)
    cfg = load_config(workspace_dir)
    verdict = evaluate_path_tiers(cmd_str, cfg)

    tier_holds = verdict is not None and (
        verdict["decision"] == "deny"
        or (verdict["decision"] == "escalate" and verdict["matched"])
    )
    if tier_holds:
        append_audit(verdict["decision"], verdict["tier"], cmd_str, reason)
        print(
            f"🛑 [GUARD-HOOK BLOCKED] allow cannot override tier '{verdict['tier']}' "
            f"(decision: {verdict['decision']}) for '{verdict['target']}'. Operator "
            f"reason attempted: '{reason}'. If this must run, ask the operator to "
            "execute it directly.",
            file=sys.stderr,
        )
        return 1

    allowed, msg = classic_gates(cmd_str, cfg)
    if not allowed:
        print(msg, file=sys.stderr)
        return 1

    append_audit("bypass", verdict["tier"] if verdict is not None else "unclassified", cmd_str, reason)
    try:
        proc = subprocess.run(cmd_str, shell=True)
        return proc.returncode
    except Exception as e:
        print(f"[guard-hooks] Execution failed: {e}", file=sys.stderr)
        return 1

def install_git_hook(repo_dir: Optional[str] = None, stamp: bool = False, comments: bool = False):
    repo = Path(repo_dir) if repo_dir else Path.cwd()
    hooks_dir = repo / ".git" / "hooks"
    if not hooks_dir.is_dir():
        print(f"[guard-hooks] Error: {repo} is not a git repository.", file=sys.stderr)
        return 1

    pre_commit_file = hooks_dir / "pre-commit"
    audit_line = "guard-hooks check-comments" if comments else "guard-hooks check-staged"
    hook_script = f"""#!/usr/bin/env bash
set -eo pipefail

echo "🔒 [guard-hooks] Running pre-commit deterministic audit..."
{audit_line}
"""
    if pre_commit_file.exists() and pre_commit_file.read_text(encoding="utf-8", errors="replace") != hook_script:
        print(
            f"[guard-hooks] Error: refusing to overwrite existing hook {pre_commit_file}: "
            "its content differs from the hook guard-hooks would install. "
            "Inspect or remove it manually, then re-run install-git-hook.",
            file=sys.stderr,
        )
        return 1
    pre_commit_file.write_text(hook_script)
    pre_commit_file.chmod(0o755)
    print(f"[guard-hooks] Successfully installed pre-commit hook at {pre_commit_file}")
    if stamp:
        commit_msg_file = hooks_dir / "commit-msg"
        commit_msg_script = "#!/usr/bin/env bash\nset -eo pipefail\nguard-hooks check-stamp --file \"$1\"\n"
        if commit_msg_file.exists() and commit_msg_file.read_text(encoding="utf-8", errors="replace") != commit_msg_script:
            print(
                f"[guard-hooks] Error: refusing to overwrite existing hook {commit_msg_file}: "
                "its content differs from the hook guard-hooks would install. "
                "Inspect or remove it manually, then re-run install-git-hook.",
                file=sys.stderr,
            )
            return 1
        commit_msg_file.write_text(commit_msg_script)
        commit_msg_file.chmod(0o755)
        print(f"[guard-hooks] Successfully installed commit-msg hook at {commit_msg_file}")
    return 0


STAMP_RE = re.compile(r"^Verified-by:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
EXEMPT_PREFIXES = ("Merge ", "Revert ", "fixup! ", "squash! ")


def _stamp_state_path(state_file: Optional[str]) -> Path:
    if state_file:
        return Path(state_file)
    env_path = os.environ.get("GUARD_STAMP_STATE")
    if env_path:
        return Path(env_path)
    return Path.home() / ".local" / "state" / "guard-hooks" / "stamp-state.json"


def _load_stamp_state(path: Path) -> Dict[str, int]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): int(v) for k, v in data.items()}
    except Exception:
        pass
    return {}


def _save_stamp_state(path: Path, state: Dict[str, int]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
    except Exception:
        pass


def check_stamp_gate(
    msg_file: Optional[str] = None,
    message: Optional[str] = None,
    mode: Optional[str] = None,
    allow_none: bool = False,
    escape_after: Optional[int] = None,
    state_file: Optional[str] = None,
    session: Optional[str] = None,
    emit_json: bool = False,
    workspace_dir: Optional[str] = None,
) -> int:
    """Validate commit message Verified-by trailer under off/observe/enforce with escape hatch."""
    cfg = load_config(workspace_dir)
    resolved_mode = (mode or os.environ.get("GUARD_STAMP_MODE") or cfg.get("stamp_mode") or "observe").lower()
    if resolved_mode not in ("off", "observe", "enforce"):
        resolved_mode = "observe"
    esc_limit = int(escape_after if escape_after is not None else cfg.get("stamp_escape_after", 2))
    allow_none_flag = allow_none or (os.environ.get("GUARD_ALLOW_VERIFIED_NONE") == "1")

    if message is not None:
        raw_msg = message
    elif msg_file:
        try:
            raw_msg = Path(msg_file).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            payload = {"command": "check-stamp", "allowed": False, "mode": resolved_mode, "reason": str(exc)}
            print(json.dumps(payload) if emit_json else f"🛑 [guard-hooks] {exc}", file=sys.stdout if emit_json else sys.stderr)
            return 1
    else:
        raw_msg = sys.stdin.read()

    active_lines = [line for line in raw_msg.splitlines() if not line.lstrip().startswith("#")]
    cleaned_msg = "\n".join(active_lines)
    first_nonempty = next((ln.strip() for ln in active_lines if ln.strip()), "")

    state_path = _stamp_state_path(state_file)
    sess_key = session or os.environ.get("GUARD_SESSION_ID") or str(Path.cwd())

    if first_nonempty.startswith(EXEMPT_PREFIXES):
        payload = {
            "command": "check-stamp", "allowed": True, "mode": resolved_mode,
            "verified_by": "exempt", "escaped": False,
            "reason": "merge/revert/fixup commit exempt",
        }
        print(json.dumps(payload) if emit_json else "✅ [guard-hooks] Exempt commit message permitted.")
        return 0

    matches = STAMP_RE.findall(cleaned_msg)
    stamp_val = matches[-1].strip() if matches else None
    valid_stamp = bool(stamp_val) and (stamp_val.lower() != "none" or allow_none_flag)

    if valid_stamp:
        state = _load_stamp_state(state_path)
        if state.get(sess_key, 0) != 0:
            state[sess_key] = 0
            _save_stamp_state(state_path, state)
        payload = {
            "command": "check-stamp", "allowed": True, "mode": resolved_mode,
            "verified_by": stamp_val, "escaped": False,
            "reason": "Verified-by trailer present",
        }
        print(json.dumps(payload) if emit_json else f"✅ [guard-hooks] Commit stamp verified: {stamp_val}")
        return 0

    if stamp_val and stamp_val.lower() == "none" and not allow_none_flag:
        miss_reason = "Verified-by: none requires --allow-none or GUARD_ALLOW_VERIFIED_NONE=1"
    else:
        miss_reason = "commit missing `Verified-by: <command or skill>` trailer"

    if resolved_mode == "off":
        payload = {
            "command": "check-stamp", "allowed": True, "mode": "off",
            "verified_by": stamp_val, "escaped": False, "reason": "stamp mode off",
        }
        if emit_json:
            print(json.dumps(payload))
        return 0

    if resolved_mode == "observe":
        append_audit("observe-miss", "stamp", "check-stamp", miss_reason)
        payload = {
            "command": "check-stamp", "allowed": True, "mode": "observe",
            "observed_miss": True, "verified_by": stamp_val, "escaped": False, "reason": miss_reason,
        }
        if emit_json:
            print(json.dumps(payload))
        else:
            print(f"⚠️ [guard-hooks] (observe) {miss_reason}", file=sys.stderr)
        return 0

    state = _load_stamp_state(state_path)
    prior_blocks = state.get(sess_key, 0)
    if esc_limit > 0 and prior_blocks >= esc_limit:
        state[sess_key] = 0
        _save_stamp_state(state_path, state)
        reason = f"{miss_reason}; allowed via {esc_limit}-block escape hatch"
        append_audit("escape-allow", "stamp", "check-stamp", reason)
        payload = {
            "command": "check-stamp", "allowed": True, "mode": "enforce",
            "verified_by": stamp_val, "escaped": True, "blocks": prior_blocks, "reason": reason,
        }
        if emit_json:
            print(json.dumps(payload))
        else:
            print(f"⚠️ [guard-hooks] {reason}", file=sys.stderr)
        return 0

    new_blocks = prior_blocks + 1
    state[sess_key] = new_blocks
    _save_stamp_state(state_path, state)
    append_audit("deny", "stamp", "check-stamp", miss_reason)
    payload = {
        "command": "check-stamp", "allowed": False, "mode": "enforce",
        "verified_by": stamp_val, "escaped": False, "blocks": new_blocks, "reason": miss_reason,
    }
    if emit_json:
        print(json.dumps(payload))
    else:
        print(f"🛑 [guard-hooks] Commit blocked ({new_blocks}/{esc_limit}): {miss_reason}", file=sys.stderr)
    return 1


def _matches_exam_pattern(rel_path: str, pattern: str) -> bool:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    pat = pattern.replace("\\", "/")
    while pat.startswith("./"):
        pat = pat[2:]
    if pat.endswith("/**"):
        prefix = pat[:-3].rstrip("/")
        if norm == prefix or norm.startswith(prefix + "/"):
            return True
    if fnmatch.fnmatchcase(norm, pat):
        return True
    name = os.path.basename(norm)
    if "/" not in pat and fnmatch.fnmatchcase(name, pat):
        return True
    return False


def check_exam_gate(
    files: Optional[List[str]] = None,
    enforce: bool = False,
    emit_json: bool = False,
    workspace_dir: Optional[str] = None,
) -> int:
    """Block edits to verification exam files when builder lock is enforced."""
    cfg = load_config(workspace_dir)
    locked = enforce or (os.environ.get("GUARD_BUILDER_LOCK") == "1")
    patterns = cfg.get("exam_files") or [
        ".verify/pass.json", ".verify/**", "REVIEW.md",
        ".agents/skills/verify-*/**", ".claude/skills/verify-*/**", ".opencode/skills/verify-*/**",
    ]
    if files:
        targets = [f.removeprefix("./") for f in files if f.strip()]
    else:
        res = subprocess.run(["git", "diff", "--cached", "--name-only"], capture_output=True, text=True)
        targets = [ln.strip().removeprefix("./") for ln in res.stdout.splitlines() if ln.strip()] if res.returncode == 0 else []

    matched = [f for f in targets if any(_matches_exam_pattern(f, p) for p in patterns)]
    allowed = (not locked) or (not matched)
    if not allowed:
        reason = "builder lock prevents modifying verification exam files: " + ", ".join(matched)
        append_audit("deny", "exam", "check-exam", reason)
    elif matched:
        reason = "exam files matched (builder lock inactive): " + ", ".join(matched)
    else:
        reason = "no verification exam files modified"

    payload = {
        "command": "check-exam",
        "allowed": allowed,
        "locked": locked,
        "matched": matched,
        "reason": reason,
    }
    if emit_json:
        print(json.dumps(payload))
    elif allowed:
        print(f"✅ [guard-hooks] {reason}")
    else:
        print(f"🛑 [guard-hooks] {reason}", file=sys.stderr)
    return 0 if allowed else 1

def check_staged_git():
    cfg = load_config()
    res = subprocess.run(["git", "diff", "--cached", "--name-only"], capture_output=True, text=True)
    if res.returncode != 0:
        return 0

    staged_files = [f.strip() for f in res.stdout.splitlines() if f.strip()]
    for f in staged_files:
        if is_protected_file(f, cfg):
            print(f"🛑 [GUARD-HOOK REJECTED] Cannot commit protected file: '{f}'!", file=sys.stderr)
            sys.exit(1)

    diff_res = subprocess.run(["git", "diff", "--cached"], capture_output=True, text=True)
    diff_text = diff_res.stdout
    for sec_pat in cfg.get("secret_leak_patterns", []):
        if re.search(sec_pat, diff_text):
            print(f"🛑 [GUARD-HOOK REJECTED] Commit aborted: Secret key leak detected in staged diff!", file=sys.stderr)
            sys.exit(1)

    print("✅ [guard-hooks] Staged changes passed all deterministic safety checks.")
    return 0

def protect_file(file_name: str, workspace_dir: Optional[str] = None):
    ws = Path(workspace_dir) if workspace_dir else Path.cwd()
    cfg_path = ws / ".guard-hooks.json"
    data = {"protected_files": []}
    if cfg_path.is_file():
        try:
            with open(cfg_path) as f:
                data = json.load(f)
        except Exception:
            pass

    if file_name not in data["protected_files"]:
        data["protected_files"].append(file_name)

    with open(cfg_path, "w") as f:
        json.dump(data, f, indent=2)

    print(f"[guard-hooks] Added '{file_name}' to local protection list at {cfg_path}")

def emit(payload: dict, ok: bool) -> None:
    """The JSON face: one object on stdout when allowed, nothing when blocked.

    A block keeps exit 1 rather than the guide's 2: guard-hooks is wired into
    git pre-commit hooks and existing callers test for a non-zero status, so
    the status is part of the contract and changing it is not this change's to
    make.
    """
    if not ok:
        print(payload.get("reason", "blocked"), file=sys.stderr)
        sys.exit(1)
    print(json.dumps(payload))


def main():
    p = argparse.ArgumentParser(epilog='Exit codes: 0 success; 1 runtime/validation error; 2 invalid arguments (usage error); other non-zero values are script-specific.', description="Deterministic Guard Hooks (Kem Glitch Architecture)")
    sub = p.add_subparsers(dest="cmd")

    chk_p = sub.add_parser("check", help="Check command or file action against deterministic guardrails")
    chk_p.add_argument("command", help="Shell command to validate")
    chk_p.add_argument("--json", action="store_true", help="Emit one JSON object instead of prose")

    act_p = sub.add_parser("check-file", help="Check file action safety (delete/overwrite)")
    act_p.add_argument("action", choices=["delete", "overwrite", "truncate"], help="Action type")
    act_p.add_argument("file", help="Target file path")
    act_p.add_argument("--json", action="store_true", help="Emit one JSON object instead of prose")

    wrap_p = sub.add_parser("wrap", help="Wrap and execute command with pre-execution safety gate")
    wrap_p.add_argument("command", nargs=argparse.REMAINDER, help="Command to safely execute")

    allow_p = sub.add_parser("allow", help="Execute a command with a recorded operator reason (bypasses only the unclassified default-deny)")
    allow_p.add_argument("--reason", required=True, help="Operator justification, recorded in the audit ledger")
    allow_p.add_argument("command", nargs=argparse.REMAINDER, help="Command to execute, placed after a '--' separator")

    prot_p = sub.add_parser("protect", help="Add file to protected targets in current repo")
    prot_p.add_argument("file", help="Filename or pattern to lock (e.g. KeepMD, *.key)")

    sub.add_parser("check-staged", help="Audit git staged files and diffs for protected files and leaks")
    chk_stamp_p = sub.add_parser("check-stamp", help="Validate Verified-by commit stamp")
    chk_stamp_p.add_argument("--file", dest="msg_file", default=None, help="Commit message file")
    chk_stamp_p.add_argument("--message", default=None, help="Commit message text")
    chk_stamp_p.add_argument("--mode", choices=["off", "observe", "enforce"], default=None)
    chk_stamp_p.add_argument("--allow-none", action="store_true")
    chk_stamp_p.add_argument("--escape-after", type=int, default=None, metavar="N")
    chk_stamp_p.add_argument("--state-file", default=None)
    chk_stamp_p.add_argument("--session", default=None)
    chk_stamp_p.add_argument("--json", action="store_true")

    chk_exam_p = sub.add_parser("check-exam", help="Block edits to verification exam files when locked")
    chk_exam_p.add_argument("--file", action="append", dest="exam_files", default=[])
    chk_exam_p.add_argument("--enforce", action="store_true")
    chk_exam_p.add_argument("--json", action="store_true")

    inst_p = sub.add_parser("install-git-hook", help="Install pre-commit and optional commit-msg hooks")
    inst_p.add_argument("--comments", action="store_true")
    inst_p.add_argument("--stamp", action="store_true")

    args = p.parse_args()
    if args.cmd == "check":
        ok, msg = check_command(args.command)
        if args.json:
            emit({"command": args.command, "allowed": ok, "reason": msg if not ok else "permitted"}, ok)
            return
        if not ok:
            print(msg, file=sys.stderr)
            sys.exit(1)
        print("✅ [guard-hooks] Command permitted.")
    elif args.cmd == "check-file":
        ok, msg = check_file_action(args.action, args.file)
        if args.json:
            emit({"action": args.action, "file": args.file, "allowed": ok,
                  "reason": msg if not ok else "permitted"}, ok)
            return
        if not ok:
            print(msg, file=sys.stderr)
            sys.exit(1)
        print(f"✅ [guard-hooks] Action '{args.action}' permitted on {args.file}.")
    elif args.cmd == "wrap":
        if not args.command:
            p.print_help()
            sys.exit(1)
        code = wrap_execution(args.command)
        sys.exit(code)
    elif args.cmd == "allow":
        tokens = list(args.command)
        if tokens and tokens[0] == "--":
            tokens = tokens[1:]
        if not tokens:
            p.print_help()
            sys.exit(1)
        sys.exit(allow_execution(tokens, args.reason))
    elif args.cmd == "protect":
        protect_file(args.file)
    elif args.cmd == "check-staged":
        sys.exit(check_staged_git())
    elif args.cmd == "check-stamp":
        sys.exit(check_stamp_gate(
            msg_file=args.msg_file,
            message=args.message,
            mode=args.mode,
            allow_none=args.allow_none,
            escape_after=args.escape_after,
            state_file=args.state_file,
            session=args.session,
            emit_json=args.json,
        ))
    elif args.cmd == "check-exam":
        sys.exit(check_exam_gate(
            files=args.exam_files or None,
            enforce=args.enforce,
            emit_json=args.json,
        ))
    elif args.cmd == "install-git-hook":
        sys.exit(install_git_hook(comments=args.comments, stamp=args.stamp))
    else:
        p.print_help()

if __name__ == "__main__":
    main()
