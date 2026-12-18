#!/usr/bin/env python3
"""Sub-second concurrent verification, process-group bounded execution, and /tmp snapshot mutations."""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

COMMENT_PREFIXES = ("#", "//", "/*", "*", "--", ";", "<!--")
FLIP = {
    "==": "!=",
    "!=": "==",
    "<=": ">",
    ">=": "<",
    "<": ">=",
    ">": "<=",
    "&&": "||",
    "||": "&&",
}
CMP_RE = re.compile(r"==|!=|<=|>=|&&|\|\||<|>")
AND_RE = re.compile(r"\band\b")
DELETE_KEYWORDS = ("raise", "return", "throw")
IGNORE_PATTERNS = shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", ".apiv")


def _tail_text(path: Path, max_chars: int = 1200) -> str:
    try:
        data = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if len(data) <= max_chars:
        return data
    return data[-max_chars:]


def _kill_pg(pid: int, sig: int) -> None:
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass


def run_bounded(
    cmd: str,
    cwd: Path,
    timeout_s: float,
    log_path: Path,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Execute cmd in its own session/process-group, capture all output to log_path, and kill tree on timeout."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    merged_env = os.environ.copy()
    merged_env["PYTHONDONTWRITEBYTECODE"] = "1"
    if env:
        merged_env.update(env)

    t0 = time.monotonic()
    timed_out = False
    exit_code = 1

    with open(log_path, "w", encoding="utf-8", errors="replace") as log_f:
        proc = subprocess.Popen(
            cmd,
            shell=True,
            cwd=str(cwd),
            stdout=log_f,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=merged_env,
        )
        try:
            exit_code = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_pg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                _kill_pg(proc.pid, signal.SIGKILL)
                proc.wait()
            exit_code = 124

    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
    return {
        "ok": (not timed_out) and (exit_code == 0),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "elapsed_ms": elapsed_ms,
        "log_path": str(log_path),
        "tail": _tail_text(log_path),
    }


def snapshot_to_tmpfs(repo_root: Path, dest_dir: Path) -> Path:
    """Copy the current integrated working tree (including uncommitted edits and new files) to /tmp."""
    shutil.copytree(repo_root, dest_dir, symlinks=True, ignore=IGNORE_PATTERNS)
    return dest_dir


def _normalize_rel(p: str) -> str:
    clean = p.strip()
    while clean.startswith("./"):
        clean = clean[2:]
    return clean


def _is_apiv_meta(path_str: str) -> bool:
    return path_str == ".apiv" or path_str.startswith(".apiv/")


def check_scope_drift(repo_root: Path, allowed_files: list[str], base_ref: str = "HEAD") -> dict[str, Any]:
    """Verify git working tree and diff against base_ref touched only declared allowed_files."""
    changed: set[str] = set()
    st = subprocess.run(
        ["git", "-C", str(repo_root), "status", "--porcelain=v1", "-z", "-uall"],
        capture_output=True,
        check=True,
    )
    tokens = st.stdout.decode("utf-8", errors="replace").split("\x00")
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if not entry or len(entry) < 4:
            continue
        code = entry[:2]
        path = _normalize_rel(entry[3:])
        if path and not _is_apiv_meta(path):
            changed.add(path)
        if ("R" in code or "C" in code) and i < len(tokens):
            orig = _normalize_rel(tokens[i])
            i += 1
            if orig and not _is_apiv_meta(orig):
                changed.add(orig)

    if base_ref and base_ref != "HEAD":
        df = subprocess.run(
            ["git", "-C", str(repo_root), "diff", "--name-only", "-z", base_ref],
            capture_output=True,
            check=True,
        )
        for tok in df.stdout.decode("utf-8", errors="replace").split("\x00"):
            p = _normalize_rel(tok)
            if p and not _is_apiv_meta(p):
                changed.add(p)

    allowed_set = {_normalize_rel(f) for f in allowed_files if f and f.lower() not in {"none", "n/a"}}
    drift = sorted(changed - allowed_set)
    return {
        "ok": len(drift) == 0,
        "changed": sorted(changed),
        "allowed": sorted(allowed_set),
        "drift": drift,
    }


def generate_auto_mutants(path: Path, limit: int = 4) -> list[dict[str, Any]]:
    """Generate targeted one-line breaking mutants (comparisons, booleans, early returns) skipping comments."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    out: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith(COMMENT_PREFIXES):
            continue
        for m in CMP_RE.finditer(line):
            op = m.group()
            if op == ">" and m.start() and line[m.start() - 1] == "-":
                continue
            mut = line[: m.start()] + FLIP[op] + line[m.end() :]
            if mut != line and (idx, mut) not in seen:
                seen.add((idx, mut))
                out.append({"line": idx, "find": line, "replace": mut, "desc": f"{op} -> {FLIP[op]}"})
        for m in AND_RE.finditer(line):
            mut = line[: m.start()] + "or" + line[m.end() :]
            if mut != line and (idx, mut) not in seen:
                seen.add((idx, mut))
                out.append({"line": idx, "find": line, "replace": mut, "desc": "and -> or"})
        word = stripped.split()[0]
        if word in DELETE_KEYWORDS and (idx, "") not in seen:
            seen.add((idx, ""))
            out.append({"line": idx, "find": line, "replace": "", "desc": f"delete {word}"})
        if len(out) >= limit:
            break
    return out[:limit]


def _run_one_mutation(
    idx: int,
    repo_root: Path,
    mut: dict[str, Any],
    timeout_s: float,
    log_dir: Path,
) -> dict[str, Any]:
    rel_path = mut["path"]
    find_str = mut["find"]
    replace_str = mut["replace"]
    test_cmd = mut["test_cmd"]
    desc = mut.get("desc") or f"{rel_path}: {find_str!r} -> {replace_str!r}"

    with tempfile.TemporaryDirectory(prefix=f"apiv-mut-{idx}-", dir="/tmp") as td:
        snap = Path(td) / "snap"
        snapshot_to_tmpfs(repo_root, snap)
        snap_root = snap.resolve()
        target = (snap_root / rel_path).resolve()
        try:
            target.relative_to(snap_root)
        except ValueError:
            return {"idx": idx, "path": rel_path, "desc": desc, "killed": False, "error": "path escapes snapshot"}
        if not target.is_file():
            return {"idx": idx, "path": rel_path, "desc": desc, "killed": False, "error": f"file not found: {rel_path}"}

        line_no = mut.get("line")
        if isinstance(line_no, int):
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            if 1 <= line_no <= len(lines) and lines[line_no - 1] == find_str:
                lines[line_no - 1] = replace_str
                target.write_text("".join(lines), encoding="utf-8")
            else:
                return {"idx": idx, "path": rel_path, "desc": desc, "killed": False, "error": "line target not found"}
        else:
            raw = target.read_text(encoding="utf-8", errors="replace")
            if find_str not in raw:
                return {"idx": idx, "path": rel_path, "desc": desc, "killed": False, "error": "target text not found"}
            target.write_text(raw.replace(find_str, replace_str, 1), encoding="utf-8")

        res = run_bounded(test_cmd, snap_root, timeout_s, log_dir / f"mut-{idx}.log")
        if res["timed_out"]:
            return {
                "idx": idx,
                "path": rel_path,
                "desc": desc,
                "killed": False,
                "error": f"mutation test timed out after {timeout_s}s",
                "elapsed_ms": res["elapsed_ms"],
                "log_path": res["log_path"],
            }
        return {
            "idx": idx,
            "path": rel_path,
            "desc": desc,
            "killed": res["exit_code"] != 0,
            "exit_code": res["exit_code"],
            "elapsed_ms": res["elapsed_ms"],
            "log_path": res["log_path"],
            "error": None,
        }


def run_mutations_concurrent(
    repo_root: Path,
    mutations: list[dict[str, Any]],
    max_workers: int = 4,
    timeout_s: float = 60.0,
    log_dir: Path | None = None,
) -> dict[str, Any]:
    """Run all configured breaking mutations in parallel /tmp snapshots; fail closed on 0 mutations or survivors."""
    if not mutations:
        return {
            "ok": False,
            "error": "zero mutations configured",
            "total": 0,
            "killed": 0,
            "survived": 0,
            "errors": 0,
            "elapsed_ms": 0.0,
            "results": [],
        }

    resolved_logs = log_dir or Path(tempfile.mkdtemp(prefix="apiv-mut-logs-", dir="/tmp"))
    resolved_logs.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()

    workers = max(1, min(max_workers, len(mutations)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [
            pool.submit(_run_one_mutation, i, repo_root, mut, timeout_s, resolved_logs)
            for i, mut in enumerate(mutations)
        ]
        results = [f.result() for f in futs]

    killed = sum(1 for r in results if r["killed"] and not r.get("error"))
    errors = sum(1 for r in results if r.get("error"))
    survived = sum(1 for r in results if not r["killed"] and not r.get("error"))
    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
    return {
        "ok": survived == 0 and errors == 0 and killed == len(mutations),
        "total": len(mutations),
        "killed": killed,
        "survived": survived,
        "errors": errors,
        "elapsed_ms": elapsed_ms,
        "results": results,
    }


def verify_checkpoint(
    repo_root: Path,
    cp_num: int,
    allowed_files: list[str],
    check_cmd: str,
    smoke_cmd: str | None = None,
    smoke_timeout_s: float = 60.0,
    mutations: list[dict[str, Any]] | None = None,
    metric_cmd: str | None = None,
    skip_scope: bool = False,
    log_dir: Path | None = None,
    max_workers: int = 4,
    scope_mode: str = "git",
) -> dict[str, Any]:
    """Run scope, checkpoint check, bounded real smoke, /tmp mutations, and metric concurrently."""
    resolved_logs = log_dir or Path(tempfile.mkdtemp(prefix=f"apiv-cp{cp_num}-verify-", dir="/tmp"))
    resolved_logs.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()

    futures: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=max(4, max_workers)) as pool:
        if not skip_scope and scope_mode != "skip":
            futures["scope"] = pool.submit(check_scope_drift, repo_root, allowed_files)
        if check_cmd:
            futures["check"] = pool.submit(
                run_bounded, check_cmd, repo_root, smoke_timeout_s, resolved_logs / f"cp{cp_num}-check.log"
            )
        if smoke_cmd:
            futures["smoke"] = pool.submit(
                run_bounded, smoke_cmd, repo_root, smoke_timeout_s, resolved_logs / f"cp{cp_num}-smoke.log"
            )
        if mutations is not None:
            futures["mutations"] = pool.submit(
                run_mutations_concurrent,
                repo_root,
                mutations,
                max_workers,
                smoke_timeout_s,
                resolved_logs / f"cp{cp_num}-muts",
            )
        if metric_cmd:
            futures["metric"] = pool.submit(
                run_bounded, metric_cmd, repo_root, smoke_timeout_s, resolved_logs / f"cp{cp_num}-metric.log"
            )

        out: dict[str, Any] = {k: fut.result() for k, fut in futures.items()}

    if scope_mode == "skip":
        out["scope"] = {"ok": True, "skipped": "snapshot-no-git", "drift": []}

    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
    all_ok = all(part.get("ok", False) for part in out.values())
    return {
        "checkpoint": cp_num,
        "ok": all_ok,
        "elapsed_ms": elapsed_ms,
        "log_dir": str(resolved_logs),
        **out,
    }
