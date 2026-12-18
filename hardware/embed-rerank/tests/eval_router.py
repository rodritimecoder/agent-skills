#!/usr/bin/env python3
"""Eval harness for the ColBERT MaxSim skill router (:8791).

Stdlib-only: no third-party installs, and it never starts the service. It
loads ``config/eval_queries.json``, POSTs each query to the router's
``/maxsim`` endpoint, and reports top-1 accuracy over the named queries, the
abstention rate over the unrelated controls, and mean round-trip latency.

Assumed request/response contract (must match ``serve.py`` from the sibling
builder):

    POST {COLBERT_URL}            body: {"query": "<text>"}
    -> 200 {"results": [{"skill": str, "score": float}, ...],
            "abstain": bool}      // results sorted desc by score

Abstention is signalled by the router, not re-derived here: a control is
counted as abstained when the response sets ``abstain`` true or returns no
results. The score floor is the router's own tuning knob (see README).

Exit codes: 0 ok, 2 service unreachable, 1 any other failure.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8791/maxsim"
DEFAULT_EVAL_SET = os.path.join(os.path.dirname(__file__), "..", "config", "eval_queries.json")
TIMEOUT_S = 5.0


def load_eval_set(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data.get("queries"), list):
        raise ValueError("eval set is missing a 'queries' list")
    if not isinstance(data.get("abstain"), list):
        raise ValueError("eval set is missing an 'abstain' list")
    return data


def post_query(url: str, query: str):
    """Return the parsed JSON body, or raise urllib.error.URLError."""
    req = urllib.request.Request(
        url,
        data=json.dumps({"query": query}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read().decode("utf-8"))


def top_skill(body) -> str | None:
    """The top-1 skill name from a /maxsim response, tolerant of shape."""
    results = body.get("results") if isinstance(body, dict) else body
    if not isinstance(results, list) or not results:
        return None
    first = results[0]
    if not isinstance(first, dict):
        return None
    name = first.get("skill") or first.get("name")
    return name if isinstance(name, str) and name else None


def is_abstain(body) -> bool:
    """Whether the router refused to route this query."""
    if not isinstance(body, dict):
        return False
    if body.get("abstain"):
        return True
    results = body.get("results")
    return not isinstance(results, list) or not results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true", help="emit metrics as JSON")
    ap.add_argument(
        "--eval-set",
        default=DEFAULT_EVAL_SET,
        help="path to the eval set (default: config/eval_queries.json)",
    )
    ap.add_argument(
        "--url",
        default=os.environ.get("COLBERT_URL", DEFAULT_URL),
        help="router endpoint (default: $COLBERT_URL or http://127.0.0.1:8791/maxsim)",
    )
    args = ap.parse_args(argv)

    try:
        data = load_eval_set(args.eval_set)
    except (OSError, ValueError) as exc:
        print(f"eval set error: {exc}", file=sys.stderr)
        return 1

    named = data["queries"]
    controls = data["abstain"]

    correct = 0
    abstained = 0
    latencies_ms = []
    errors = 0
    per_query = []

    def run_one(query: str) -> dict:
        start = time.perf_counter()
        body = post_query(args.url, query)
        latencies_ms.append((time.perf_counter() - start) * 1000.0)
        return body

    # First request doubles as the reachability probe.
    try:
        body = run_one(named[0]["query"])
    except (urllib.error.URLError, ConnectionError, OSError) as exc:
        report = {
            "service": args.url,
            "reachable": False,
            "error": str(exc),
            "named": len(named),
            "controls": len(controls),
            "top1_accuracy": None,
            "abstention_rate": None,
            "mean_latency_ms": None,
        }
        if args.json:
            print(json.dumps(report))
        else:
            print(f"service unreachable at {args.url}: {exc}")
            print("(a nonzero exit is expected at build time when the service is not running)")
        return 2

    for i, item in enumerate(named):
        query = item["query"]
        expected = item["expected"]
        try:
            if i != 0:
                body = run_one(query)
            # i == 0 reuses the probe's body (already measured).
        except (urllib.error.URLError, ConnectionError, OSError) as exc:
            errors += 1
            per_query.append({"query": query, "expected": expected, "got": None, "ok": False, "error": str(exc)})
            continue
        got = top_skill(body)
        ok = got == expected
        if ok:
            correct += 1
        per_query.append({"query": query, "expected": expected, "got": got, "ok": ok})

    for query in controls:
        try:
            body = run_one(query)
        except (urllib.error.URLError, ConnectionError, OSError) as exc:
            errors += 1
            per_query.append({"query": query, "control": True, "abstained": False, "error": str(exc)})
            continue
        ok = is_abstain(body)
        if ok:
            abstained += 1
        per_query.append({"query": query, "control": True, "abstained": ok})

    named_n = len(named)
    accuracy = (correct / named_n) if named_n else 0.0
    controls_n = len(controls)
    abstention_rate = (abstained / controls_n) if controls_n else 0.0
    mean_ms = (sum(latencies_ms) / len(latencies_ms)) if latencies_ms else 0.0

    report = {
        "service": args.url,
        "reachable": True,
        "named": named_n,
        "controls": controls_n,
        "top1_accuracy": round(accuracy, 4),
        "abstention_rate": round(abstention_rate, 4),
        "mean_latency_ms": round(mean_ms, 2),
        "errors": errors,
        "detail": per_query,
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"service:      {args.url}")
        print(f"top-1 acc:    {report['top1_accuracy']:.4f} ({correct}/{named_n})")
        print(f"abstention:   {report['abstention_rate']:.4f} ({abstained}/{controls_n})")
        print(f"mean latency: {report['mean_latency_ms']:.2f} ms")
        if errors:
            print(f"request errors: {errors}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
