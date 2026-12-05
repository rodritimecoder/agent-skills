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

def install_git_hook(repo_dir: Optional[str] = None):
    repo = Path(repo_dir) if repo_dir else Path.cwd()
    hooks_dir = repo / ".git" / "hooks"
    if not hooks_dir.is_dir():
        print(f"[guard-hooks] Error: {repo} is not a git repository.", file=sys.stderr)
        return 1

    pre_commit_file = hooks_dir / "pre-commit"
    hook_script = f"""#!/usr/bin/env bash
# Installed by guard-hooks (Kem Glitch Deterministic Hook Architecture)
set -eo pipefail

echo "🔒 [guard-hooks] Running pre-commit deterministic audit..."
python3 /run/media/rodri/AI/skills/guard-hooks/guard_hooks.py check-staged
"""
    pre_commit_file.write_text(hook_script)
    pre_commit_file.chmod(0o755)
    print(f"[guard-hooks] Successfully installed pre-commit hook at {pre_commit_file}")
    return 0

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
    sub.add_parser("install-git-hook", help="Install pre-commit hook in current git repository")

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
    elif args.cmd == "install-git-hook":
        sys.exit(install_git_hook())
    else:
        p.print_help()

if __name__ == "__main__":
    main()
