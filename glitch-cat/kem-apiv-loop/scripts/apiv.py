"""Harness-agnostic APIV loop state machine and plan gate CLI."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import board  # noqa: E402
import plan_check  # noqa: E402

SCHEMA_VERSION = 1
EXIT_OK = 0
EXIT_GATE = 1
EXIT_USAGE = 2

VALID_PHASES = ("align", "plan", "implement", "verify", "close")
REPAIR_CAP = 3
SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
RESERVED_SLUGS = frozenset({"active"})


class ApivError(Exception):
    def __init__(self, message: str, exit_code: int = EXIT_GATE, payload: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code
        self.payload = payload


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_slug(slug: str, exit_code: int = EXIT_USAGE) -> str:
    cleaned = slug.strip()
    if not cleaned or ".." in cleaned or cleaned in RESERVED_SLUGS or not SLUG_RE.match(cleaned):
        raise ApivError(
            f"invalid slug {slug!r}: must match {SLUG_RE.pattern}, never contain '..', and not be 'active'",
            exit_code=exit_code,
        )
    return cleaned


def apiv_dir(repo: Path) -> Path:
    return repo / ".apiv"


def active_pointer_path(repo: Path) -> Path:
    return apiv_dir(repo) / "active"


def run_dir_for(repo: Path, slug: str) -> Path:
    base = apiv_dir(repo)
    candidate = base / slug
    if candidate.is_symlink():
        raise ApivError(f"run directory must not be a symlink: {candidate}", exit_code=EXIT_GATE)
    base_resolved = base.resolve()
    cand_resolved = candidate.resolve()
    if cand_resolved.parent != base_resolved:
        raise ApivError(f"run directory escapes .apiv/: {slug!r}", exit_code=EXIT_USAGE)
    return candidate


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    atomic_write_text(path, json.dumps(data, indent=2) + "\n")


def read_active_slug(repo: Path) -> str:
    pointer = active_pointer_path(repo)
    if pointer.is_symlink():
        raise ApivError(f"active pointer must not be a symlink: {pointer}", exit_code=EXIT_GATE)
    if not pointer.is_file():
        raise ApivError(
            "no active run (set via 'apiv active <slug>' or pass --slug)",
            exit_code=EXIT_GATE,
        )
    raw = pointer.read_text(encoding="utf-8").strip()
    return validate_slug(raw, exit_code=EXIT_GATE)


def resolve_slug(repo: Path, explicit_slug: str | None) -> str:
    if explicit_slug is not None:
        return validate_slug(explicit_slug, exit_code=EXIT_USAGE)
    return read_active_slug(repo)


def load_state(repo: Path, slug: str) -> tuple[Path, dict[str, Any]]:
    run_dir = run_dir_for(repo, slug)
    state_path = run_dir / "state.json"
    if state_path.is_symlink():
        raise ApivError(f"state file must not be a symlink: {state_path}", exit_code=EXIT_GATE)
    if not state_path.is_file():
        raise ApivError(f"missing state.json for run {slug!r}: {state_path}", exit_code=EXIT_GATE)
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ApivError(f"failed to parse {state_path}: {exc}", exit_code=EXIT_GATE) from exc
    if not isinstance(state, dict) or state.get("schema") != SCHEMA_VERSION:
        raise ApivError(f"invalid state schema in {state_path} (expected schema {SCHEMA_VERSION})", exit_code=EXIT_GATE)
    state.setdefault("slices", [])
    state.setdefault("openFailures", [])
    state.setdefault("processes", [])
    return run_dir, state


def save_state(run_dir: Path, state: dict[str, Any]) -> None:
    state["updatedAt"] = utcnow_iso()
    atomic_write_json(run_dir / "state.json", state)


def _run_git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None


def git_tree_state(repo: Path) -> dict[str, Any]:
    inside = _run_git(repo, ["rev-parse", "--is-inside-work-tree"])
    if inside is None or inside.returncode != 0 or inside.stdout.strip() != "true":
        return {"inGit": False, "treeSha": None, "headTreeSha": None, "indexTreeSha": None, "dirtyTracked": False}

    head_proc = _run_git(repo, ["rev-parse", "--verify", "HEAD^{tree}"])
    head_tree = head_proc.stdout.strip() if head_proc and head_proc.returncode == 0 else None

    index_proc = _run_git(repo, ["write-tree"])
    index_tree = index_proc.stdout.strip() if index_proc and index_proc.returncode == 0 else None

    diff_proc = _run_git(repo, ["diff", "--quiet", "--", ".", ":!.apiv"])
    dirty_tracked = diff_proc is not None and diff_proc.returncode != 0

    current_tree = index_tree if (index_tree and (head_tree is None or index_tree != head_tree)) else (head_tree or index_tree)
    return {
        "inGit": True,
        "treeSha": current_tree,
        "headTreeSha": head_tree,
        "indexTreeSha": index_tree,
        "dirtyTracked": dirty_tracked,
    }


def is_pid_alive(pid: int) -> bool:
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except ProcessLookupError:
        return False


def surviving_processes(state: dict[str, Any]) -> list[dict[str, Any]]:
    alive: list[dict[str, Any]] = []
    for entry in state.get("processes", []):
        if isinstance(entry, dict) and is_pid_alive(entry.get("pid", 0)):
            alive.append(entry)
    return alive


def _resolve_plan_file(repo: Path, run_dir: Path, slug: str) -> Path:
    nested = run_dir / "plan.md"
    if nested.is_file():
        return nested
    flat = repo / ".apiv" / f"{slug}.md"
    if flat.is_file():
        return flat
    return nested


def _resolve_verify_file(repo: Path, run_dir: Path) -> Path | None:
    nested = run_dir / "verify.json"
    if nested.is_file():
        return nested
    shared = repo / ".verify" / "pass.json"
    if shared.is_file():
        return shared
    return None


def check_close_gate(repo: Path, run_dir: Path) -> tuple[bool, str, dict[str, Any]]:
    nested_verify = run_dir / "verify.json"
    shared_verify = repo / ".verify" / "pass.json"
    verify_path = _resolve_verify_file(repo, run_dir)
    if verify_path is None:
        return (
            False,
            f"missing verify.json: {nested_verify} (also checked {shared_verify})",
            {"verifyPath": str(nested_verify), "fallbackVerifyPath": str(shared_verify)},
        )
    try:
        verify = json.loads(verify_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"invalid verify.json: {exc}", {"verifyPath": str(verify_path)}

    if not isinstance(verify, dict):
        return False, "verify.json must be a JSON object", {"verifyPath": str(verify_path)}
    if verify.get("schema") != SCHEMA_VERSION:
        return False, f"verify.json schema must be {SCHEMA_VERSION}", {"verifyPath": str(verify_path)}
    verdict = verify.get("verdict")
    exit_code = verify.get("exit")
    if verdict != "pass" or not isinstance(exit_code, int) or isinstance(exit_code, bool) or exit_code != 0:
        return (
            False,
            f"verify.json did not pass (verdict={verdict!r}, exit={exit_code!r})",
            {"verifyPath": str(verify_path), "verdict": verdict, "exit": exit_code},
        )

    expected_tree = verify.get("treeSha")
    if not isinstance(expected_tree, str) or not expected_tree.strip():
        return False, "verify.json missing valid treeSha", {"verifyPath": str(verify_path)}

    git_info = git_tree_state(repo)
    if not git_info["inGit"] or not git_info["treeSha"]:
        return (
            False,
            "not inside a git repository; cannot verify verify.json treeSha (use --force)",
            {"verifyPath": str(verify_path), "expectedTreeSha": expected_tree},
        )
    if git_info["dirtyTracked"]:
        return (
            False,
            "working tree has unstaged tracked changes outside .apiv/",
            {
                "verifyPath": str(verify_path),
                "expectedTreeSha": expected_tree,
                "currentTreeSha": git_info["treeSha"],
            },
        )
    if expected_tree.strip() != git_info["treeSha"]:
        return (
            False,
            f"stale verify.json treeSha: verify={expected_tree.strip()} current={git_info['treeSha']}",
            {
                "verifyPath": str(verify_path),
                "expectedTreeSha": expected_tree.strip(),
                "currentTreeSha": git_info["treeSha"],
            },
        )
    return True, "ok", {
        "verifyPath": str(verify_path),
        "treeSha": git_info["treeSha"],
        "verdict": verdict,
        "exit": exit_code,
    }


def build_plan_template(slug: str, goal: str, not_building: str, metric: str) -> str:
    return (
        f"# {slug}\n\n"
        f"## Goal\n{goal or 'TBD'}\n\n"
        f"## Not building\n{not_building or 'None specified'}\n\n"
        f"## How it runs\n{metric or 'TBD'}\n\n"
        f"## Slices\n- [ ] 1. Define first vertical slice through the real entry point\n\n"
        f"## Progress\n- initialized\n\n"
        f"## Plan Review\n- [ ] Pending fresh-context review\n"
    )


def find_slice(state: dict[str, Any], slice_id: int) -> dict[str, Any]:
    for item in state["slices"]:
        if item.get("id") == slice_id:
            return item
    raise ApivError(f"slice {slice_id} not found", exit_code=EXIT_GATE)


def _matches_slice_failure(failure: dict[str, Any], slice_item: dict[str, Any]) -> bool:
    check = str(failure.get("check", "")).strip()
    sid = slice_item.get("id")
    name = str(slice_item.get("name", "")).strip()
    candidates = {f"slice:{sid}", f"slice-{sid}", str(sid)}
    if name:
        candidates.add(name)
    return check in candidates


def format_projection(state: dict[str, Any], max_chars: int = 1600, board_path: Path | None = None) -> tuple[str, bool]:
    if max_chars < 1:
        raise ApivError("--max-chars must be >= 1", exit_code=EXIT_USAGE)

    slices = state.get("slices", [])
    done_count = sum(1 for s in slices if s.get("status") == "done")
    total_count = len(slices)
    header_parts = [
        f"run={state.get('slug', '')}",
        f"phase={state.get('phase', '')}",
        f"slices={done_count}/{total_count}",
    ]
    if state.get("repairCapReached"):
        header_parts.append("repairCap=true")
    if state.get("lastGreenTreeSha"):
        header_parts.append(f"green={state['lastGreenTreeSha']}")

    lines = [" ".join(header_parts)]
    next_cmd = state.get("next")
    if next_cmd:
        lines.append(f"next: {next_cmd}")

    failures = [f for f in state.get("openFailures", []) if isinstance(f, dict)]
    if failures:
        lines.append(f"failures ({len(failures)}):")
        for fail in failures:
            check = str(fail.get("check", "check"))
            log = str(fail.get("log", "")).strip()
            summary = str(fail.get("summary", "")).strip()
            parts = [f"- {check}"]
            if summary:
                parts.append(summary)
            if log:
                parts.append(f"log={log}")
            lines.append(" | ".join(parts))

    live_pids = surviving_processes(state)
    if live_pids:
        lines.append(f"pids ({len(live_pids)}):")
        for proc in live_pids:
            pid = proc.get("pid")
            cmd = str(proc.get("cmd", "")).strip()
            log = str(proc.get("log", "")).strip()
            entry = f"- {pid}: {cmd}" if cmd else f"- {pid}"
            if log:
                entry += f" log={log}"
            lines.append(entry)

    if board_path is not None:
        board_line = board.board_summary_line(board_path, state)
        if board_line:
            lines.append(board_line)

    budget = max(1, max_chars - 1) if max_chars >= 2 else max_chars
    full_text = "\n".join(lines)
    if len(full_text) <= budget:
        return full_text, False

    marker = "...[truncated]"
    if budget <= len(marker):
        return full_text[:budget], True

    kept: list[str] = []
    used = 0
    for line in lines:
        add_len = len(line) + (1 if kept else 0)
        if used + add_len + len(marker) + 1 <= budget:
            kept.append(line)
            used += add_len
        else:
            break
    if not kept:
        return full_text[: budget - len(marker)] + marker, True
    return "\n".join(kept) + "\n" + marker, True


def emit(args: argparse.Namespace, payload: dict[str, Any], text: str) -> None:
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2))
    else:
        print(text)


def cmd_init(args: argparse.Namespace, repo: Path) -> int:
    slug = validate_slug(args.slug, exit_code=EXIT_USAGE)
    run_dir = run_dir_for(repo, slug)
    state_path = run_dir / "state.json"
    if state_path.exists():
        raise ApivError(f"run already exists: {slug}", exit_code=EXIT_GATE)

    (run_dir / "logs").mkdir(parents=True, exist_ok=True)
    (run_dir / "runs").mkdir(parents=True, exist_ok=True)

    git_info = git_tree_state(repo)
    goal = args.goal or ""
    not_building = args.not_building or ""
    metric = args.metric or ""
    flat_plan = repo / ".apiv" / f"{slug}.md"
    plan_ref = f".apiv/{slug}.md" if flat_plan.is_file() else f".apiv/{slug}/plan.md"
    state = {
        "schema": SCHEMA_VERSION,
        "slug": slug,
        "phase": "align",
        "goal": goal,
        "metric": metric,
        "slices": [],
        "treeSha": git_info["treeSha"],
        "lastGreenTreeSha": None,
        "openFailures": [],
        "processes": [],
        "next": f"apiv check {plan_ref} --enforce",
        "updatedAt": utcnow_iso(),
    }
    atomic_write_json(state_path, state)
    if not flat_plan.is_file():
        atomic_write_text(run_dir / "plan.md", build_plan_template(slug, goal, not_building, metric))

    if args.activate:
        atomic_write_text(active_pointer_path(repo), f"{slug}\n")

    payload = {
        "ok": True,
        "slug": slug,
        "dir": str(run_dir),
        "active": bool(args.activate),
        "state": state,
    }
    suffix = " (active)" if args.activate else ""
    emit(args, payload, f"initialized {slug} at {run_dir}{suffix}")
    return EXIT_OK


def cmd_active(args: argparse.Namespace, repo: Path) -> int:
    if args.clear and args.slug is not None:
        raise ApivError("cannot combine --clear with a slug argument", exit_code=EXIT_USAGE)

    pointer = active_pointer_path(repo)
    if args.clear:
        if pointer.is_symlink() or pointer.exists():
            pointer.unlink()
        emit(args, {"ok": True, "active": None}, "cleared active run")
        return EXIT_OK

    if args.slug is not None:
        slug = validate_slug(args.slug, exit_code=EXIT_USAGE)
        run_dir = run_dir_for(repo, slug)
        if not run_dir.is_dir():
            raise ApivError(f"run directory not found: {run_dir}", exit_code=EXIT_GATE)
        atomic_write_text(pointer, f"{slug}\n")
        emit(args, {"ok": True, "active": slug}, slug)
        return EXIT_OK

    slug = read_active_slug(repo)
    emit(args, {"ok": True, "active": slug}, slug)
    return EXIT_OK


def cmd_status(args: argparse.Namespace, repo: Path) -> int:
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)
    slices = state["slices"]
    done = sum(1 for s in slices if s.get("status") == "done")
    live = surviving_processes(state)
    dead_count = len(state["processes"]) - len(live)

    lines = [
        f"run: {slug} | phase: {state.get('phase')} | slices: {done}/{len(slices)}",
        f"goal: {state.get('goal') or '(unset)'}",
        f"metric: {state.get('metric') or '(unset)'}",
        f"treeSha: {state.get('treeSha') or 'none'} | lastGreenTreeSha: {state.get('lastGreenTreeSha') or 'none'}",
        f"openFailures: {len(state['openFailures'])} | pids: {len(live)} live, {dead_count} dead",
    ]
    if state.get("repairCapReached"):
        lines.append("repairCapReached: true")
    for s in slices:
        flag = " [repairCap]" if s.get("repairCapReached") else ""
        lines.append(f"  - [{s.get('status')}] #{s.get('id')} {s.get('name')} (rounds={s.get('rounds', 0)}){flag}")
    lines.append(f"next: {state.get('next') or ''}")

    payload = {
        "ok": True,
        "slug": slug,
        "dir": str(run_dir),
        "state": state,
        "livePids": len(live),
        "deadPids": dead_count,
    }
    emit(args, payload, "\n".join(lines))
    return EXIT_OK


def _next_for_phase(phase: str, slug: str) -> str:
    if phase == "align":
        return "apiv phase plan"
    if phase == "plan":
        return f"apiv check .apiv/{slug}/plan.md --enforce"
    if phase == "implement":
        return "apiv status"
    if phase == "verify":
        return "apiv close"
    return "closed"


def cmd_phase(args: argparse.Namespace, repo: Path) -> int:
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)
    target = args.target

    if target == "implement" and not args.force:
        plan_path = _resolve_plan_file(repo, run_dir, slug)
        if not plan_path.is_file():
            raise ApivError(
                f"cannot enter implement: missing {plan_path} (use --force to override)",
                exit_code=EXIT_GATE,
                payload={"ok": False, "phase": target, "slug": slug, "error": "missing_plan"},
            )
        result = plan_check.check_plan_file(plan_path)
        if not result["ok"]:
            detail = "\n".join(plan_check.format_findings_text(result, "enforce"))
            raise ApivError(
                f"cannot enter implement: plan check failed\n{detail}",
                exit_code=EXIT_GATE,
                payload={"ok": False, "phase": target, "slug": slug, "planCheck": result},
            )

    if target == "close" and not args.force:
        ok, reason, details = check_close_gate(repo, run_dir)
        if not ok:
            raise ApivError(
                f"cannot enter close: {reason}",
                exit_code=EXIT_GATE,
                payload={"ok": False, "phase": target, "slug": slug, "error": reason, "details": details},
            )

    git_info = git_tree_state(repo)
    state["phase"] = target
    if git_info["inGit"]:
        state["treeSha"] = git_info["treeSha"]
    state["next"] = _next_for_phase(target, slug)
    save_state(run_dir, state)

    payload = {
        "ok": True,
        "slug": slug,
        "phase": target,
        "forced": bool(args.force),
        "treeSha": state.get("treeSha"),
        "next": state["next"],
    }
    forced_note = " (forced)" if args.force else ""
    emit(args, payload, f"{slug}: phase -> {target}{forced_note}")
    return EXIT_OK


def _parse_depends_on(raw: str | None, self_id: int) -> list[int]:
    if not raw:
        return []
    deps: set[int] = set()
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        if not token.isdigit() or int(token) <= 0:
            raise ApivError(f"invalid --depends-on slice id {token!r}: expected positive integers", exit_code=EXIT_USAGE)
        dep_id = int(token)
        if dep_id == self_id:
            raise ApivError(f"slice {self_id} cannot depend on itself", exit_code=EXIT_USAGE)
        deps.add(dep_id)
    return sorted(deps)


def _parse_owner(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    try:
        return board.normalize_agent(raw)
    except board.BoardError as exc:
        raise ApivError(exc.message, exit_code=EXIT_USAGE) from exc


def cmd_slice_add(args: argparse.Namespace, repo: Path) -> int:
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)
    if not args.name:
        raise ApivError("--name is required for slice add", exit_code=EXIT_USAGE)

    existing_ids = [int(s.get("id", 0)) for s in state["slices"]]
    sid = args.id if args.id is not None else (max(existing_ids, default=0) + 1)
    if sid <= 0:
        raise ApivError("--id must be a positive integer", exit_code=EXIT_USAGE)
    if sid in existing_ids:
        raise ApivError(f"slice {sid} already exists", exit_code=EXIT_GATE)

    files = [part.strip() for part in (args.files or "").split(",") if part.strip()]
    depends_on = _parse_depends_on(args.depends_on, sid)
    owner = _parse_owner(args.owner)
    parallel = (args.parallel or "no").lower() == "yes"
    item: dict[str, Any] = {
        "id": sid,
        "name": args.name,
        "files": files,
        "status": "pending",
        "rounds": 0,
        "bar": args.bar or "",
        "lastLog": None,
        "parallel": parallel,
        "dependsOn": depends_on,
    }
    if owner:
        item["owner"] = owner
    if args.worktree:
        item["worktree"] = args.worktree
    if args.branch:
        item["branch"] = args.branch
    state["slices"].append(item)
    save_state(run_dir, state)
    emit(args, {"ok": True, "slug": slug, "slice": item}, f"{slug}: added slice #{sid} {item['name']}")
    return EXIT_OK


def cmd_slice_start(args: argparse.Namespace, repo: Path) -> int:
    if args.id is None:
        raise ApivError("--id is required for slice start", exit_code=EXIT_USAGE)
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)
    item = find_slice(state, args.id)
    item["status"] = "in_progress"
    owner = _parse_owner(args.owner)
    if owner:
        item["owner"] = owner
    if args.worktree:
        item["worktree"] = args.worktree
    if args.branch:
        item["branch"] = args.branch
    state["next"] = f"apiv slice done --id {args.id}"
    save_state(run_dir, state)
    emit(args, {"ok": True, "slug": slug, "slice": item}, f"{slug}: slice #{args.id} -> in_progress")
    return EXIT_OK


def cmd_slice_done(args: argparse.Namespace, repo: Path) -> int:
    if args.id is None:
        raise ApivError("--id is required for slice done", exit_code=EXIT_USAGE)
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)
    item = find_slice(state, args.id)
    item["status"] = "done"
    if args.log is not None:
        item["lastLog"] = args.log
    if "repairCapReached" in item:
        item["repairCapReached"] = False

    state["openFailures"] = [
        f for f in state["openFailures"] if not (isinstance(f, dict) and _matches_slice_failure(f, item))
    ]
    if "repairCapReached" in state:
        state["repairCapReached"] = any(s.get("repairCapReached") for s in state["slices"])

    git_info = git_tree_state(repo)
    if git_info["inGit"] and git_info["treeSha"]:
        state["treeSha"] = git_info["treeSha"]
        state["lastGreenTreeSha"] = git_info["treeSha"]

    save_state(run_dir, state)
    payload = {
        "ok": True,
        "slug": slug,
        "slice": item,
        "lastGreenTreeSha": state.get("lastGreenTreeSha"),
    }
    emit(args, payload, f"{slug}: slice #{args.id} -> done")
    return EXIT_OK


def cmd_slice_fail(args: argparse.Namespace, repo: Path) -> int:
    if args.id is None:
        raise ApivError("--id is required for slice fail", exit_code=EXIT_USAGE)
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)
    item = find_slice(state, args.id)
    item["status"] = "failed"
    item["rounds"] = int(item.get("rounds", 0)) + 1
    if args.log is not None:
        item["lastLog"] = args.log

    check_key = f"slice:{args.id}"
    failure = {
        "check": check_key,
        "log": args.log or "",
        "summary": args.summary or f"slice {args.id} failed (round {item['rounds']})",
    }
    state["openFailures"] = [
        f for f in state["openFailures"] if not (isinstance(f, dict) and f.get("check") == check_key)
    ]
    state["openFailures"].append(failure)

    cap_hit = item["rounds"] >= REPAIR_CAP
    if cap_hit:
        item["repairCapReached"] = True
        state["repairCapReached"] = True
        state["next"] = "align"
    else:
        state["next"] = f"apiv slice start --id {args.id}"

    save_state(run_dir, state)
    payload = {
        "ok": True,
        "slug": slug,
        "slice": item,
        "repairCapReached": cap_hit,
        "next": state["next"],
        "failure": failure,
    }
    note = " [repairCapReached -> align]" if cap_hit else ""
    emit(args, payload, f"{slug}: slice #{args.id} -> failed (round {item['rounds']}){note}")
    return EXIT_OK


def cmd_pid_add(args: argparse.Namespace, repo: Path) -> int:
    if args.pid is None or args.pid <= 0:
        raise ApivError("--pid must be a positive integer", exit_code=EXIT_USAGE)
    if not args.cmd:
        raise ApivError("--cmd is required for pid add", exit_code=EXIT_USAGE)
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)
    entry = {
        "pid": args.pid,
        "cmd": args.cmd,
        "log": args.log or "",
        "startedAt": utcnow_iso(),
    }
    state["processes"] = [p for p in state["processes"] if not (isinstance(p, dict) and p.get("pid") == args.pid)]
    state["processes"].append(entry)
    save_state(run_dir, state)
    emit(args, {"ok": True, "slug": slug, "process": entry}, f"{slug}: tracked pid {args.pid}")
    return EXIT_OK


def cmd_pid_list(args: argparse.Namespace, repo: Path) -> int:
    slug = resolve_slug(repo, args.slug)
    _, state = load_state(repo, slug)
    rows: list[dict[str, Any]] = []
    lines: list[str] = []
    for entry in state["processes"]:
        if not isinstance(entry, dict):
            continue
        pid = entry.get("pid", 0)
        alive = is_pid_alive(pid)
        row = {**entry, "alive": alive}
        rows.append(row)
        status = "alive" if alive else "dead"
        log_part = f" log={entry['log']}" if entry.get("log") else ""
        lines.append(f"{pid} [{status}] {entry.get('cmd', '')}{log_part}")
    text = "\n".join(lines) if lines else "no tracked pids"
    emit(args, {"ok": True, "slug": slug, "processes": rows}, text)
    return EXIT_OK


def cmd_pid_prune(args: argparse.Namespace, repo: Path) -> int:
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)
    kept: list[dict[str, Any]] = []
    removed: list[int] = []
    for entry in state["processes"]:
        if not isinstance(entry, dict):
            continue
        pid = entry.get("pid", 0)
        if is_pid_alive(pid):
            kept.append(entry)
        else:
            removed.append(pid)
    state["processes"] = kept
    save_state(run_dir, state)
    payload = {
        "ok": True,
        "slug": slug,
        "removed": removed,
        "remaining": [p["pid"] for p in kept],
    }
    emit(args, payload, f"{slug}: pruned {len(removed)} dead pid(s), {len(kept)} alive")
    return EXIT_OK


def cmd_project(args: argparse.Namespace, repo: Path) -> int:
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)
    text, truncated = format_projection(state, max_chars=args.max_chars, board_path=run_dir / "board.jsonl")
    payload = {
        "ok": True,
        "slug": slug,
        "maxChars": args.max_chars,
        "length": len(text),
        "truncated": truncated,
        "text": text,
    }
    emit(args, payload, text)
    return EXIT_OK


def cmd_brief(args: argparse.Namespace, repo: Path) -> int:
    if args.max_chars < 1:
        raise ApivError("--max-chars must be >= 1", exit_code=EXIT_USAGE)
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)
    item = find_slice(state, args.id)
    files = [str(f).strip() for f in item.get("files", []) if str(f).strip()]
    bar = str(item.get("bar", "")).strip()
    missing: list[str] = []
    if not files:
        missing.append("files")
    if not bar:
        missing.append("bar")
    if missing:
        raise ApivError(
            f"slice #{args.id} missing {', '.join(missing)} (set --files and --bar via 'apiv slice add')",
            exit_code=EXIT_GATE,
            payload={"ok": False, "slug": slug, "id": args.id, "missing": missing},
        )

    owner = str(item.get("owner") or f"s{args.id}").strip().lstrip("@").lower()
    depends_on = [int(d) for d in item.get("dependsOn", []) if isinstance(d, int)]
    worktree = str(item.get("worktree") or "").strip()
    branch = str(item.get("branch") or "").strip()
    parallel = bool(item.get("parallel", False))
    goal_line = " ".join(str(state.get("goal") or "").split())
    if len(goal_line) > 160:
        goal_line = goal_line[:159] + "…"

    ws_parts: list[str] = []
    if worktree:
        ws_parts.append(f"worktree={worktree}")
    if branch:
        ws_parts.append(f"branch={branch}")
    ws_text = " ".join(ws_parts) if ws_parts else "isolated share/branch"
    deps_text = ", ".join(str(d) for d in depends_on) if depends_on else "none"
    ref_hint = branch or owner
    task_text = item.get("name", f"slice-{args.id}")
    if goal_line:
        task_text += f" (goal: {goal_line})"

    lines = [
        f"@{owner} — Slice #{args.id}: {item.get('name', '')}",
        f"TASK: {task_text}",
        f"FILES: {', '.join(files)} (ONLY these; do not edit outside this list)",
        f"BAR: {bar}",
        f"WORKSPACE: {ws_text} (no git; flat — no nested helpers)",
        f"DEPENDS_ON: {deps_text} | PARALLEL: {'yes' if parallel else 'no'}",
        "FILTER: Run BAR (and kem-verify control if mutating logic) in your isolated worktree before reporting. Do NOT wake @verifier on red.",
        f'REPORT: apiv board post --slug {slug} --from {owner} --text "@verifier [done] S{args.id} green (bar + control) ref={ref_hint} log=.apiv/{slug}/logs/s{args.id}.log" then wait (3-round cap; no git).',
        f"PLAN: .apiv/{slug}/plan.md",
    ]
    full_text = "\n".join(lines)
    truncated = False
    if len(full_text) > args.max_chars:
        marker = "\n...[truncated]"
        cut = max(0, args.max_chars - len(marker))
        full_text = (full_text[:cut] + marker) if args.max_chars > len(marker) else full_text[: args.max_chars]
        truncated = True

    payload = {
        "ok": True,
        "slug": slug,
        "id": args.id,
        "owner": owner,
        "files": files,
        "bar": bar,
        "parallel": parallel,
        "dependsOn": depends_on,
        "worktree": worktree or None,
        "branch": branch or None,
        "truncated": truncated,
        "text": full_text,
    }
    emit(args, payload, full_text)
    return EXIT_OK


def _board_path_for(repo: Path, explicit_slug: str | None) -> tuple[str, Path, dict[str, Any] | None]:
    slug = resolve_slug(repo, explicit_slug)
    run_dir = run_dir_for(repo, slug)
    state: dict[str, Any] | None = None
    state_path = run_dir / "state.json"
    if state_path.is_file() and not state_path.is_symlink():
        try:
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state = loaded
        except (OSError, json.JSONDecodeError):
            state = None
    return slug, run_dir / "board.jsonl", state


def cmd_board_init(args: argparse.Namespace, repo: Path) -> int:
    _, board_path, _ = _board_path_for(repo, args.slug)
    try:
        res = board.init_board(board_path)
    except board.BoardError as exc:
        raise ApivError(exc.message, exit_code=exc.exit_code, payload=exc.payload) from exc
    emit(args, res, f"initialized board at {res['path']} (head={res['head']})")
    return EXIT_OK


def cmd_board_post(args: argparse.Namespace, repo: Path) -> int:
    _, board_path, _ = _board_path_for(repo, args.slug)
    try:
        record = board.append_message(board_path, args.sender, args.text)
    except board.BoardError as exc:
        raise ApivError(exc.message, exit_code=exc.exit_code, payload=exc.payload) from exc
    emit(args, record, f"#{record['seq']} @{record['agent']}: {record['text']}")
    return EXIT_OK


def cmd_board_done(args: argparse.Namespace, repo: Path) -> int:
    _, board_path, _ = _board_path_for(repo, args.slug)
    summary = (args.summary or "").strip()
    text = f"[done] {summary}" if summary else "[done]"
    try:
        record = board.append_message(board_path, args.sender, text, force_done=True)
    except board.BoardError as exc:
        raise ApivError(exc.message, exit_code=exc.exit_code, payload=exc.payload) from exc
    emit(args, record, f"#{record['seq']} @{record['agent']}: {record['text']}")
    return EXIT_OK


def _require_board(board_path: Path) -> None:
    if not board_path.is_symlink() and not board_path.is_file():
        raise ApivError(
            f"board file not found: {board_path} (run 'apiv board init')",
            exit_code=EXIT_USAGE,
        )


def cmd_board_read(args: argparse.Namespace, repo: Path) -> int:
    _, board_path, _ = _board_path_for(repo, args.slug)
    _require_board(board_path)
    try:
        result = board.read_board(
            board_path,
            since=args.since,
            limit=args.limit,
            mentions=args.mentions,
            max_chars=args.max_chars,
            show_all=args.all,
        )
    except board.BoardError as exc:
        raise ApivError(exc.message, exit_code=exc.exit_code, payload=exc.payload) from exc
    emit(args, result, board.format_read_text(result))
    return EXIT_OK


def cmd_board_status(args: argparse.Namespace, repo: Path) -> int:
    _, board_path, _ = _board_path_for(repo, args.slug)
    _require_board(board_path)
    try:
        result = board.board_status(board_path)
    except board.BoardError as exc:
        raise ApivError(exc.message, exit_code=exc.exit_code, payload=exc.payload) from exc
    emit(args, result, board.format_status_text(result))
    return EXIT_OK


def cmd_board_stall(args: argparse.Namespace, repo: Path) -> int:
    _, board_path, state = _board_path_for(repo, args.slug)
    _require_board(board_path)
    try:
        result = board.detect_stall(board_path, state)
    except board.BoardError as exc:
        raise ApivError(exc.message, exit_code=exc.exit_code, payload=exc.payload) from exc
    emit(args, result, board.format_stall_text(result))
    return EXIT_GATE if result["stalled"] else EXIT_OK


def cmd_check(args: argparse.Namespace, repo: Path) -> int:
    if args.plan_path:
        target = Path(args.plan_path)
        if not target.is_absolute() and not target.exists():
            candidate = repo / args.plan_path
            if candidate.exists():
                target = candidate
    else:
        slug = resolve_slug(repo, args.slug)
        run_dir = run_dir_for(repo, slug)
        target = _resolve_plan_file(repo, run_dir, slug)

    if not target.is_file():
        raise ApivError(f"plan file not found: {target}", exit_code=EXIT_USAGE)

    mode = "enforce" if args.enforce else "observe"
    result = plan_check.check_plan_file(target, strict=args.strict)
    payload = {"mode": mode, "ok": result["ok"] or mode == "observe", "files": [result]}
    lines = plan_check.format_findings_text(result, mode)

    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2))
        if mode == "observe" and not result["ok"]:
            print(f"OBSERVE: would block {len(result['findings'])} finding(s)", file=sys.stderr)
    else:
        for line in lines:
            print(line)

    if mode == "enforce" and not result["ok"]:
        return EXIT_GATE
    return EXIT_OK


def cmd_close(args: argparse.Namespace, repo: Path) -> int:
    slug = resolve_slug(repo, args.slug)
    run_dir, state = load_state(repo, slug)

    verify_details: dict[str, Any] = {}
    if not args.force:
        ok, reason, verify_details = check_close_gate(repo, run_dir)
        if not ok:
            raise ApivError(
                f"close blocked: {reason}",
                exit_code=EXIT_GATE,
                payload={"ok": False, "slug": slug, "error": reason, "details": verify_details},
            )

    live = surviving_processes(state)
    git_info = git_tree_state(repo)
    state["phase"] = "close"
    if git_info["inGit"]:
        state["treeSha"] = git_info["treeSha"]
    state["next"] = "closed"
    save_state(run_dir, state)

    cleared_active = False
    pointer = active_pointer_path(repo)
    if pointer.is_file() and not pointer.is_symlink():
        if pointer.read_text(encoding="utf-8").strip() == slug:
            pointer.unlink()
            cleared_active = True

    lines = [f"closed {slug}"]
    if args.force:
        lines.append("warning: closed with --force (verify.json gate skipped)")
    if live:
        pids_str = ", ".join(str(p["pid"]) for p in live)
        lines.append(f"surviving background pids ({len(live)}): {pids_str}")
    if cleared_active:
        lines.append("cleared .apiv/active")

    payload = {
        "ok": True,
        "slug": slug,
        "phase": "close",
        "forced": bool(args.force),
        "clearedActive": cleared_active,
        "survivingPids": live,
        "treeSha": state.get("treeSha"),
        "verify": verify_details,
    }
    emit(args, payload, "\n".join(lines))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=argparse.SUPPRESS, metavar="PATH", help="Repository root (default: .).")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Emit structured JSON.")

    parser = argparse.ArgumentParser(
        prog="apiv",
        parents=[common],
        description="Harness-agnostic APIV loop state machine and plan gate.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", parents=[common], help="Initialize .apiv/<slug>/ run directory.")
    p_init.add_argument("slug")
    p_init.add_argument("--goal", default="")
    p_init.add_argument("--not-building", default="")
    p_init.add_argument("--metric", default="")
    p_init.add_argument("--activate", action="store_true")
    p_init.set_defaults(func=cmd_init)

    p_active = sub.add_parser("active", parents=[common], help="Get, set, or clear .apiv/active.")
    p_active.add_argument("slug", nargs="?")
    p_active.add_argument("--clear", action="store_true")
    p_active.set_defaults(func=cmd_active)

    p_status = sub.add_parser("status", parents=[common], help="Show concise status for a run.")
    p_status.add_argument("--slug", default=None)
    p_status.set_defaults(func=cmd_status)

    p_phase = sub.add_parser("phase", parents=[common], help="Transition run phase with gates.")
    p_phase.add_argument("target", choices=VALID_PHASES)
    p_phase.add_argument("--slug", default=None)
    p_phase.add_argument("--force", action="store_true")
    p_phase.set_defaults(func=cmd_phase)

    p_slice = sub.add_parser("slice", parents=[common], help="Manage slices: add, start, done, fail.")
    slice_sub = p_slice.add_subparsers(dest="slice_cmd", required=True)
    for name, fn, help_text in (
        ("add", cmd_slice_add, "Add a slice."),
        ("start", cmd_slice_start, "Mark a slice in_progress."),
        ("done", cmd_slice_done, "Mark a slice done and clear matching openFailure."),
        ("fail", cmd_slice_fail, "Record a slice failure and enforce 3-round cap."),
    ):
        sp = slice_sub.add_parser(name, parents=[common], help=help_text)
        sp.add_argument("--id", type=int, default=None)
        sp.add_argument("--name", default=None)
        sp.add_argument("--files", default=None)
        sp.add_argument("--bar", default=None)
        sp.add_argument("--log", default=None)
        sp.add_argument("--summary", default=None)
        sp.add_argument("--parallel", choices=("yes", "no"), default=None)
        sp.add_argument("--depends-on", dest="depends_on", default=None)
        sp.add_argument("--owner", default=None)
        sp.add_argument("--worktree", default=None)
        sp.add_argument("--branch", default=None)
        sp.add_argument("--slug", default=None)
        sp.set_defaults(func=fn)

    p_pid = sub.add_parser("pid", parents=[common], help="Track background PIDs: add, list, prune.")
    pid_sub = p_pid.add_subparsers(dest="pid_cmd", required=True)

    sp_pid_add = pid_sub.add_parser("add", parents=[common], help="Track a background PID.")
    sp_pid_add.add_argument("--pid", type=int, required=True)
    sp_pid_add.add_argument("--cmd", required=True)
    sp_pid_add.add_argument("--log", default=None)
    sp_pid_add.add_argument("--slug", default=None)
    sp_pid_add.set_defaults(func=cmd_pid_add)

    sp_pid_list = pid_sub.add_parser("list", parents=[common], help="List tracked PIDs with liveness.")
    sp_pid_list.add_argument("--slug", default=None)
    sp_pid_list.set_defaults(func=cmd_pid_list)

    sp_pid_prune = pid_sub.add_parser("prune", parents=[common], help="Remove dead PIDs.")
    sp_pid_prune.add_argument("--slug", default=None)
    sp_pid_prune.set_defaults(func=cmd_pid_prune)

    p_project = sub.add_parser("project", parents=[common], help="Emit capped state projection.")
    p_project.add_argument("--slug", default=None)
    p_project.add_argument("--max-chars", type=int, default=1600)
    p_project.set_defaults(func=cmd_project)

    p_brief = sub.add_parser("brief", parents=[common], help="Generate strict public worker brief for a slice.")
    p_brief.add_argument("--id", type=int, required=True)
    p_brief.add_argument("--max-chars", type=int, default=2400)
    p_brief.add_argument("--slug", default=None)
    p_brief.set_defaults(func=cmd_brief)

    p_board = sub.add_parser("board", parents=[common], help="Shared board (.apiv/<slug>/board.jsonl): init, post, read, status, stall, done.")
    board_sub = p_board.add_subparsers(dest="board_cmd", required=True)

    sp_b_init = board_sub.add_parser("init", parents=[common], help="Create board.jsonl idempotently.")
    sp_b_init.add_argument("--slug", default=None)
    sp_b_init.set_defaults(func=cmd_board_init)

    sp_b_post = board_sub.add_parser("post", parents=[common], help="Append a message with @mentions and monotonic #seq.")
    sp_b_post.add_argument("--from", dest="sender", required=True)
    sp_b_post.add_argument("--text", required=True)
    sp_b_post.add_argument("--slug", default=None)
    sp_b_post.set_defaults(func=cmd_board_post)

    sp_b_done = board_sub.add_parser("done", parents=[common], help="Append a [done] message (default sender: coordinator).")
    sp_b_done.add_argument("--from", dest="sender", default="coordinator")
    sp_b_done.add_argument("--summary", default="")
    sp_b_done.add_argument("--slug", default=None)
    sp_b_done.set_defaults(func=cmd_board_done)

    sp_b_read = board_sub.add_parser("read", parents=[common], help="Read bounded board entries (exit 2 if missing).")
    sp_b_read.add_argument("--since", type=int, default=0)
    sp_b_read.add_argument("--limit", type=int, default=board.DEFAULT_READ_LIMIT)
    sp_b_read.add_argument("--mentions", default=None)
    sp_b_read.add_argument("--max-chars", type=int, default=board.DEFAULT_MAX_CHARS)
    sp_b_read.add_argument("--all", action="store_true")
    sp_b_read.add_argument("--slug", default=None)
    sp_b_read.set_defaults(func=cmd_board_read)

    sp_b_status = board_sub.add_parser("status", parents=[common], help="Show head, agent states, and unanswered @mention counts.")
    sp_b_status.add_argument("--slug", default=None)
    sp_b_status.set_defaults(func=cmd_board_status)

    sp_b_stall = board_sub.add_parser("stall", parents=[common], help="Deterministic stall check (0 healthy/dormant, 1 stalled, 2 missing).")
    sp_b_stall.add_argument("--slug", default=None)
    sp_b_stall.set_defaults(func=cmd_board_stall)

    p_check = sub.add_parser("check", parents=[common], help="Check plan.md via plan_check.")
    p_check.add_argument("plan_path", nargs="?", metavar="plan.md")
    p_check.add_argument("--enforce", action="store_true")
    p_check.add_argument("--strict", action="store_true")
    p_check.add_argument("--slug", default=None)
    p_check.set_defaults(func=cmd_check)

    p_close = sub.add_parser("close", parents=[common], help="Verify verify.json, report live PIDs, close run.")
    p_close.add_argument("--slug", default=None)
    p_close.add_argument("--force", action="store_true")
    p_close.set_defaults(func=cmd_close)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "repo"):
        args.repo = "."
    if not hasattr(args, "json"):
        args.json = False
    repo = Path(args.repo).resolve()

    try:
        return args.func(args, repo)
    except ApivError as exc:
        if args.json:
            payload = exc.payload if exc.payload is not None else {"ok": False, "error": exc.message}
            print(json.dumps(payload, indent=2))
        else:
            print(f"ERROR: {exc.message}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
