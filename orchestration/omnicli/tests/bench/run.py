#!/usr/bin/env python3
"""Entry point for the offline omnicli token bench.

One command runs the same paged join through four representations -- ``static``,
``discover``, ``plan`` and ``plan`` with the pages left in the result (``leak``)
-- prices each transcript with :mod:`ledger`, and enforces five gates:

* G1 answers      -- every arm returns the backend's expected answer.
* G2 headline     -- ``plan < discover < static`` input tokens.
* G3 bounded      -- ``leak / plan >= 10`` at the same turn count.
* G4 scaling      -- ``plan(4x)/plan(1x) < 1.5`` while ``leak(4x)/leak(1x) > 1.5``.
* G5 determinism  -- two scale-1 runs emit identical per-arm token columns.

``--control`` mutates one thing and asserts the matching gate turns red: that
red run is the control's success condition (exit 1). ``wall_ms`` is measured by
the arms but never printed or serialised, so the JSON stays byte-stable.

Usage::

    python3 run.py [--gate] [--control {leak,no-region,reseed,gate}]
                   [--json PATH] [--estimate]
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import arms
import dataset
import ledger

ARM_ORDER = ("static", "discover", "plan", "leak")
GATE_ORDER = ("G1", "G2", "G3", "G4", "G5")

LEAK_RATIO_FLOOR = 10.0
PLAN_SCALE_CEILING = 1.5
LEAK_SCALE_FLOOR = 1.5


def _compact(obj: object) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True)


def static_runner(backend):
    return arms.static_arm(backend)


def discover_runner(backend):
    return arms.discover_arm(backend)


def plan_runner(backend):
    return arms.plan_arm(backend)


def leak_runner(backend):
    return arms.plan_arm(backend, leak=True)


BASE_SPECS = (
    ("static", static_runner),
    ("discover", discover_runner),
    ("plan", plan_runner),
    ("leak", leak_runner),
)


def _measure(scale: int, specs) -> tuple[dict, dict]:
    """Run one transcript per arm and count it exactly once."""
    backend = dataset.build(scale)
    records: dict[str, dict] = {}
    for key, runner in specs:
        result = runner(backend)
        records[key] = {
            "tokens": result.transcript.input_tokens(),
            "turns": result.transcript.turns(),
            "calls": result.calls,
            "answer": result.answer,
        }
    return records, backend.expected()


def run_suite(*, plan=None, scale4: bool = False, extra4=()) -> dict:
    plan = plan or plan_runner
    specs1 = (
        ("static", static_runner),
        ("discover", discover_runner),
        ("plan", plan),
        ("leak", leak_runner),
    )
    one, expected = _measure(1, specs1)
    suite: dict = {"1": one, "expected": expected}
    if scale4:
        specs4 = [("plan", plan), ("leak", leak_runner), *extra4]
        suite["4"], _ = _measure(4, specs4)
    return suite


def _answer_cell(answer: dict) -> str:
    buckets = " ".join(
        f"{bucket}={answer['by_bucket'][bucket]}" for bucket in dataset.BUCKETS
    )
    return f"total={answer['total']} {buckets}"


def _table_rows(records: dict) -> list[dict]:
    return [
        {
            "arm": name,
            "tokens": records[name]["tokens"],
            "turns": records[name]["turns"],
            "calls": records[name]["calls"],
            "answer": _answer_cell(records[name]["answer"]),
        }
        for name in ARM_ORDER
    ]


def evaluate(suite: dict) -> dict:
    """Derive the five gates from a measurement set.

    The set is deliberately data, not state: ``--control gate`` hands this
    function the same measurements with the plan column replaced, which proves
    the gate logic itself rather than the arms.
    """
    one = suite["1"]
    expected = suite["expected"]
    gates: dict[str, dict] = {}

    mismatched = [name for name in ARM_ORDER if one[name]["answer"] != expected]
    gates["G1"] = {
        "pass": not mismatched,
        "expected": expected,
        "answers": {name: one[name]["answer"] for name in ARM_ORDER},
        "mismatched": mismatched,
    }

    plan_tokens = one["plan"]["tokens"]
    discover_tokens = one["discover"]["tokens"]
    static_tokens = one["static"]["tokens"]
    gates["G2"] = {
        "pass": plan_tokens < discover_tokens < static_tokens,
        "plan": plan_tokens,
        "discover": discover_tokens,
        "static": static_tokens,
    }

    leak_tokens = one["leak"]["tokens"]
    leak_ratio = leak_tokens / plan_tokens if plan_tokens else float("inf")
    gates["G3"] = {
        "pass": leak_ratio >= LEAK_RATIO_FLOOR,
        "plan": plan_tokens,
        "leak": leak_tokens,
        "ratio": round(leak_ratio, 3),
    }

    if "4" in suite:
        plan4 = suite["4"]["plan"]["tokens"]
        leak4 = suite["4"]["leak"]["tokens"]
        plan_growth = plan4 / plan_tokens if plan_tokens else float("inf")
        leak_growth = leak4 / leak_tokens if leak_tokens else float("inf")
        gates["G4"] = {
            "pass": plan_growth < PLAN_SCALE_CEILING and leak_growth > LEAK_SCALE_FLOOR,
            "plan_1": plan_tokens,
            "plan_4": plan4,
            "plan_ratio": round(plan_growth, 3),
            "leak_1": leak_tokens,
            "leak_4": leak4,
            "leak_ratio": round(leak_growth, 3),
        }

    if "1b" in suite:
        run_a = {name: one[name]["tokens"] for name in ARM_ORDER}
        run_b = {name: suite["1b"][name]["tokens"] for name in ARM_ORDER}
        gates["G5"] = {
            "pass": run_a == run_b,
            "run_a": run_a,
            "run_b": run_b,
            "differing": [name for name in ARM_ORDER if run_a[name] != run_b[name]],
        }

    return gates


def _failed(gates: dict) -> list[str]:
    return [name for name in GATE_ORDER if name in gates and not gates[name]["pass"]]


def _summary(suite: dict, gates: dict) -> dict:
    return {
        "scale": 1,
        "tokenizer": "estimate" if ledger.ESTIMATE else "real",
        "arms": {name: dict(suite["1"][name]) for name in ARM_ORDER},
        "gates": gates,
        "pass": not _failed(gates),
    }


def _write_json(path: str, payload: dict) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_compact(payload) + "\n", encoding="utf-8")


def run_normal(args) -> int:
    suite = run_suite(scale4=True)
    second, _ = _measure(1, BASE_SPECS)
    suite["1b"] = second

    gates = evaluate(suite)
    summary = _summary(suite, gates)

    sys.stdout.write(ledger.render_table(_table_rows(suite["1"])))
    print(_compact(summary))
    if args.json:
        _write_json(args.json, summary)

    failed = _failed(gates)
    print("PASS" if not failed else f"FAIL {','.join(failed)}")
    return 0 if not failed else 1


def run_control(name: str, args) -> int:
    if name == "leak":
        suite = run_suite(plan=lambda backend: arms.plan_arm(backend, leak=True))
        targets = ("G3",)
        note = "plan arm re-run as plan_arm(leak=True)"
    elif name == "no-region":
        suite = run_suite(
            plan=lambda backend: arms.plan_arm(
                backend, extra_flags=("--no-region",)
            )
        )
        targets = ("G1",)
        note = "plan program re-run with --no-region"
    elif name == "reseed":
        suite = run_suite()
        original = dataset.SEED
        dataset.SEED = original + 1
        try:
            second, _ = _measure(1, BASE_SPECS)
        finally:
            dataset.SEED = original
        suite["1b"] = second
        targets = ("G5",)
        note = f"dataset.SEED {original} -> {original + 1} between the two runs"
    elif name == "gate":
        suite = run_suite(scale4=True, extra4=(("static", static_runner),))
        mutated = copy.deepcopy(suite)
        mutated["1"]["plan"] = copy.deepcopy(mutated["1"]["static"])
        mutated["4"]["plan"] = copy.deepcopy(mutated["4"]["static"])
        suite = mutated
        targets = ("G2", "G4")
        note = "measurements mutated: plan tokens := static tokens at both scales"
    else:  # pragma: no cover - argparse rejects unknown choices
        raise ValueError(f"unknown control: {name!r}")

    gates = evaluate(suite)
    observed = {gate: "PASS" if gates[gate]["pass"] else "FAIL" for gate in targets}
    red = all(observed[gate] == "FAIL" for gate in targets)

    print(f"control={name} ({note})")
    for gate in targets:
        print(f"  {gate}: {observed[gate]} observed={_compact(gates[gate])}")

    if args.json:
        _write_json(
            args.json,
            {
                "control": name,
                "scale": 1,
                "tokenizer": "estimate" if ledger.ESTIMATE else "real",
                "arms": suite["1"],
                "gates": gates,
                "targets": {gate: observed[gate] for gate in targets},
            },
        )

    if red:
        print(f"CONTROL {name}: {','.join(targets)} RED as required (exit 1)")
        return 1
    print(f"CONTROL {name}: {','.join(targets)} still green (unexpected, exit 0)")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Offline omnicli token bench: three representations, five gates."
    )
    parser.add_argument(
        "--gate",
        action="store_true",
        help="documented form; a failed gate always exits 1, with or without it",
    )
    parser.add_argument(
        "--control",
        choices=("leak", "no-region", "reseed", "gate"),
        help="run one mutation and assert its gate goes red (exit 1 when red)",
    )
    parser.add_argument("--json", metavar="PATH", help="also write the JSON summary here")
    parser.add_argument(
        "--estimate",
        action="store_true",
        help="use the labelled ceil(len/4) fallback instead of the local tokenizer",
    )
    args = parser.parse_args(argv)

    # Before any transcript is counted.
    ledger.ESTIMATE = bool(args.estimate)

    if args.control:
        return run_control(args.control, args)
    return run_normal(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (RuntimeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)
