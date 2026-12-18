#!/usr/bin/env python3
"""Semantic Cache CLI - sub-10ms repeat query bypass with a judge in the path."""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "modules"))
from cache_engine import SemanticCache
from judge import SmallModelJudge, DirectionalJudge, build_judge


def request_path_judge(mode: str):
    """Build the before-hit judge for a query, never failing open."""
    if mode == "off":
        return None
    endpoint = os.environ.get("JUDGE_ENDPOINT") or None
    model = os.environ.get("JUDGE_MODEL", "judge")
    if mode == "model":
        return SmallModelJudge(endpoint=endpoint or "http://127.0.0.1:8080/v1/chat/completions", model=model)
    if mode == "directional":
        return DirectionalJudge()
    return build_judge(endpoint=endpoint, model=model)  # auto


def main():
    parser = argparse.ArgumentParser(description="Semantic Cache CLI - judge before hit")
    parser.add_argument("--db", default=str(Path.home() / ".cache" / "semantic_cache.db"))
    parser.add_argument("--json", action="store_true")

    sub = parser.add_subparsers(dest="command", required=True)

    def add_json(sp):
        # Allowed after the subcommand too; SUPPRESS keeps the top-level default
        # when the flag is absent here.
        sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    p_q = sub.add_parser("query", help="Lookup cached response, judged before serving")
    p_q.add_argument("question")
    p_q.add_argument("--threshold", type=float, default=0.85)
    p_q.add_argument(
        "--judge",
        choices=["auto", "model", "directional", "off"],
        default="auto",
        help="Before-hit gate (default auto: model if JUDGE_ENDPOINT set, else offline). "
             "'off' reproduces the unguarded behaviour for tuning only.",
    )
    p_q.add_argument("--dry-run", action="store_true")

    p_s = sub.add_parser("store", help="Store a verified question-answer pair")
    p_s.add_argument("question")
    p_s.add_argument("answer")
    p_s.add_argument("--dry-run", action="store_true")

    p_stats = sub.add_parser("stats")
    p_p = sub.add_parser("purge")
    p_p.add_argument("--dry-run", action="store_true")

    for sp in (p_q, p_s, p_stats, p_p):
        add_json(sp)

    args = parser.parse_args()
    if getattr(args, "dry_run", False):
        plan = {"command": args.command, "dry_run": True, "db": args.db}
        for key in ("question", "answer", "threshold", "judge"):
            if hasattr(args, key):
                plan[key] = getattr(args, key)
        print(json.dumps(plan, indent=2) if args.json else
              f"[dry-run] {args.command}: {json.dumps(plan, sort_keys=True)}")
        return

    cache = SemanticCache(Path(args.db))

    if args.command == "query":
        judge = request_path_judge(args.judge)
        res = cache.get(args.question, threshold=args.threshold, judge=judge)
        if args.json:
            print(json.dumps(res, indent=2))
        elif res["hit"]:
            print(f"[CACHE HIT] Similarity: {res['similarity'] * 100:.1f}% (Hits: {res['hit_count']})")
            print(f"Matched: \"{res['matched_query']}\"")
            print(f"Answer:\n{res['answer']}")
        else:
            why = f" (judge: {res.get('judge_reason', 'n/a')})" if res.get("reason") else ""
            print(f"[CACHE MISS] Best similarity: {res['best_similarity'] * 100:.1f}% "
                  f"(Threshold: {res['threshold'] * 100:.1f}%){why}")
        if not res["hit"]:
            sys.exit(2)

    elif args.command == "store":
        cache.set(args.question, args.answer)
        if args.json:
            print(json.dumps({"stored": True, "question": args.question}, indent=2))
        else:
            print(f"Cached question: \"{args.question}\"")

    elif args.command == "stats":
        st = cache.stats()
        print(json.dumps(st, indent=2) if args.json else
              f"Semantic cache: {st['total_entries']} entries, "
              f"{st['total_cache_hits']} saved model hits, DB {st['db_path']}")

    elif args.command == "purge":
        deleted = cache.purge()
        print(json.dumps({"purged": deleted}, indent=2) if args.json else
              f"Purged {deleted} cache entries.")


if __name__ == "__main__":
    main()
