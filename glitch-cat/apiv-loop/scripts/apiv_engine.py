#!/usr/bin/env python3
"""Zero-dependency APIV validation engine: DAG validation, Turn-0 packer, and concurrent verify."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from apiv_plan import Plan, audit_chunks, pack_task_brief, parse_plan, validate_dag
from apiv_verify import generate_auto_mutants, verify_checkpoint

SCORE_KV_RE = re.compile(r"\bSCORE\s*=\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")
NUM_RE = re.compile(r"(?<![A-Za-z_])([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)(?![A-Za-z_])")


def _parse_mutation_flag(spec: str) -> dict[str, Any]:
    path_str, rest = spec.split("::", 1)
    find_replace, test_cmd = rest.rsplit("::", 1)
    find_str, replace_str = find_replace.split("->", 1)
    return {
        "path": path_str.strip(),
        "find": find_str,
        "replace": replace_str,
        "test_cmd": test_cmd.strip(),
        "desc": f"cli:{path_str.strip()}",
    }


def _collect_cp_mutations(
    plan: Plan,
    cp_num: int,
    allowed_files: list[str],
    repo_root: Path,
    cli_mutations: list[str],
    auto_mutates: list[str],
) -> list[dict[str, Any]] | None:
    muts: list[dict[str, Any]] = []
    allowed_set = set(allowed_files)
    cp_tag_re = re.compile(rf"\b(?:CP|AC-){cp_num}\b")
    for ms in plan.mutations:
        if ms.path in allowed_set or (not allowed_set and bool(cp_tag_re.search(ms.ac))):
            muts.append(
                {
                    "path": ms.path,
                    "find": ms.find,
                    "replace": ms.replace,
                    "test_cmd": ms.test_cmd,
                    "desc": f"{ms.ac}: {ms.path}",
                }
            )
    for spec in cli_mutations:
        muts.append(_parse_mutation_flag(spec))
    for spec in auto_mutates:
        path_str, test_cmd = spec.split("::", 1)
        p = (repo_root / path_str.strip()).resolve()
        if p.is_file():
            for gm in generate_auto_mutants(p, limit=4):
                gm["path"] = path_str.strip()
                gm["test_cmd"] = test_cmd.strip()
                muts.append(gm)
    if muts:
        return muts
    if cli_mutations or auto_mutates:
        return []
    return None


def cmd_dag(args: argparse.Namespace) -> int:
    plan = parse_plan(Path(args.plan).read_text(encoding="utf-8"))
    report = validate_dag(plan)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "VALID" if report["valid"] else "INVALID"
        print(f"DAG {status} | tasks={report['task_count']} cps={report['checkpoint_count']} width={report['max_parallel_width']} route={report['recommended_route']}")
        print(f"ready_at_t0: {report['ready_at_t0']}")
        print(f"critical_path: {' -> '.join(report['critical_path'])}")
        for w in report["warnings"]:
            print(f"WARN: {w}")
        for e in report["errors"]:
            print(f"ERR:  {e}")
    return 0 if report["valid"] else 1


def cmd_chunk(args: argparse.Namespace) -> int:
    plan = parse_plan(Path(args.plan).read_text(encoding="utf-8"))
    report = audit_chunks(
        plan,
        Path(args.repo),
        max_files=args.max_files,
        max_owned_lines=args.max_owned_lines,
        max_context_lines=args.max_context_lines,
        max_single_file_lines=args.max_single_file_lines,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "OK" if report["ok"] else "WARN"
        print(f"CHUNK {status} | tasks={report['tasks_total']} oversized={report['oversized_count']}")
        for t in report["tasks"]:
            print(f"  {t['id']} [{t['status']}] files={len(t['files'])} owned_lines={t['owned_lines']} context_lines={t['context_lines']}")
            for w in t["warnings"]:
                print(f"    WARN: {w}")
    return 0 if report["ok"] else 1


def cmd_pack(args: argparse.Namespace) -> int:
    plan = parse_plan(Path(args.plan).read_text(encoding="utf-8"))
    res = pack_task_brief(plan, args.task_id, Path(args.repo), max_excerpt_bytes=args.max_bytes)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(res["brief"], encoding="utf-8")
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(res["brief"])
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    plan = parse_plan(Path(args.plan).read_text(encoding="utf-8"))
    cp = next((c for c in plan.checkpoints if c.num == args.cp), None)
    if cp is None:
        msg = {"ok": False, "error": f"checkpoint {args.cp} not found"}
        print(json.dumps(msg) if args.json else msg["error"], file=sys.stderr)
        return 1

    repo_root = Path(args.repo).resolve()
    allowed_files = sorted({f for t in cp.tasks for f in t.files})
    mutations = _collect_cp_mutations(plan, cp.num, allowed_files, repo_root, args.mutation or [], args.auto_mutate or [])
    res = verify_checkpoint(
        repo_root=repo_root,
        cp_num=cp.num,
        allowed_files=allowed_files,
        check_cmd=cp.check_cmd,
        smoke_cmd=args.smoke or cp.smoke_cmd,
        smoke_timeout_s=args.smoke_timeout,
        mutations=mutations,
        metric_cmd=args.metric_cmd,
        skip_scope=args.skip_scope,
        max_workers=args.workers,
    )
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"CP{cp.num} {'PASS' if res['ok'] else 'FAIL'} ({res['elapsed_ms']} ms) logs={res['log_dir']}")
    return 0 if res["ok"] else 1


def cmd_run(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan).resolve()
    repo_root = Path(args.repo).resolve()
    plan = parse_plan(plan_path.read_text(encoding="utf-8"))
    dag = validate_dag(plan)

    if not dag["valid"]:
        out = {"ok": False, "status": "invalid_dag", "dag": dag}
        print(json.dumps(out, indent=2) if args.json else f"Invalid DAG: {dag['errors']}")
        return 1

    if args.dry_run:
        out = {
            "ok": True,
            "dry_run": True,
            "dag": dag,
            "concurrency": args.concurrency,
            "race_critical": args.race_critical,
            "checkpoints": [
                {"cp": cp.num, "tasks": [t.id for t in cp.tasks], "check_cmd": cp.check_cmd}
                for cp in plan.checkpoints
            ],
        }
        print(json.dumps(out, indent=2) if args.json else f"Dry-run OK: {dag}")
        return 0

    print("engine run dispatch removed: use --dry-run for validation and host dispatch/delegate for execution", file=sys.stderr)
    return 2


def parse_score(output: str) -> float | None:
    """Extract numeric benchmark score from SCORE=<num>, JSON {'score': <num>}, or final line float."""
    kv_matches = SCORE_KV_RE.findall(output)
    if kv_matches:
        return float(kv_matches[-1])
    lines = [l.strip() for l in output.splitlines() if l.strip()]
    for line in reversed(lines):
        if line.startswith("{") and line.endswith("}"):
            try:
                obj = json.loads(line)
                if isinstance(obj, dict) and isinstance(obj.get("score"), (int, float)):
                    return float(obj["score"])
            except json.JSONDecodeError:
                pass
    if lines:
        nums = NUM_RE.findall(lines[-1])
        if nums:
            return float(nums[-1])
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Zero-dependency APIV loop accelerator runtime.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_dag = sub.add_parser("dag", help="Parse and statically validate plan DAG and file ownership.")
    p_dag.add_argument("plan")
    p_dag.add_argument("--json", action="store_true")

    p_chunk = sub.add_parser("chunk", help="Audit per-task chunk size (owned files/lines + context estimate) against budgets.")
    p_chunk.add_argument("plan")
    p_chunk.add_argument("--repo", default=".")
    p_chunk.add_argument("--max-files", type=int, default=4)
    p_chunk.add_argument("--max-owned-lines", type=int, default=600)
    p_chunk.add_argument("--max-context-lines", type=int, default=2500)
    p_chunk.add_argument("--max-single-file-lines", type=int, default=800)
    p_chunk.add_argument("--json", action="store_true")

    p_pack = sub.add_parser("pack", help="Build a Turn-0 Context Pack 4+1 brief for one task.")
    p_pack.add_argument("plan")
    p_pack.add_argument("task_id")
    p_pack.add_argument("--repo", default=".")
    p_pack.add_argument("--max-bytes", type=int, default=24000)
    p_pack.add_argument("--out")
    p_pack.add_argument("--json", action="store_true")

    p_ver = sub.add_parser("verify", help="Run checkpoint scope, check, bounded smoke, and /tmp mutations concurrently.")
    p_ver.add_argument("plan")
    p_ver.add_argument("--cp", type=int, required=True)
    p_ver.add_argument("--repo", default=".")
    p_ver.add_argument("--smoke")
    p_ver.add_argument("--smoke-timeout", type=float, default=60.0)
    p_ver.add_argument("--mutation", action="append")
    p_ver.add_argument("--auto-mutate", action="append")
    p_ver.add_argument("--metric-cmd")
    p_ver.add_argument("--skip-scope", action="store_true")
    p_ver.add_argument("--workers", type=int, default=4)
    p_ver.add_argument("--json", action="store_true")

    p_run = sub.add_parser("run", help="Validate plan DAG (--dry-run only; execution dispatch removed, use host dispatch/delegate).")
    p_run.add_argument("plan")
    p_run.add_argument("--repo", default=".")
    p_run.add_argument("--concurrency", type=int, default=4)
    p_run.add_argument("--race-critical", type=int, default=2)
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "dag":
        return cmd_dag(args)
    if args.cmd == "chunk":
        return cmd_chunk(args)
    if args.cmd == "pack":
        return cmd_pack(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    if args.cmd == "run":
        return cmd_run(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
