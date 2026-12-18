#!/usr/bin/env python3
"""Zero-dependency Markdown plan parser, DAG validator, Turn-0 packer, and Progress updater."""

from __future__ import annotations

import os
import re
import tempfile
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FENCE_RE = re.compile(r"^([ \t]*)(`{3,}|~{3,})")
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
CHECKPOINT_HDR_RE = re.compile(r"^###\s+Checkpoint\s+(\d+)\b(.*)$", re.IGNORECASE)
TASK_HDR_RE = re.compile(r"^-\s+\*\*Task\s+([A-Za-z0-9._-]+)\*\*(.*)$")
DEPENDS_RE = re.compile(r"depends_on\s*:\s*\[([^\]]*)\]", re.IGNORECASE)
WAITS_ON_RE = re.compile(r"\bwaits\s+on\s+([A-Za-z0-9.,_+\s-]+?)(?:[:;)]|$)", re.IGNORECASE)
FIELD_BULLET_RE = re.compile(
    r"^\s+-\s+(?:\*\*)?(TASK|FILES|COPY FROM|PITFALLS|BAR|MODEL|TIER|REPORT|SIGNED)(?::)?(?:\*\*)?:?\s*(.*)$",
    re.IGNORECASE,
)
TOP_BULLET_RE = re.compile(r"^-\s+(?:\*\*([^*]+?)(?::)?\*\*|([^:]+?)):?\s*(.*)$")
CP_SUMMARY_RE = re.compile(r"^-\s+(?:\*\*)?Checkpoint\s+(\d+)(?::)?(?:\*\*)?:?\s*(.*)$", re.IGNORECASE)
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
REF_WITH_RANGE_RE = re.compile(r"^([^\s:][^:]*?):(\d+)(?:-(\d+))?$")
PROOF_SPLIT_RE = re.compile(r"^\s*`?([^`]+?)`?\s*::\s*(.+?)\s*->\s*(.+?)\s*$")


@dataclass
class Task:
    id: str
    checkpoint: int
    depends_on: list[str] = field(default_factory=list)
    task: str = ""
    files: list[str] = field(default_factory=list)
    copy_from: str = ""
    pitfalls: str = ""
    bar: str = ""
    model_tier: str | None = None
    has_files_line: bool = False
    raw_file_tokens: list[str] = field(default_factory=list)


@dataclass
class Checkpoint:
    num: int
    title: str
    check_cmd: str = ""
    smoke_cmd: str | None = None
    commit_msg: str | None = None
    has_check_label: bool = False
    has_smoke_label: bool = False
    has_commit_label: bool = False
    tasks: list[Task] = field(default_factory=list)


@dataclass
class MutationSpec:
    ac: str
    path: str
    find: str
    replace: str
    test_cmd: str


@dataclass
class Plan:
    slug: str
    status: str
    alignment: dict[str, str]
    run_shape: dict[str, str]
    read_first: list[dict[str, Any]]
    checkpoints: list[Checkpoint]
    mutations: list[MutationSpec]
    next_checkpoint: str | None
    completed_cps: list[int]
    serialized_checkpoint_rule: bool = False


def strip_fences_and_comments(text: str) -> str:
    """Remove HTML comments and fenced code blocks while preserving line offsets outside fences."""
    cleaned = COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    out: list[str] = []
    fence_char: str | None = None
    fence_len = 0
    for line in cleaned.splitlines(keepends=True):
        m = FENCE_RE.match(line)
        if fence_char is None:
            if m:
                fence = m.group(2)
                fence_char = fence[0]
                fence_len = len(fence)
                out.append("\n" if line.endswith("\n") else "")
            else:
                out.append(line)
        else:
            if m and m.group(2)[0] == fence_char and len(m.group(2)) >= fence_len:
                fence_char = None
                fence_len = 0
            out.append("\n" if line.endswith("\n") else "")
    return "".join(out)


def _split_sections(stripped: str) -> tuple[str, list[tuple[str, str]]]:
    preamble: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    current_name: str | None = None
    current_lines: list[str] = []
    for line in stripped.splitlines():
        if line.startswith("## "):
            if current_name is not None:
                sections.append((current_name, current_lines))
            current_name = line[3:].strip()
            current_lines = []
        elif current_name is None:
            preamble.append(line)
        else:
            current_lines.append(line)
    if current_name is not None:
        sections.append((current_name, current_lines))
    return "\n".join(preamble), [(name, "\n".join(lines)) for name, lines in sections]


def _find_section(sections: list[tuple[str, str]], *needles: str) -> str:
    for name, body in sections:
        low = name.lower()
        if any(n in low for n in needles):
            return body
    return ""


def _parse_kv_bullets(section_text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in section_text.splitlines():
        s = line.strip()
        if not s.startswith("- "):
            continue
        m = TOP_BULLET_RE.match(s)
        if not m:
            continue
        raw_key = (m.group(1) or m.group(2) or "").strip().rstrip(":").strip()
        val = (m.group(3) or "").strip()
        if not raw_key:
            continue
        base_key = raw_key.split("(", 1)[0].strip().lower()
        key_norm = re.sub(r"[^a-z0-9]+", "_", base_key).strip("_")
        result[base_key] = val
        if key_norm:
            result[key_norm] = val
    return result


def normalize_file_token(tok: str) -> tuple[str | None, str | None]:
    """Validate and normalize one FILES path token; return (clean_path, error)."""
    s = tok.strip().strip("`").strip()
    if not s or s.lower() in {"none", "n/a"}:
        return None, None
    if any(ch.isspace() for ch in s):
        return None, f"whitespace in path token: {tok!r}"
    if s.startswith("/") or s.startswith("~"):
        return None, f"non-relative path token: {tok!r}"
    if "..." in s or "*" in s or "?" in s:
        return None, f"wildcard or ellipsis forbidden in FILES: {tok!r}"
    parts = [p for p in s.split("/") if p != "."]
    if not parts or any(p == "" or p == ".." for p in parts):
        return None, f"invalid path segment in FILES: {tok!r}"
    return "/".join(parts), None


def _parse_files_value(raw: str) -> tuple[list[str], list[str]]:
    clean: list[str] = []
    raw_tokens: list[str] = []
    for part in raw.split(","):
        tok = part.strip().strip("`").strip()
        if not tok or tok.lower() in {"none", "n/a"}:
            continue
        raw_tokens.append(tok)
        norm, _ = normalize_file_token(tok)
        if norm is not None:
            clean.append(norm)
    return clean, raw_tokens


def _parse_ref_token(tok: str) -> dict[str, Any] | None:
    s = tok.strip()
    if not s or "://" in s or s.startswith(("http:", "https:")):
        return None
    if " " in s or s.startswith("-"):
        return None
    m = REF_WITH_RANGE_RE.match(s)
    if m:
        path = m.group(1)
        start = int(m.group(2))
        end = int(m.group(3)) if m.group(3) else start
        return {"raw": s, "path": path, "start": start, "end": end}
    if "/" in s or "." in Path(s).name:
        return {"raw": s, "path": s, "start": None, "end": None}
    return None


def _parse_read_first(text: str) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    seen: set[tuple[str, int | None, int | None]] = set()
    for line in text.splitlines():
        if not line.lstrip().startswith("-"):
            continue
        for tok in BACKTICK_RE.findall(line):
            parsed = _parse_ref_token(tok)
            if not parsed:
                continue
            key = (parsed["path"], parsed["start"], parsed["end"])
            if key not in seen:
                seen.add(key)
                refs.append(parsed)
    return refs


def _extract_backtick_cmd(segment: str) -> str:
    cmds = BACKTICK_RE.findall(segment)
    for cmd in cmds:
        return cmd.strip()
    return segment.strip().strip("`").strip()


def _parse_checkpoint_summaries(text: str) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for line in text.splitlines():
        m = CP_SUMMARY_RE.match(line.strip())
        if not m:
            continue
        cp_num = int(m.group(1))
        rest = m.group(2)
        check_cmd = ""
        smoke_cmd: str | None = None
        commit_msg: str | None = None
        has_check_label = False
        has_smoke_label = False
        has_commit_label = False
        for label, key in (("Check", "check"), ("Smoke", "smoke"), ("Commit", "commit")):
            lm = re.search(rf"\b{label}\s*:\s*([^·\n]+)", rest, re.IGNORECASE)
            if not lm:
                continue
            segment = lm.group(1)
            val = ""
            if BACKTICK_RE.search(segment):
                val = _extract_backtick_cmd(segment)
                if val.startswith("<") and val.endswith(">"):
                    val = ""
            if key == "check":
                has_check_label = True
                check_cmd = val
            elif key == "smoke":
                has_smoke_label = True
                if val:
                    smoke_cmd = val
            else:
                has_commit_label = True
                if val:
                    commit_msg = val
        out[cp_num] = {
            "check_cmd": check_cmd,
            "smoke_cmd": smoke_cmd,
            "commit_msg": commit_msg,
            "has_check_label": has_check_label,
            "has_smoke_label": has_smoke_label,
            "has_commit_label": has_commit_label,
        }
    serialized_rule = "one checkpoint at a time" in text.lower()
    return {"items": out, "serialized_rule": serialized_rule}  # type: ignore[return-value]


def _unquote_tick(s: str) -> str:
    t = s.strip()
    if len(t) >= 2 and t[0] == "`" and t[-1] == "`":
        return t[1:-1]
    return t


def _parse_mutations(text: str) -> list[MutationSpec]:
    specs: list[MutationSpec] = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 3:
            continue
        if cells[0].lower() in {"ac", "---"} or set(cells[0]) <= {"-", ":"}:
            continue
        m = PROOF_SPLIT_RE.match(cells[2])
        if not m:
            continue
        path = m.group(1).strip().strip("`").strip()
        find_str = _unquote_tick(m.group(2))
        replace_str = _unquote_tick(m.group(3))
        if not path or not find_str:
            continue
        col2 = cells[1]
        cmd_candidates = BACKTICK_RE.findall(col2)
        test_cmd = ""
        for cand in reversed(cmd_candidates):
            if " " in cand or "/" in cand or ".py" in cand or ".ts" in cand or ".js" in cand:
                test_cmd = cand.strip()
                break
        if not test_cmd and cmd_candidates:
            test_cmd = cmd_candidates[-1].strip()
        if not test_cmd:
            test_cmd = col2.strip()
        specs.append(MutationSpec(ac=cells[0], path=path, find=find_str, replace=replace_str, test_cmd=test_cmd))
    return specs


def _parse_tasks(text: str) -> dict[int, Checkpoint]:
    checkpoints: dict[int, Checkpoint] = {}
    cur_cp: Checkpoint | None = None
    cur_task: Task | None = None
    active_field: str | None = None

    def flush_task() -> None:
        nonlocal cur_task, active_field
        if cur_task is not None and cur_cp is not None:
            cur_task.task = cur_task.task.strip()
            cur_task.copy_from = cur_task.copy_from.strip()
            cur_task.pitfalls = cur_task.pitfalls.strip()
            cur_task.bar = _extract_backtick_cmd(cur_task.bar) if cur_task.bar else ""
            cur_cp.tasks.append(cur_task)
        cur_task = None
        active_field = None

    for line in text.splitlines():
        s = line.strip()
        cp_m = CHECKPOINT_HDR_RE.match(s)
        if cp_m:
            flush_task()
            cp_num = int(cp_m.group(1))
            raw_title = cp_m.group(2).strip().lstrip("—-").strip()
            checkpoints[cp_num] = Checkpoint(num=cp_num, title=raw_title)
            cur_cp = checkpoints[cp_num]
            continue

        task_m = TASK_HDR_RE.match(s)
        if task_m and cur_cp is not None:
            flush_task()
            tid = task_m.group(1).strip()
            rest = task_m.group(2)
            deps: list[str] = []
            dep_m = DEPENDS_RE.search(rest)
            if dep_m:
                raw_deps = dep_m.group(1).strip()
                if raw_deps:
                    deps = [d.strip().strip("`\"'") for d in raw_deps.split(",") if d.strip().strip("`\"'")]
            elif "serial" in rest.lower():
                wait_m = WAITS_ON_RE.search(rest)
                if wait_m:
                    deps = re.findall(r"\b\d+\.\d+\b", wait_m.group(1))
            cur_task = Task(id=tid, checkpoint=cur_cp.num, depends_on=deps)
            continue

        if cur_task is not None:
            fm = FIELD_BULLET_RE.match(line)
            if fm:
                fname = fm.group(1).upper()
                fval = fm.group(2).strip()
                active_field = fname
                if fname == "TASK":
                    cur_task.task = fval
                elif fname == "FILES":
                    cur_task.has_files_line = True
                    files, raw_toks = _parse_files_value(fval)
                    cur_task.files = files
                    cur_task.raw_file_tokens = raw_toks
                elif fname == "COPY FROM":
                    cur_task.copy_from = fval
                elif fname == "PITFALLS":
                    cur_task.pitfalls = fval
                elif fname == "BAR":
                    cur_task.bar = fval
                elif fname in {"MODEL", "TIER"}:
                    cur_task.model_tier = fval.strip("`") or None
                continue
            if active_field and s and line.startswith("    "):
                cont = s.lstrip("- ").strip() if s.startswith("- ") else s
                if active_field == "TASK":
                    cur_task.task = (cur_task.task + "\n" + cont).strip()
                elif active_field == "COPY FROM":
                    cur_task.copy_from = (cur_task.copy_from + " " + cont).strip()
                elif active_field == "PITFALLS":
                    cur_task.pitfalls = (cur_task.pitfalls + " " + cont).strip()
            else:
                active_field = None

    flush_task()
    return checkpoints


def parse_plan(text: str) -> Plan:
    """Parse a Markdown .apiv/<slug>.md plan file into structured dataclasses."""
    stripped = strip_fences_and_comments(text)
    preamble, sections = _split_sections(stripped)

    meta = _parse_kv_bullets(preamble)
    slug = meta.get("slug", "").strip("`").strip()
    status_raw = meta.get("status", "").strip("`").strip()
    st_m = re.match(r"([A-Z_]+)", status_raw)
    status = st_m.group(1) if st_m else "unknown"

    alignment = _parse_kv_bullets(_find_section(sections, "alignment"))
    run_shape = _parse_kv_bullets(_find_section(sections, "run shape"))
    read_first = _parse_read_first(_find_section(sections, "read first"))
    tasks_text = _find_section(sections, "3. tasks", "tasks")
    cp_map = _parse_tasks(tasks_text)

    cp_summary_info = _parse_checkpoint_summaries(_find_section(sections, "4. checkpoints", "checkpoints"))
    cp_summaries = cp_summary_info["items"]  # type: ignore[index]
    serialized_rule = bool(cp_summary_info["serialized_rule"]) or ("one checkpoint at a time" in tasks_text.lower())

    for num, info in cp_summaries.items():
        if num in cp_map:
            cp_map[num].check_cmd = info["check_cmd"] or ""
            cp_map[num].smoke_cmd = info["smoke_cmd"]
            cp_map[num].commit_msg = info["commit_msg"]
            cp_map[num].has_check_label = bool(info.get("has_check_label"))
            cp_map[num].has_smoke_label = bool(info.get("has_smoke_label"))
            cp_map[num].has_commit_label = bool(info.get("has_commit_label"))
        else:
            cp_map[num] = Checkpoint(
                num=num,
                title=f"Checkpoint {num}",
                check_cmd=info["check_cmd"] or "",
                smoke_cmd=info["smoke_cmd"],
                commit_msg=info["commit_msg"],
                has_check_label=bool(info.get("has_check_label")),
                has_smoke_label=bool(info.get("has_smoke_label")),
                has_commit_label=bool(info.get("has_commit_label")),
            )

    mutations = _parse_mutations(_find_section(sections, "6. proof", "proof"))
    progress_text = _find_section(sections, "progress")
    prog_kv = _parse_kv_bullets(progress_text)
    next_cp = prog_kv.get("next_checkpoint")
    if next_cp:
        next_cp = next_cp.strip("`").strip() or None

    completed_cps: list[int] = []
    for line in progress_text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) >= 5 and cells[0].strip("`").strip():
            cp_tok = re.sub(r"[^0-9]", "", cells[0])
            committed_val = cells[4].strip() if len(cells) > 4 else ""
            if cp_tok and committed_val and committed_val not in {"-", "—", "committed"}:
                completed_cps.append(int(cp_tok))

    checkpoints = [cp_map[k] for k in sorted(cp_map)]
    return Plan(
        slug=slug,
        status=status,
        alignment=alignment,
        run_shape=run_shape,
        read_first=read_first,
        checkpoints=checkpoints,
        mutations=mutations,
        next_checkpoint=next_cp,
        completed_cps=completed_cps,
        serialized_checkpoint_rule=serialized_rule,
    )


def validate_dag(plan: Plan) -> dict[str, Any]:
    """Verify DAG acyclicity, valid depends_on, disjoint concurrent FILES, and genuine parallelism."""
    errors: list[str] = []
    warnings: list[str] = []

    all_tasks: list[Task] = [t for cp in plan.checkpoints for t in cp.tasks]
    by_id: dict[str, Task] = {}
    cp_nums = {cp.num for cp in plan.checkpoints}

    for cp in plan.checkpoints:
        if not cp.check_cmd:
            errors.append(f"checkpoint {cp.num} missing backticked Check: command (engine-parseable plans only)")
        if cp.has_smoke_label and not cp.smoke_cmd:
            errors.append(f"checkpoint {cp.num} Smoke: present but not a backticked command")
        if cp.has_commit_label and not cp.commit_msg:
            errors.append(f"checkpoint {cp.num} Commit: present but not a backticked command")

    for t in all_tasks:
        if t.id in by_id:
            errors.append(f"duplicate task id: {t.id}")
        by_id[t.id] = t
        if not t.has_files_line:
            errors.append(f"task {t.id} missing FILES line")
        for tok in t.raw_file_tokens:
            _, err = normalize_file_token(tok)
            if err:
                errors.append(f"task {t.id}: {err}")

    cp1_tasks = [t.id for cp in plan.checkpoints if cp.num == 1 for t in cp.tasks]

    def expand_deps(task: Task) -> list[str]:
        deps: list[str] = []
        for dep in task.depends_on:
            sm = re.match(r"^CP(\d+)-smoke$", dep, re.IGNORECASE)
            if sm:
                target_cp = int(sm.group(1))
                if target_cp not in cp_nums:
                    errors.append(f"task {task.id} references unknown checkpoint smoke {dep}")
                else:
                    for ct in [x.id for cp in plan.checkpoints if cp.num == target_cp for x in cp.tasks]:
                        if ct != task.id:
                            deps.append(ct)
            elif dep in by_id:
                if dep == task.id:
                    errors.append(f"task {task.id} depends on itself")
                else:
                    deps.append(dep)
            else:
                errors.append(f"task {task.id} references unknown depends_on target: {dep}")
        return deps

    effective_deps: dict[str, list[str]] = {t.id: expand_deps(t) for t in all_tasks}

    indeg = {tid: len(set(deps)) for tid, deps in effective_deps.items()}
    children: dict[str, list[str]] = {tid: [] for tid in by_id}
    for tid, deps in effective_deps.items():
        for d in set(deps):
            children[d].append(tid)

    q = deque([tid for tid, deg in indeg.items() if deg == 0])
    topo: list[str] = []
    while q:
        u = q.popleft()
        topo.append(u)
        for v in children[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)

    if len(topo) != len(by_id):
        cycle_nodes = sorted(tid for tid in by_id if tid not in set(topo))
        errors.append(f"dependency cycle involving tasks: {', '.join(cycle_nodes)}")

    ancestors: dict[str, set[str]] = {tid: set() for tid in topo}
    longest_chain: dict[str, list[str]] = {tid: [] for tid in topo}
    depth_map: dict[str, int] = {tid: 0 for tid in topo}

    for tid in topo:
        deps = [d for d in set(effective_deps[tid]) if d in ancestors]
        anc: set[str] = set(deps)
        best_pred: list[str] = []
        best_d = -1
        for d in deps:
            anc |= ancestors[d]
            if len(longest_chain[d]) > len(best_pred):
                best_pred = longest_chain[d]
            if depth_map[d] > best_d:
                best_d = depth_map[d]
        ancestors[tid] = anc
        longest_chain[tid] = [*best_pred, tid]
        depth_map[tid] = best_d + 1 if deps else 0

    acyclic_tasks = [by_id[tid] for tid in topo]
    for i, a in enumerate(acyclic_tasks):
        a_files = set(a.files)
        if not a_files:
            continue
        for b in acyclic_tasks[i + 1 :]:
            shared = sorted(a_files & set(b.files))
            if not shared:
                continue
            if a.id not in ancestors[b.id] and b.id not in ancestors[a.id]:
                errors.append(f"concurrent file overlap: {a.id} and {b.id} share {', '.join(shared)}")

    level_counts: dict[int, int] = {}
    for d in depth_map.values():
        level_counts[d] = level_counts.get(d, 0) + 1
    max_parallel_width = max(level_counts.values(), default=0)
    if plan.serialized_checkpoint_rule and all_tasks:
        max_parallel_width = 1

    critical_path = max(longest_chain.values(), key=len, default=[])
    ready_at_t0 = [t.id for t in all_tasks if not t.depends_on]

    raw_execution = plan.run_shape.get("execution") or plan.run_shape.get("route", "")
    tick = re.search(r"`([^`]+)`", raw_execution)
    execution_token = (tick.group(1) if tick else raw_execution).strip().lower()
    if not tick:
        execution_token = re.split(r"\s+[—–-]{1,2}\s+|\s*[\(|;,:]\s*", execution_token, maxsplit=1)[0].strip()
    one_session_marked = execution_token in {"one-session", "one session", "lite", "direct"} or "one-session" in execution_token or "one session" in execution_token
    fresh_lead_marked = execution_token in {"fresh-lead", "fresh lead", "standard", "extended"} or "fresh-lead" in execution_token or "fresh lead" in execution_token
    par_match = re.search(r"\d+", plan.run_shape.get("parallelism", ""))
    parallelism_declared = int(par_match.group(0)) if par_match else None
    checkpoint_count = len(plan.checkpoints)
    recommended_route = (
        "one-session" if one_session_marked
        else "fresh-lead" if fresh_lead_marked or max_parallel_width >= 2
        else "one-session"
    )
    if not all_tasks:
        errors.append("no parseable tasks — plan needs a ## 3. Tasks section with ### Checkpoint headings and Task bullets")
    if fresh_lead_marked and max_parallel_width < 2 and len(all_tasks) >= 2:
        warnings.append(
            f"strictly serial DAG (max_parallel_width={max_parallel_width}) — one-session avoids the "
            "fresh-lead overhead unless context exceeds ~half; or pin shared interfaces for real parallel slices"
        )
        recommended_route = "one-session"
    if one_session_marked and parallelism_declared is not None and parallelism_declared > 0:
        warnings.append(
            f"Execution: one-session conflicts with Parallelism: {parallelism_declared} — set "
            f"Execution: fresh-lead (only for substantial ≥~200-line slices) or Parallelism: 0"
        )
        recommended_route = "fresh-lead"
    elif one_session_marked and max_parallel_width >= 2 and (parallelism_declared is None or parallelism_declared <= 0):
        warnings.append(
            f"parallel DAG (max_parallel_width={max_parallel_width}) marked one-session — one session runs "
            "these tasks serially; escalate to fresh-lead + Parallelism only if each slice is substantial "
            "(≥~200 lines, single-file excluded), otherwise keep one-session"
        )
        recommended_route = "one-session"

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "ready_at_t0": ready_at_t0,
        "cp1_tasks": cp1_tasks,
        "critical_path": critical_path,
        "max_parallel_width": max_parallel_width,
        "recommended_route": recommended_route,
        "task_count": len(all_tasks),
        "checkpoint_count": checkpoint_count,
        "check_cmds": [cp.check_cmd or "" for cp in plan.checkpoints],
        "smoke_cmds": [cp.smoke_cmd or "" for cp in plan.checkpoints],
    }


def _read_slice(path: Path, start: int | None, end: int | None) -> str:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        return "(empty file)"
    s = max(1, start or 1)
    e = min(len(lines), end if end is not None else min(len(lines), s + 119))
    if s > e:
        return f"(line {s} beyond EOF {len(lines)})"
    return "\n".join(f"{i:>4d}: {lines[i - 1]}" for i in range(s, e + 1))


def pack_task_brief(
    plan: Plan,
    task_id: str,
    repo_root: Path,
    max_excerpt_bytes: int = 24000,
) -> dict[str, Any]:
    """Bundle exact Read-first / COPY-FROM / owned file slices into a zero-grep Turn-0 4+1 brief."""
    task = next((t for cp in plan.checkpoints for t in cp.tasks if t.id == task_id), None)
    if task is None:
        raise KeyError(f"unknown task id: {task_id}")

    root_resolved = repo_root.resolve()
    refs: list[tuple[str, int | None, int | None]] = []
    seen: set[tuple[str, int | None, int | None]] = set()

    def add_ref(raw_path: str, start: int | None = None, end: int | None = None) -> None:
        key = (raw_path, start, end)
        if key not in seen:
            seen.add(key)
            refs.append(key)

    for r in plan.read_first:
        add_ref(r["path"], r["start"], r["end"])
    for tok in BACKTICK_RE.findall(task.copy_from) + re.findall(r"([A-Za-z0-9_./-]+:\d+(?:-\d+)?)", task.copy_from):
        parsed = _parse_ref_token(tok)
        if parsed:
            add_ref(parsed["path"], parsed["start"], parsed["end"])
    for f in task.files:
        add_ref(f, None, None)

    packed_sections: list[str] = []
    files_packed: list[str] = []
    missing_refs: list[str] = []
    used_bytes = 0
    truncated = 0

    for rel_str, start, end in refs:
        tok_path = Path(rel_str)
        if tok_path.is_absolute():
            candidate = tok_path.resolve()
        else:
            candidate = (root_resolved / tok_path).resolve()
        try:
            rel_safe = candidate.relative_to(root_resolved)
        except ValueError:
            missing_refs.append(f"{rel_str} (blocked: outside repo_root)")
            continue
        if not candidate.is_file():
            missing_refs.append(f"{rel_safe} (not found)")
            continue

        excerpt = _read_slice(candidate, start, end)
        rng = f":{start}-{end}" if start and end else (f":{start}" if start else "")
        block = f"### {rel_safe}{rng}\n```text\n{excerpt}\n```"
        block_bytes = len(block.encode("utf-8"))
        if used_bytes + block_bytes > max_excerpt_bytes and used_bytes > 0:
            truncated += 1
            continue
        if block_bytes > max_excerpt_bytes:
            kept = block.encode("utf-8")[: max_excerpt_bytes - 32].decode("utf-8", errors="ignore")
            block = kept + "\n... (truncated)\n```"
            used_bytes += len(block.encode("utf-8"))
            truncated += 1
        else:
            used_bytes += block_bytes
        packed_sections.append(block)
        files_packed.append(f"{rel_safe}{rng}")

    if truncated:
        packed_sections.append(f"_({truncated} additional excerpt(s) omitted by max_excerpt_bytes={max_excerpt_bytes})_")

    files_line = ", ".join(task.files) if task.files else "none"
    pinned_body = "\n\n".join(packed_sections) if packed_sections else "(no pre-existing local excerpts; create target FILES directly)"
    brief = (
        f"TASK    [{task.id} / Checkpoint {task.checkpoint}] {task.task}\n"
        f"FILES   {files_line}  (edit ONLY these; never weaken tests you are judged by)\n"
        f"BAR     {task.bar or '(run relevant unit test)'}\n"
        f"REPORT  Files modified, command run, exact observed pass/fail counts\n"
        f"SIGNED  Lead owns sign-off and commits; do not git push/merge.\n\n"
        f"COPY FROM: {task.copy_from or 'none'}\n"
        f"PITFALLS:  {task.pitfalls or 'none'}\n\n"
        f"## PINNED CONTEXT (pre-packed — avoid redundant exploration)\n\n"
        f"{pinned_body}\n"
    )
    raw_bytes = len(brief.encode("utf-8"))
    return {
        "task_id": task.id,
        "checkpoint": task.checkpoint,
        "files": task.files,
        "bar": task.bar,
        "brief": brief,
        "bytes": raw_bytes,
        "est_tokens": max(1, raw_bytes // 4),
        "files_packed": files_packed,
        "missing_refs": missing_refs,
    }


def _count_lines(path: Path) -> int:
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        return sum(1 for _ in fh)


def audit_chunks(
    plan: Plan,
    repo_root: Path,
    *,
    max_files: int = 4,
    max_owned_lines: int = 600,
    max_context_lines: int = 2500,
    max_single_file_lines: int = 800,
) -> dict[str, Any]:
    """Estimate per-task chunk size (owned files/lines + builder context) and warn over budget.

    Context estimate mirrors pack: read-first and COPY FROM slices (120-line windows
    where unbounded) plus owned files in full. Missing files (new deliverables) count 0.
    """
    root = repo_root.resolve()
    line_cache: dict[Path, int] = {}

    def resolve(rel_str: str) -> Path | None:
        p = Path(rel_str)
        cand = p.resolve() if p.is_absolute() else (root / p).resolve()
        try:
            cand.relative_to(root)
        except ValueError:
            return None
        return cand

    def lines_of(cand: Path) -> int:
        if cand not in line_cache:
            line_cache[cand] = _count_lines(cand)
        return line_cache[cand]

    tasks_report: list[dict[str, Any]] = []
    oversized = 0
    for cp in plan.checkpoints:
        for task in cp.tasks:
            owned: list[dict[str, Any]] = []
            missing: list[str] = []
            owned_lines = 0
            for f in task.files:
                cand = resolve(f)
                if cand is None or not cand.is_file():
                    missing.append(f)
                    continue
                n = lines_of(cand)
                owned.append({"file": cand.relative_to(root).as_posix(), "lines": n})
                owned_lines += n
            context_lines = owned_lines
            refs: list[tuple[str, int | None, int | None]] = []
            seen: set[tuple[str, int | None, int | None]] = set()

            def add_ref(raw: str, start: int | None = None, end: int | None = None) -> None:
                key = (raw, start, end)
                if key not in seen:
                    seen.add(key)
                    refs.append(key)

            for r in plan.read_first:
                add_ref(r["path"], r["start"], r["end"])
            for tok in BACKTICK_RE.findall(task.copy_from) + re.findall(r"([A-Za-z0-9_./-]+:\d+(?:-\d+)?)", task.copy_from):
                parsed = _parse_ref_token(tok)
                if parsed:
                    add_ref(parsed["path"], parsed["start"], parsed["end"])
            for rel_str, start, end in refs:
                cand = resolve(rel_str)
                if cand is None or not cand.is_file():
                    continue
                total = lines_of(cand)
                s = max(1, start or 1)
                e = min(total, end if end is not None else min(total, s + 119))
                if s <= e:
                    context_lines += e - s + 1
            warnings: list[str] = []
            if not task.has_files_line:
                warnings.append("no FILES line parsed for task")
            if len(task.files) > max_files:
                warnings.append(f"owns {len(task.files)} files (> {max_files}); split at an interface seam")
            if owned_lines > max_owned_lines:
                warnings.append(f"owned lines {owned_lines} > {max_owned_lines}; re-chunk before dispatch")
            if context_lines > max_context_lines:
                warnings.append(f"context estimate {context_lines} lines > {max_context_lines}; narrow read-first slices or split task")
            for o in owned:
                if o["lines"] > max_single_file_lines:
                    warnings.append(f"{o['file']}: {o['lines']} lines > {max_single_file_lines}; slice reads (outline-first) required")
            if warnings:
                oversized += 1
            tasks_report.append({
                "id": task.id,
                "checkpoint": task.checkpoint,
                "files": task.files,
                "missing_files": missing,
                "owned": owned,
                "owned_lines": owned_lines,
                "context_lines": context_lines,
                "warnings": warnings,
                "status": "oversized" if warnings else "ok",
            })
    return {
        "ok": oversized == 0,
        "tasks_total": len(tasks_report),
        "oversized_count": oversized,
        "thresholds": {
            "max_files": max_files,
            "max_owned_lines": max_owned_lines,
            "max_context_lines": max_context_lines,
            "max_single_file_lines": max_single_file_lines,
        },
        "tasks": tasks_report,
    }


def _clean_cell(val: Any) -> str:
    return str(val if val is not None else "—").replace("|", "/").replace("\n", " ").strip() or "—"


def update_progress_table(
    plan_path: Path,
    cp_row: dict[str, Any] | None = None,
    next_checkpoint: str | None = None,
    inflight_line: str | None = None,
) -> None:
    """Atomically update ## Progress table and status lines without altering any other section."""
    text = plan_path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)

    prog_idx = next((i for i, l in enumerate(lines) if l.strip().lower() == "## progress"), None)
    if prog_idx is None:
        if text and not text.endswith("\n"):
            text += "\n"
        text += "\n## Progress\n\n| CP | dispatched | integrated | verified | committed | SHA | Verified-by | Metric |\n| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        lines = text.splitlines(keepends=True)
        prog_idx = len(lines) - 3

    end_idx = next(
        (i for i in range(prog_idx + 1, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    body_lines = lines[prog_idx + 1 : end_idx]

    if next_checkpoint is not None:
        replaced = False
        for i, l in enumerate(body_lines):
            if l.lstrip().startswith("- **Next checkpoint:**"):
                body_lines[i] = f"- **Next checkpoint:** `{next_checkpoint}`\n"
                replaced = True
                break
        if not replaced:
            body_lines.insert(0, f"- **Next checkpoint:** `{next_checkpoint}`\n")

    if inflight_line is not None:
        replaced = False
        for i, l in enumerate(body_lines):
            if l.lstrip().startswith("- **In-flight / ready-to-merge tasks:**"):
                body_lines[i] = f"- **In-flight / ready-to-merge tasks:** {inflight_line}\n"
                replaced = True
                break
        if not replaced:
            insert_at = next(
                (i + 1 for i, l in enumerate(body_lines) if l.lstrip().startswith("- **Next checkpoint:**")),
                0,
            )
            body_lines.insert(insert_at, f"- **In-flight / ready-to-merge tasks:** {inflight_line}\n")

    if cp_row is not None:
        cp_key = _clean_cell(cp_row.get("cp", cp_row.get("CP", "")))
        formatted_row = (
            "| "
            + " | ".join(
                [
                    cp_key,
                    _clean_cell(cp_row.get("dispatched")),
                    _clean_cell(cp_row.get("integrated")),
                    _clean_cell(cp_row.get("verified")),
                    _clean_cell(cp_row.get("committed")),
                    _clean_cell(cp_row.get("sha", cp_row.get("SHA"))),
                    _clean_cell(cp_row.get("verified_by", cp_row.get("Verified-by"))),
                    _clean_cell(cp_row.get("metric", cp_row.get("Metric"))),
                ]
            )
            + " |\n"
        )
        hdr_idx = next((i for i, l in enumerate(body_lines) if l.lstrip().startswith("| CP |")), None)
        if hdr_idx is None:
            if body_lines and body_lines[-1].strip():
                body_lines.append("\n")
            body_lines.append("| CP | dispatched | integrated | verified | committed | SHA | Verified-by | Metric |\n")
            body_lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n")
            body_lines.append(formatted_row)
        else:
            sep_idx = hdr_idx + 1 if hdr_idx + 1 < len(body_lines) and body_lines[hdr_idx + 1].lstrip().startswith("|") else hdr_idx
            tbl_end = sep_idx + 1
            while tbl_end < len(body_lines) and body_lines[tbl_end].lstrip().startswith("|"):
                tbl_end += 1
            updated = False
            for r_i in range(sep_idx + 1, tbl_end):
                first_cell = body_lines[r_i].strip().strip("|").split("|", 1)[0].strip("` ")
                if first_cell == cp_key:
                    body_lines[r_i] = formatted_row
                    updated = True
                    break
            if not updated:
                body_lines.insert(tbl_end, formatted_row)

    new_text = "".join(lines[: prog_idx + 1] + body_lines + lines[end_idx:])
    fd, tmp_name = tempfile.mkstemp(prefix=".apiv-progress-", dir=str(plan_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(new_text)
        os.replace(tmp_name, plan_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
