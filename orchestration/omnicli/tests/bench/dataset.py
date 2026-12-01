"""Synthetic offline backend for the omnicli token benchmark.

Halcyon Freight is a fictional logistics company whose CRM, freight and
messaging services are emulated in-process so the benchmark can run without a
network, a model or any file on disk. Every value here -- account names, tiers,
regions, shipment states, delays and dollar amounts -- is synthetic and produced
deterministically from ``SEED``, so two runs at the same scale emit identical
payload bytes.

Only three catalog entries are real (``crm_list_accounts``,
``freight_list_shipments``, ``messaging_post``); the remaining 117 schemas are
plausible decoys whose ``call`` raises :class:`UnknownTool`. The dataset makes
the benchmark's known answer falsifiable: :meth:`Backend.expected` computes it
with one naive pass over the raw lists, while :func:`selftest` recomputes it by
paging through ``call`` exactly as an agent would.
"""

from __future__ import annotations

import copy
import random
import sys
from typing import Any, Iterable

COMPANY = "Halcyon Freight"
TOTAL_TOOLS = 120
PAGE_SIZE = 80
N_ACCOUNTS = 320
N_SHIPMENTS = 1600
SEED = 20261202

TIERS = ("platinum", "gold", "silver")
REGIONS = ("EMEA", "AMER", "APAC")
STATUSES = ("customs_hold", "in_transit", "delivered", "cancelled")
BUCKETS = ("0-3", "4-7", "8-14", "15+")
CHANNEL = "#freight-ops"

REAL_TOOLS = ("crm_list_accounts", "freight_list_shipments", "messaging_post")
DECOY_TOTAL = TOTAL_TOOLS - len(REAL_TOOLS)

_ADJECTIVES = (
    "Northwind", "Bluefield", "Cobalt", "Ironline", "Meridian", "Summit",
    "Harbor", "Vantage", "Kestrel", "Lumen", "Pioneer", "Granite", "Silver",
    "Cedar", "Atlas", "Beacon", "Ridgeline", "Vertex", "Orchid", "Anchor",
    "Basalt", "Quarry", "Tidewater", "Wolfpine",
)
_NOUNS = (
    "Logistics", "Trading", "Freight", "Supply", "Industrial", "Foods",
    "Chemicals", "Export", "Distribution", "Materials", "Produce", "Textiles",
    "Systems", "Mills", "Partners", "Group", "Works", "Holdings", "Shipping",
    "Imports",
)
_SUFFIXES = ("Ltd", "GmbH", "S.A.", "LLC", "BV", "Pte Ltd", "Inc", "Co.")

# One seeded value per delay bucket, then a rotation that keeps every bucket fed.
_SEED_DELAYS = (1, 5, 10, 20)
_DELAY_PATTERN = (
    1, 2, 3, 0, 5, 6, 8, 10, 12, 14, 16, 19, 21, 24, 27, 30,
    4, 7, 9, 13, 15, 18, 23, 26, 2, 11, 20, 29,
)

_FAMILIES = (
    ("crm", "account", "CRM"),
    ("freight", "shipment", "Freight"),
    ("billing", "invoice", "Billing"),
    ("support", "ticket", "Support"),
    ("hr", "employee", "HR"),
    ("inventory", "sku", "Inventory"),
    ("analytics", "report", "Analytics"),
    ("auth", "session", "Auth"),
    ("notify", "channel", "Notify"),
    ("files", "document", "Files"),
    ("calendar", "event", "Calendar"),
    ("audit", "entry", "Audit"),
)
_OPS = (
    "get", "list", "create", "update", "delete", "search", "sync", "export",
    "archive", "assign", "merge", "preview", "validate", "attach", "summarize",
    "tag", "restore", "lookup", "count", "close", "reopen", "import", "approve",
    "reject", "schedule", "bulk_update", "watch", "diff", "duplicate", "estimate",
)


class UnknownTool(RuntimeError):
    """Raised for any catalog name the synthetic backend does not implement."""


def _bucket(days_held: int) -> str:
    if days_held <= 3:
        return "0-3"
    if days_held <= 7:
        return "4-7"
    if days_held <= 14:
        return "8-14"
    return "15+"


def _split(total: int, weights: tuple[float, ...]) -> tuple[int, ...]:
    """Largest-remainder split of ``total`` over ``weights``."""
    raw = [total * weight for weight in weights]
    base = [int(value) for value in raw]
    order = sorted(range(len(raw)), key=lambda i: (-(raw[i] - base[i]), i))
    for index in order[: total - sum(base)]:
        base[index] += 1
    return tuple(base)


def _make_accounts(rng: random.Random, count: int) -> list[dict[str, Any]]:
    platinum, gold, _ = _split(count, (0.30, 0.40, 0.30))
    platinum_emea = min(platinum, max(40, -(-platinum * 42 // 100)))
    platinum_amer, _ = _split(platinum - platinum_emea, (0.55, 0.45))
    per_tier = {
        "platinum": (platinum_emea, platinum_amer, platinum - platinum_emea - platinum_amer),
        "gold": _split(gold, (0.40, 0.35, 0.25)),
        "silver": _split(count - platinum - gold, (0.40, 0.35, 0.25)),
    }

    pairs = [
        (tier, region)
        for tier in TIERS
        for region, amount in zip(REGIONS, per_tier[tier])
        for _ in range(amount)
    ]
    rng.shuffle(pairs)

    accounts: list[dict[str, Any]] = []
    for index, (tier, region) in enumerate(pairs, start=1):
        name = " ".join((rng.choice(_ADJECTIVES), rng.choice(_NOUNS), rng.choice(_SUFFIXES)))
        accounts.append({"id": f"acct_{index:05d}", "name": name, "tier": tier, "region": region})
    return accounts


def _make_shipments(
    rng: random.Random, accounts: Iterable[dict[str, Any]], count: int
) -> list[dict[str, Any]]:
    account_ids = [account["id"] for account in accounts]
    owners: list[str] = []
    while len(owners) < count:
        block = list(account_ids)
        rng.shuffle(block)
        owners.extend(block)
    owners = owners[:count]
    rng.shuffle(owners)

    statuses: list[str] = []
    for status, amount in zip(STATUSES, _split(count, (0.20, 0.44, 0.24, 0.12))):
        statuses.extend([status] * amount)
    rng.shuffle(statuses)

    days = [rng.randint(0, 30) for _ in range(count)]
    values = [rng.randint(100, 90000) for _ in range(count)]

    elite = {
        account["id"]
        for account in accounts
        if account["tier"] == "platinum" and account["region"] == "EMEA"
    }
    holds = [index for index, status in enumerate(statuses) if status == "customs_hold"]
    elite_holds = [index for index in holds if owners[index] in elite]

    seeded = set(elite_holds[: len(_SEED_DELAYS)])
    for index, delay in zip(elite_holds, _SEED_DELAYS):
        days[index] = delay
    for offset, index in enumerate(i for i in holds if i not in seeded):
        days[index] = _DELAY_PATTERN[offset % len(_DELAY_PATTERN)]

    return [
        {
            "id": f"shp_{index:05d}",
            "account_id": owners[index],
            "status": statuses[index],
            "days_held": days[index],
            "value_usd": values[index],
        }
        for index in range(count)
    ]


def _cursor() -> dict[str, Any]:
    return {"type": ["string", "null"], "description": "Cursor returned as next by a previous page."}


def _schemas() -> list[dict[str, Any]]:
    real = [
        {
            "name": "crm_list_accounts",
            "description": "List Halcyon Freight CRM accounts, filtered only on the arguments supplied. Paged.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tier": {"type": "string", "enum": list(TIERS)},
                    "region": {"type": "string", "enum": list(REGIONS)},
                    "cursor": _cursor(),
                },
                "required": [],
                "additionalProperties": False,
            },
        },
        {
            "name": "freight_list_shipments",
            "description": "List shipments tracked by Halcyon Freight, filtered only on the arguments supplied. Paged.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "enum": list(STATUSES)},
                    "cursor": _cursor(),
                },
                "required": [],
                "additionalProperties": False,
            },
        },
        {
            "name": "messaging_post",
            "description": "Post a plain-text message to a Halcyon Freight chat channel.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "channel": {"type": "string", "description": "e.g. #freight-ops"},
                    "text": {"type": "string"},
                },
                "required": ["channel", "text"],
                "additionalProperties": False,
            },
        },
    ]

    decoys: list[dict[str, Any]] = []
    for op in _OPS:
        for family, entity, title in _FAMILIES:
            if len(decoys) == DECOY_TOTAL:
                return real + decoys
            name = f"{family}_{op}_{entity}"
            if name in REAL_TOOLS:
                continue
            decoys.append(
                {
                    "name": name,
                    "description": (
                        f"{op.replace('_', ' ').capitalize()} {entity} records in the {title} service."
                    ),
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "cursor": _cursor(),
                            "limit": {"type": "integer", "minimum": 1, "maximum": 200},
                        },
                        "required": ["id"],
                        "additionalProperties": False,
                    },
                }
            )
    return real + decoys


def _cursor_index(cursor: str | None) -> int:
    if cursor is None:
        return 0
    if not isinstance(cursor, str) or not cursor.startswith("p") or not cursor[1:].isdigit():
        raise ValueError(f"malformed cursor: {cursor!r}")
    return int(cursor[1:]) * PAGE_SIZE


def _page(items: list[dict[str, Any]], cursor: str | None) -> dict[str, Any]:
    start = _cursor_index(cursor)
    chunk = items[start : start + PAGE_SIZE]
    next_cursor = f"p{start // PAGE_SIZE + 1}" if start + PAGE_SIZE < len(items) else None
    return {"items": [dict(item) for item in chunk], "next": next_cursor, "count": len(chunk)}


class Backend:
    """In-memory Halcyon Freight services over a deterministic dataset."""

    def __init__(self, scale: int = 1) -> None:
        if scale < 1:
            raise ValueError("scale must be >= 1")
        self.scale = scale
        rng = random.Random(SEED)
        self._accounts = _make_accounts(rng, N_ACCOUNTS * scale)
        self._shipments = _make_shipments(rng, self._accounts, N_SHIPMENTS * scale)
        self._schemas = _schemas()

    def schemas(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._schemas)

    def call(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        args = args or {}
        if tool == "crm_list_accounts":
            tier, region = args.get("tier"), args.get("region")
            matches = [
                account
                for account in self._accounts
                if (tier is None or account["tier"] == tier)
                and (region is None or account["region"] == region)
            ]
            return _page(matches, args.get("cursor"))
        if tool == "freight_list_shipments":
            status = args.get("status")
            matches = [
                shipment
                for shipment in self._shipments
                if status is None or shipment["status"] == status
            ]
            return _page(matches, args.get("cursor"))
        if tool == "messaging_post":
            return {"ok": True, "channel": args["channel"], "text": args["text"]}
        raise UnknownTool(tool)

    def expected(self) -> dict[str, Any]:
        elite = {
            account["id"]
            for account in self._accounts
            if account["tier"] == "platinum" and account["region"] == "EMEA"
        }
        by_bucket = {bucket: 0 for bucket in sorted(BUCKETS)}
        for shipment in self._shipments:
            if shipment["status"] == "customs_hold" and shipment["account_id"] in elite:
                by_bucket[_bucket(shipment["days_held"])] += 1
        return {"total": sum(by_bucket.values()), "by_bucket": by_bucket, "channel": CHANNEL}


def build(scale: int = 1) -> Backend:
    return Backend(scale)


def _paged_answer(backend: Backend) -> dict[str, Any]:
    elite: set[str] = set()
    cursor: str | None = None
    while True:
        page = backend.call("crm_list_accounts", {"tier": "platinum", "region": "EMEA", "cursor": cursor})
        elite.update(account["id"] for account in page["items"])
        cursor = page["next"]
        if cursor is None:
            break

    by_bucket = {bucket: 0 for bucket in sorted(BUCKETS)}
    cursor = None
    while True:
        page = backend.call("freight_list_shipments", {"status": "customs_hold", "cursor": cursor})
        for shipment in page["items"]:
            if shipment["account_id"] in elite:
                by_bucket[_bucket(shipment["days_held"])] += 1
        cursor = page["next"]
        if cursor is None:
            break
    return {"total": sum(by_bucket.values()), "by_bucket": by_bucket, "channel": CHANNEL}


def _fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def selftest() -> int:
    baseline: dict[str, Any] | None = None

    for scale in (1, 4):
        backend = build(scale)
        schemas = backend.schemas()
        names = [schema["name"] for schema in schemas]
        if len(schemas) != TOTAL_TOOLS or len(set(names)) != TOTAL_TOOLS:
            return _fail(f"scale={scale}: expected {TOTAL_TOOLS} unique schemas, got {len(schemas)}")
        if tuple(names[: len(REAL_TOOLS)]) != REAL_TOOLS:
            return _fail(f"scale={scale}: real tools are not first: {names[:4]!r}")
        for schema in schemas[len(REAL_TOOLS) :]:
            try:
                backend.call(schema["name"], {"id": "x"})
            except UnknownTool:
                continue
            return _fail(f"scale={scale}: decoy {schema['name']} did not raise UnknownTool")

        naive, paged = backend.expected(), _paged_answer(backend)
        if paged != naive:
            return _fail(f"scale={scale}: paged {paged!r} != naive {naive!r}")
        if scale == 1:
            elite = sum(
                1
                for account in backend._accounts
                if account["tier"] == "platinum" and account["region"] == "EMEA"
            )
            if elite < 40 or not all(naive["by_bucket"].values()):
                return _fail(f"scale=1: thin dataset (elite={elite}, buckets={naive['by_bucket']!r})")
            baseline = naive

    assert baseline is not None
    print(f"scale=1 total={baseline['total']} tools={TOTAL_TOOLS}")
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(selftest())
