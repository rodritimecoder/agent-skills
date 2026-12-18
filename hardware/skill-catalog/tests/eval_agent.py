#!/usr/bin/env python3
"""Live eval for the agentic (vectorless) skill-search loop.

Stdlib-only CLI. It loads the read-only eval set
(``hardware/colbert-router/config/eval_queries.json`` — 16 named queries +
4 unrelated abstain controls), calls ``agent_search.run`` for each, and
reports top-1 accuracy, abstention rate, mean search steps, errors, and
per-query detail. It never starts the model: the orchestrator owns
``llama-rig ensure llm-aux`` (the :8091 ``llm-aux`` slot).

Env overrides: ``LLM_URL`` (default http://127.0.0.1:8091/v1/chat/completions)
and ``CATALOG`` (default /home/rodri/.cache/skill-catalog/skills.jsonl).

Exit codes: 0 ok, 2 endpoint unreachable, 1 any other failure.
"""

import argparse
import json
import os
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import agent_search  # noqa: E402

DEFAULT_EVAL_SET = os.path.join(
    os.path.dirname(__file__), "..", "..", "colbert-router",
    "config", "eval_queries.json",
)
DEFAULT_CATALOG = "/home/rodri/.cache/skill-catalog/skills.jsonl"
DEFAULT_LLM_URL = agent_search.DEFAULT_LLM_URL
UNREACHABLE_HINTS = ("connection refused", "errno 111", "failed to establish",
                     "name or service not known", "timed out", "unreachable")


def _looks_unreachable(message: str) -> bool:
    lowered = message.lower()
    return any(hint in lowered for hint in UNREACHABLE_HINTS)


def load_eval_set(path: str) -> tuple[list[dict], list[str]]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data.get("queries"), list):
        raise ValueError("eval set is missing a 'queries' list")
    if not isinstance(data.get("abstain"), list):
        raise ValueError("eval set is missing an 'abstain' list")
    return data["queries"], data["abstain"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Eval the agentic skill-search loop")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="print a single JSON object to stdout")
    parser.add_argument("--queries", default=DEFAULT_EVAL_SET,
                        help="path to eval_queries.json")
    parser.add_argument("--catalog", default=os.environ.get("CATALOG", DEFAULT_CATALOG))
    parser.add_argument("--llm-url", default=os.environ.get("LLM_URL", DEFAULT_LLM_URL))
    parser.add_argument("--max-steps", type=int, default=agent_search.DEFAULT_MAX_STEPS)
    args = parser.parse_args(argv)

    named, abstain = load_eval_set(args.queries)
    catalog = Path(args.catalog)

    if not catalog.is_file():
        print(f"catalog not found: {catalog}", file=sys.stderr)
        print("run build_catalog.py first (slice 1)", file=sys.stderr)
        return 1

    results = []
    unreachable = False
    for item in named:
        res = agent_search.run(item["query"], catalog, llm_url=args.llm_url,
                               max_steps=args.max_steps)
        if "error" in res:
            if _looks_unreachable(res["error"]):
                unreachable = True
            else:
                results.append((item, res, True))
            continue
        results.append((item, res, False))

    for text in abstain:
        res = agent_search.run(text, catalog, llm_url=args.llm_url,
                               max_steps=args.max_steps)
        if "error" in res:
            if _looks_unreachable(res["error"]):
                unreachable = True
            else:
                results.append(({"query": text, "expected": "ABSTAIN"}, res, True))
            continue
        results.append(({"query": text, "expected": "ABSTAIN"}, res, False))

    if unreachable:
        print("llm endpoint unreachable; is 'llama-rig ensure llm-aux' running "
              ":8091?", file=sys.stderr)
        print(f"  endpoint: {args.llm_url}", file=sys.stderr)
        return 2

    correct = 0
    named_total = 0
    named_abstained = 0
    abstain_correct = 0
    abstain_total = 0
    step_sum = 0
    error_count = 0
    detail = []

    for item, res, is_err in results:
        expected = item.get("expected")
        skill = res.get("skill")
        detail.append({
            "query": item["query"],
            "expected": expected,
            "skill": skill,
            "abstain": res.get("abstain"),
            "steps": res.get("steps"),
            "hits": len(res.get("hits", [])),
            "error": res.get("error"),
        })
        if is_err:
            error_count += 1
            continue
        step_sum += res.get("steps", 0)
        if expected == "ABSTAIN":
            abstain_total += 1
            if res.get("abstain") or skill == "ABSTAIN":
                abstain_correct += 1
        else:
            named_total += 1
            if skill == expected:
                correct += 1
            if res.get("abstain"):
                named_abstained += 1

    mean_steps = (step_sum / max(1, len(detail))) if detail else 0.0
    top1_accuracy = (correct / named_total) if named_total else 0.0
    abstention_rate = (abstain_correct / abstain_total) if abstain_total else 0.0

    summary = {
        "top1_accuracy": round(top1_accuracy, 4),
        "abstention_rate": round(abstention_rate, 4),
        "mean_steps": round(mean_steps, 4),
        "errors": error_count,
        "named_total": named_total,
        "named_correct": correct,
        "named_abstained": named_abstained,
        "abstain_total": abstain_total,
        "abstain_correct": abstain_correct,
        "detail": detail,
    }

    if args.as_json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"top1_accuracy   = {summary['top1_accuracy']:.3f} "
              f"({correct}/{named_total})")
        print(f"abstention_rate = {summary['abstention_rate']:.3f} "
              f"({abstain_correct}/{abstain_total})")
        print(f"mean_steps      = {summary['mean_steps']:.2f}")
        print(f"errors          = {error_count}")
        print(f"named_abstained = {named_abstained}/{named_total}")
        for d in detail:
            mark = "OK " if d["skill"] == d["expected"] else "   "
            err = f" [ERR {d['error']}]" if d["error"] else ""
            print(f"{mark} {d['query'][:48]:48} -> {d['skill']} "
                  f"(steps={d['steps']}){err}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
