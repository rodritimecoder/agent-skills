#!/usr/bin/env python3
"""Three representations of one paged join, priced by the ledger.

Every arm answers the same task: platinum-tier EMEA accounts' customs holds,
bucketed by delay, posted to a channel. What changes is where the bytes live.

* ``static`` preloads all 120 tool schemas and then makes the 25 calls.
* ``discover`` starts with one ``tool_search`` call that returns the three
  contracts it needs, then makes the same 25 calls.
* ``plan`` sends one short ``omnicli exec`` plan that pages both collections
  inside the QuickJS-WASM ``CodemodeSandbox`` of
  ``@earendil-works/pi-codemode``; only the plan's return value and a post call
  reach the transcript. The program's tool table is a JSON snapshot of the
  backend, so the sandbox reads the same pages the other arms do, and its stdout
  is the bare result JSON -- never Pi's ``Wall time`` footer.

The 25-call sequence (4 account pages, 20 shipment pages, 1 post) is identical
in the two in-process arms, and both derive their answer only from the page
payload strings they appended to their own transcript -- never from
``Backend.expected()``. The plan arm's snapshot is written separately and its
answer comes from the program's ``data``; the plan's assistant text describes
the program and never carries a count.

Two contract notes, both forced by the dataset and the ledger as shipped:

* ``crm_list_accounts`` with ``tier``/``region`` set returns 41 rows -- a single
  page at ``PAGE_SIZE`` 80. The fixed sequence is 4+20+1 = 25 calls, so the
  accounts are paged unfiltered (``{"cursor": C}``) and tier/region are applied
  client-side when the id set is built. The join is still the task's join.
* ``ArmResult.calls`` is the number of tool results in the arm's transcript, so
  ``static`` is 25, ``discover`` is 26 (the search) and ``plan`` is 2 (one exec,
  one post). A plan's sandbox calls are not provider round trips.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import ledger

TASK = (
    "Count customs_hold shipments for platinum-tier EMEA accounts by delay bucket "
    "(0-3, 4-7, 8-14, 15+) and post the counts to #freight-ops. Return the posted result."
)

PLAN_PROGRAM = Path(__file__).with_name("plan_program.mjs")
NODE = shutil.which("node")

CHANNEL = "#freight-ops"
BUCKETS = ("0-3", "4-7", "8-14", "15+")
ACCOUNTS_TOOL = "crm_list_accounts"
SHIPMENTS_TOOL = "freight_list_shipments"
POST_TOOL = "messaging_post"
REQUIRED_TOOLS = (ACCOUNTS_TOOL, SHIPMENTS_TOOL, POST_TOOL)

SEARCH_CONTRACT = (
    "Search the catalogue once for the tools this task needs, then call only "
    "the contracts returned. Args: "
    + json.dumps({"query": "<what you need>", "limit": 3}, separators=(",", ":"), sort_keys=True)
)

EXEC_CONTRACT = (
    "Run one JavaScript plan with omnicli exec; the plan pages the catalogue "
    "inside the sandbox and only its return value comes back. Args: "
    + json.dumps(
        {"script": "<javascript>", "timeout_ms": 120000},
        separators=(",", ":"),
        sort_keys=True,
    )
)

SKILL_SENTENCE = (
    "omnicli exec runs one JavaScript plan in a QuickJS-WASM CodemodeSandbox "
    "(@earendil-works/pi-codemode) where catalogue calls are plain async "
    "functions, so paging loops and joins stay there and only the final value "
    "is returned."
)

PLAN_SOURCE = (
    "// page crm_list_accounts unfiltered, page freight_list_shipments unfiltered,\n"
    "// join account ids in the sandbox, bucket customs_hold by days_held, post the totals"
)

PROGRAM_TIMEOUT_S = 120


def compact(obj: object) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True)


@dataclass
class ArmResult:
    name: str
    transcript: ledger.Transcript
    answer: dict
    calls: int
    wall_ms: int


def _bucket(days_held: int) -> str:
    if days_held <= 3:
        return "0-3"
    if days_held <= 7:
        return "4-7"
    if days_held <= 14:
        return "8-14"
    return "15+"


def _post_text(answer: dict) -> str:
    counts = " ".join(f"{bucket}={answer['by_bucket'][bucket]}" for bucket in BUCKETS)
    return f"customs holds: total={answer['total']} {counts}"


def _derive_from_pages(
    account_pages: list[dict], shipment_pages: list[dict]
) -> dict:
    """Join the two page streams client-side, exactly as the task asks."""
    elite = {
        account["id"]
        for page in account_pages
        for account in page["items"]
        if account["tier"] == "platinum" and account["region"] == "EMEA"
    }
    by_bucket = {bucket: 0 for bucket in BUCKETS}
    for page in shipment_pages:
        for shipment in page["items"]:
            if shipment["status"] != "customs_hold":
                continue
            if shipment["account_id"] in elite:
                by_bucket[_bucket(shipment["days_held"])] += 1
    return {"total": sum(by_bucket.values()), "by_bucket": by_bucket, "channel": CHANNEL}


def _append_call(
    transcript: ledger.Transcript, backend, tool: str, args: dict
) -> dict:
    """Make one call, append it, and return the page parsed back from the transcript."""
    page = backend.call(tool, args)
    transcript.assistant(compact({"call": tool, "args": args}))
    transcript.tool(tool, compact(page))
    return json.loads(transcript.snapshot()[-1]["content"])


def _paged_sequence(transcript: ledger.Transcript, backend) -> dict:
    account_pages: list[dict] = []
    cursor = None
    while True:
        page = _append_call(transcript, backend, ACCOUNTS_TOOL, {"cursor": cursor})
        account_pages.append(page)
        cursor = page["next"]
        if cursor is None:
            break

    shipment_pages: list[dict] = []
    cursor = None
    while True:
        page = _append_call(transcript, backend, SHIPMENTS_TOOL, {"cursor": cursor})
        shipment_pages.append(page)
        cursor = page["next"]
        if cursor is None:
            break

    answer = _derive_from_pages(account_pages, shipment_pages)
    _append_call(
        transcript,
        backend,
        POST_TOOL,
        {"channel": CHANNEL, "text": _post_text(answer)},
    )
    return answer


def _contracts(backend) -> list[dict]:
    by_name = {schema["name"]: schema for schema in backend.schemas()}
    return [by_name[name] for name in REQUIRED_TOOLS]


def _page_all(backend, tool: str) -> list[dict]:
    pages: list[dict] = []
    cursor = None
    while True:
        page = backend.call(tool, {"cursor": cursor})
        pages.append(page)
        cursor = page["next"]
        if cursor is None:
            return pages


def _parse_program_output(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and "ok" in parsed:
            return parsed
    raise RuntimeError(f"plan program printed no JSON object: {stdout[:200]!r}")


def _run_plan_program(snapshot: dict, leak: bool, extra_flags: tuple[str, ...]) -> dict:
    if NODE is None:
        raise RuntimeError("node not found on PATH; the plan arm cannot run")
    if not PLAN_PROGRAM.is_file():
        raise RuntimeError(f"plan program not found: {PLAN_PROGRAM}")

    workdir = Path(tempfile.mkdtemp(prefix="omnicli-bench-"))
    snapshot_path = workdir / "snapshot.json"
    snapshot_path.write_text(compact(snapshot), encoding="utf-8")
    command = [NODE, str(PLAN_PROGRAM), str(snapshot_path)]
    if leak:
        command.append("--leak")
    command.extend(extra_flags)
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=PROGRAM_TIMEOUT_S,
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    if completed.returncode != 0:
        raise RuntimeError(
            f"plan program exited {completed.returncode}: {completed.stderr.strip()[:400]}"
        )
    result = _parse_program_output(completed.stdout)
    if result.get("ok") is not True:
        raise RuntimeError(f"plan program did not return ok: {compact(result)[:200]}")
    return result


def static_arm(backend) -> ArmResult:
    start = time.perf_counter()
    system = TASK + "\n\n" + compact(backend.schemas())
    transcript = ledger.Transcript(system)
    answer = _paged_sequence(transcript, backend)
    return ArmResult(
        name="static",
        transcript=transcript,
        answer=answer,
        calls=transcript.calls(),
        wall_ms=int(round((time.perf_counter() - start) * 1000)),
    )


def discover_arm(backend) -> ArmResult:
    start = time.perf_counter()
    system = TASK + "\n\n" + SEARCH_CONTRACT
    transcript = ledger.Transcript(system)
    transcript.assistant(compact({"call": "tool_search", "args": {"query": TASK, "limit": 3}}))
    transcript.tool("tool_search", compact(_contracts(backend)))
    answer = _paged_sequence(transcript, backend)
    return ArmResult(
        name="discover",
        transcript=transcript,
        answer=answer,
        calls=transcript.calls(),
        wall_ms=int(round((time.perf_counter() - start) * 1000)),
    )


def plan_arm(
    backend, *, leak: bool = False, extra_flags: tuple[str, ...] = ()
) -> ArmResult:
    start = time.perf_counter()
    snapshot = {
        "accounts": [
            account
            for page in _page_all(backend, ACCOUNTS_TOOL)
            for account in page["items"]
        ],
        "shipments": [
            shipment
            for page in _page_all(backend, SHIPMENTS_TOOL)
            for shipment in page["items"]
        ],
        "expected": backend.expected(),
    }
    result = _run_plan_program(snapshot, leak, tuple(extra_flags))
    data = result.get("data")
    if not isinstance(data, dict):
        raise RuntimeError(f"plan program returned no data object: {compact(result)[:200]}")
    answer = {key: value for key, value in data.items() if key != "pages"}

    transcript = ledger.Transcript(TASK + "\n\n" + EXEC_CONTRACT + "\n" + SKILL_SENTENCE)
    transcript.assistant(PLAN_SOURCE)
    transcript.tool("omnicli_exec", compact(result))
    post_args = {"channel": CHANNEL, "text": _post_text(answer)}
    _append_call(transcript, backend, POST_TOOL, post_args)

    return ArmResult(
        name="plan_leak" if leak else "plan",
        transcript=transcript,
        answer=answer,
        calls=transcript.calls(),
        wall_ms=int(round((time.perf_counter() - start) * 1000)),
    )


def run_arm(name: str, backend, **kwargs) -> ArmResult:
    if name == "static":
        return static_arm(backend)
    if name == "discover":
        return discover_arm(backend)
    if name == "plan":
        return plan_arm(backend, **kwargs)
    if name in ("leak", "plan_leak"):
        return plan_arm(backend, leak=True, **kwargs)
    raise ValueError(f"unknown arm: {name!r}")


def _fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def selftest() -> int:
    try:
        import dataset

        backend = dataset.build(1)
        expected = backend.expected()

        static = run_arm("static", backend)
        discover = run_arm("discover", backend)
        plan = run_arm("plan", backend)
        leak = run_arm("leak", backend)

        for arm in (static, discover, plan):
            if arm.answer != expected:
                return _fail(f"{arm.name}: answer {compact(arm.answer)} != expected {compact(expected)}")

        static_calls = static.transcript.calls()
        discover_calls = discover.transcript.calls()
        plan_calls = plan.transcript.calls()
        if (static.calls, static_calls) != (25, 25):
            return _fail(f"static: calls={static.calls} transcript.calls={static_calls}, expected 25/25")
        if (discover.calls, discover_calls) != (26, 26):
            return _fail(
                f"discover: calls={discover.calls} transcript.calls={discover_calls}, expected 26/26"
            )
        if (plan.calls, plan_calls) != (2, 2):
            return _fail(f"plan: calls={plan.calls} transcript.calls={plan_calls}, expected 2/2")

        def assistant_payloads(arm: ArmResult) -> list[str]:
            return [m["content"] for m in arm.transcript.snapshot() if m["role"] == "assistant"]

        static_payloads = assistant_payloads(static)
        discover_payloads = assistant_payloads(discover)
        if discover_payloads[:1] != [compact({"call": "tool_search", "args": {"query": TASK, "limit": 3}})]:
            return _fail("discover: first assistant turn is not the tool_search call")
        if static_payloads != discover_payloads[1:]:
            return _fail("static and discover do not share the same 25-call sequence")

        static_tokens = static.transcript.input_tokens()
        discover_tokens = discover.transcript.input_tokens()
        plan_tokens = plan.transcript.input_tokens()
        leak_tokens = leak.transcript.input_tokens()

        if not plan_tokens < discover_tokens < static_tokens:
            return _fail(
                f"ordering broken: plan={plan_tokens} discover={discover_tokens} static={static_tokens}"
            )

        ratio = leak_tokens / plan_tokens
        if ratio < 10:
            return _fail(f"leak ratio {ratio:.2f} < 10 (leak={leak_tokens} plan={plan_tokens})")

        print(
            f"static={static_tokens} discover={discover_tokens} "
            f"plan={plan_tokens} leak={leak_tokens}"
        )
        print("ok")
        return 0
    except Exception as exc:  # noqa: BLE001 - selftest reports, never raises
        return _fail(f"selftest error: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] != "--selftest":
        print(f"usage: {sys.argv[0]} [--selftest]", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(selftest())
