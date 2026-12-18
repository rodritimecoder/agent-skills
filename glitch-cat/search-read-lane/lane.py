#!/usr/bin/env python3
"""search-read-lane — reference implementation of the lane protocol.

Four arms over the same fixture:
  baseline  — rank files, read the top 5 in full, inject everything
  budget    — rank files, inject the top 3 facts by lexical score (no gate)
  gate      — gate (status/source/validity) + money applicability + budget 3, no entity chain
  lane      — gate (status/source/validity) + money applicability + entity chain + budget 3

Scoring is evidence-level, not answer-level: an arm passes a question when the
injected facts contain every required fact and none of the forbidden ones.
That is the PoC claim — the lane puts the right evidence in the window in one
pass, and the baseline puts the contradiction in beside it.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

STOP = set(
    "a an the is are was were be been being of to in on for and or with who what which "
    "do does did it its this that at by from as if then than please within during her his "
    "their they them we you i not no may can also".split()
)

MONEY_RE = re.compile(r"\b(over|above|up to|under|below)\s*£([\d,]+)")
AMOUNT_RE = re.compile(r"£([\d,]+)")
PERSON_RE = re.compile(r"\b[A-Z][a-z]+ [A-Z][a-z]+\b")
ROLES = ["Ops Manager", "Finance Director", "Head of Support", "Customer Support", "CEO", "Finance"]
RELATIONS = ["is the", "is a", "covers", "reports to", "on leave", "held by", "delegates", "require", "sign-off"]


def norm(s: str) -> str:
    s = s.lower().replace("–", " ").replace("—", " ").replace("’", "'")
    s = re.sub(r"[^a-z0-9£' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def stem(t: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(t) > len(suf) + 2 and t.endswith(suf):
            return t[: -len(suf)]
    return t


def toks(s: str) -> list[str]:
    return [stem(t) for t in norm(s).split() if t not in STOP and len(t) > 1]


@dataclass
class Note:
    path: Path
    meta: dict[str, str]
    facts: list[str]

    @property
    def name(self) -> str:
        return self.path.name


def parse_note(path: Path) -> Note:
    text = path.read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    body = text
    if text.startswith("---"):
        _, front, body = text.split("---", 2)
        for line in front.strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip().lower()] = v.strip()
    facts = [ln[2:].strip() for ln in body.splitlines() if ln.strip().startswith("- ")]
    if not facts:
        facts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body.strip()) if s.strip()]
    return Note(path, meta, facts)


def load(root: Path) -> list[Note]:
    return [parse_note(p) for p in sorted((root / "notes").glob("*.md"))]


def active(note: Note, as_of: str) -> tuple[bool, str]:
    status = note.meta.get("status", "current").lower()
    if status in ("superseded", "draft", "archived", "retired"):
        return False, f"status={status}"
    if not note.meta.get("source"):
        return False, "no source"
    vf, vt = note.meta.get("valid_from"), note.meta.get("valid_to")
    if vf and as_of < vf:
        return False, f"not valid until {vf}"
    if vt and as_of > vt:
        return False, f"expired {vt}"
    return True, ""


def amount_of(text: str) -> int | None:
    m = AMOUNT_RE.search(text)
    return int(m.group(1).replace(",", "")) if m else None


def applicable(fact: str, amount: int | None) -> bool:
    m = MONEY_RE.search(fact)
    if m is None or amount is None:
        return True
    rel, val = m.group(1), int(m.group(2).replace(",", ""))
    return amount > val if rel in ("over", "above") else amount <= val


def score(fact: str, qt: set[str]) -> int:
    return len(qt & set(toks(fact)))


def file_score(note: Note, qt: set[str], amount: int | None) -> int:
    s = max((score(f, qt) for f in note.facts), default=0)
    s += 2 * len(qt & set(toks(note.name.replace("-", " "))))
    if amount is not None and any(applicable(f, amount) and MONEY_RE.search(f) for f in note.facts):
        s += 2
    return s


def relation_score(fact: str) -> int:
    low = fact.lower()
    return sum(1 for r in RELATIONS if r in low)


def entities(text: str) -> list[str]:
    found = PERSON_RE.findall(text)
    low = text.lower()
    found += [r for r in ROLES if r.lower() in low]
    return found


def run_baseline(notes: list[Note], q: dict, k: int = 5) -> dict:
    qt = set(toks(q["text"]))
    amount = amount_of(q["text"])
    ranked = sorted(notes, key=lambda n: -file_score(n, qt, amount))[:k]
    facts = [(n, f) for n in ranked for f in n.facts]
    return {
        "facts": facts,
        "files": [n.name for n in ranked],
        "text": " ".join(f for _, f in facts),
    }


def run_budget(notes: list[Note], q: dict, budget: int = 3, shortlist: int = 8) -> dict:
    qt = set(toks(q["text"]))
    amount = amount_of(q["text"])
    ranked = sorted(notes, key=lambda n: -file_score(n, qt, amount))[:shortlist]
    pool = [(n, f, score(f, qt)) for n in ranked for f in n.facts]
    pool.sort(key=lambda t: -t[2])
    facts = [(n, f) for n, f, _ in pool[:budget]]
    return {"facts": facts, "files": sorted({n.name for n, _ in facts}), "text": " ".join(f for _, f in facts)}


def run_lane(notes: list[Note], q: dict, budget: int = 3, shortlist: int = 8, max_hops: int = 3) -> dict:
    qt = set(toks(q["text"]))
    amount = amount_of(q["text"])
    as_of = q["as_of"]

    ranked = sorted(notes, key=lambda n: -file_score(n, qt, amount))
    pool: list[tuple[Note, str, int]] = []
    seeds: list[tuple[Note, str, int]] = []
    gated: list[str] = []
    for i, n in enumerate(ranked):
        ok, why = active(n, as_of)
        if not ok:
            gated.append(f"{n.name}: {why}")
            continue
        for f in n.facts:
            if not applicable(f, amount):
                continue
            item = (n, f, score(f, qt))
            pool.append(item)
            if i < shortlist:
                seeds.append(item)

    injected: list[tuple[Note, str, int]] = []
    known: set[str] = set()

    def add(item: tuple[Note, str, int]) -> bool:
        n, f, s = item
        if f in known or len(injected) >= budget:
            return False
        injected.append(item)
        known.add(f)
        return True

    seeds.sort(key=lambda t: (-t[2], -file_score(t[0], qt, amount), -relation_score(t[1])))
    seed = next((t for t in seeds if t[2] > 0), None)
    if seed:
        add(seed)

    hops = []
    used: set[str] = set()
    for _ in range(max_hops):
        if len(injected) >= budget:
            break
        frontier: list[str] = [e for f in [q["text"]] for e in entities(f)]
        for _, f, _ in injected:
            frontier += entities(f)
        ordered: list[str] = []
        seen: set[str] = set()
        for e in frontier:
            if e.lower() in seen:
                continue
            seen.add(e.lower())
            ordered.append(e)
        added = False
        for e in ordered:
            if e.lower() in used:
                continue
            used.add(e.lower())
            cands = [(n, f, s) for n, f, s in pool if f not in known and e.lower() in f.lower()]
            cands.sort(key=lambda t: (-relation_score(t[1]), -t[2]))
            for c in cands:
                if add(c):
                    hops.append(f"{e} -> {c[0].name}")
                    added = True
                    break
            if added:
                break
        if not added:
            break

    return {
        "facts": [(n, f) for n, f, _ in injected],
        "files": sorted({n.name for n, _, _ in injected}),
        "text": " ".join(f for _, f, _ in injected),
        "gated": gated,
        "hops": hops,
    }


def evaluate(q: dict, text: str) -> dict:
    t = norm(text)
    missing = [r for r in q["required"] if norm(r) not in t]
    forbidden = [f for f in q["forbidden"] if norm(f) in t]
    return {"ok": not missing and not forbidden, "missing": missing, "forbidden": forbidden}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent / "fixture"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write", metavar="PATH", help="write a markdown report")
    args = ap.parse_args()

    root = Path(args.root)
    notes = load(root)
    questions = json.loads((root / "questions.json").read_text(encoding="utf-8"))


def run_gate(notes: list[Note], q: dict, budget: int = 3) -> dict:
    """Gate + applicability, no chain: isolates what the validity rules alone buy."""
    qt = set(toks(q["text"]))
    amount = amount_of(q["text"])
    pool = []
    gated: list[str] = []
    for n in notes:
        ok, why = active(n, q["as_of"])
        if not ok:
            gated.append(f"{n.name}: {why}")
            continue
        for f in n.facts:
            if applicable(f, amount):
                pool.append((n, f, score(f, qt)))
    pool.sort(key=lambda t: (-t[2], -relation_score(t[1])))
    facts = [(n, f) for n, f, _ in pool[:budget]]
    return {"facts": facts, "files": sorted({n.name for n, _ in facts}), "text": " ".join(f for _, f in facts), "gated": gated, "hops": []}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent / "fixture"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write", metavar="PATH", help="write a markdown report")
    args = ap.parse_args()

    root = Path(args.root)
    notes = load(root)
    questions = json.loads((root / "questions.json").read_text(encoding="utf-8"))

    arms = {"baseline": run_baseline, "budget": run_budget, "gate": run_gate, "lane": run_lane}
    rows = []
    t0 = time.perf_counter()
    for q in questions:
        row = {"id": q["id"], "question": q["text"], "as_of": q["as_of"], "answer": q["answer"], "arms": {}}
        for name, fn in arms.items():
            res = fn(notes, q)
            ev = evaluate(q, res["text"])
            row["arms"][name] = {
                "ok": ev["ok"],
                "missing": ev["missing"],
                "forbidden": ev["forbidden"],
                "files": len(res["files"]),
                "facts": len(res["facts"]),
                "chars": len(res["text"]),
                "gated": res.get("gated", []),
                "hops": res.get("hops", []),
            }
        rows.append(row)
    elapsed = (time.perf_counter() - t0) * 1000

    summary = {}
    for name in arms:
        rs = [r["arms"][name] for r in rows]
        summary[name] = {
            "pass": sum(1 for r in rs if r["ok"]),
            "forbidden_total": sum(len(r["forbidden"]) for r in rs),
            "files_avg": round(sum(r["files"] for r in rs) / len(rs), 1),
            "facts_avg": round(sum(r["facts"] for r in rs) / len(rs), 1),
            "chars_avg": round(sum(r["chars"] for r in rs) / len(rs)),
        }

    out = {"rows": rows, "summary": summary, "elapsed_ms": round(elapsed, 2), "notes": len(notes)}

    if args.json:
        print(json.dumps(out, indent=2))
    else:
        names = list(arms)
        width = max(len(n) for n in names) + 2
        print(f"{len(notes)} notes · {len(questions)} questions · {elapsed:.1f} ms\n")
        print(f"{'#':<3} {'question':<56} " + " ".join(f"{n:<{width}}" for n in names))
        for r in rows:
            cells = []
            for name in names:
                a = r["arms"][name]
                cells.append("PASS" if a["ok"] else f"FAIL({len(a['forbidden'])}f/{len(a['missing'])}m)")
            print(f"{r['id']:<3} {r['question'][:56]:<56} " + " ".join(f"{c:<{width}}" for c in cells))
        print()
        for name, s in summary.items():
            print(
                f"{name:<9} pass {s['pass']}/{len(rows)} · forbidden {s['forbidden_total']} · "
                f"files {s['files_avg']} · facts {s['facts_avg']} · chars {s['chars_avg']}"
            )

    if args.write:
        names = list(arms)
        lines = [
            "# search-read-lane — PoC results",
            "",
            f"{len(notes)} notes · {len(questions)} questions · {elapsed:.1f} ms",
            "",
            "Evidence-level scoring: an arm passes when the injected facts contain every required",
            "fact and none of the forbidden (superseded / draft / out-of-window) ones.",
            "",
            "| # | Question (as-of) | Gold | " + " | ".join(names) + " |",
            "| :-- | :--- | :--- | " + " | ".join(":---" for _ in names) + " |",
        ]
        for r in rows:
            cells = []
            for name in names:
                a = r["arms"][name]
                if a["ok"]:
                    cells.append(f"PASS · {a['facts']}f/{a['files']}files")
                else:
                    bad = ", ".join(a["forbidden"]) or ", ".join(a["missing"])
                    cells.append(f"**FAIL** · {bad}")
            lines.append(f"| {r['id']} | {r['question']} ({r['as_of']}) | {r['answer']} | " + " | ".join(cells) + " |")
        lines += ["", "## Summary", "", "| arm | pass | forbidden facts injected | files read (avg) | facts injected (avg) | chars (avg) |", "| :-- | --: | --: | --: | --: | --: |"]
        for name, s in summary.items():
            lines.append(
                f"| `{name}` | {s['pass']}/{len(rows)} | {s['forbidden_total']} | {s['files_avg']} | {s['facts_avg']} | {s['chars_avg']} |"
            )
        lines += ["", "## Lane trace", ""]
        for r in rows:
            a = r["arms"]["lane"]
            lines.append(f"- **{r['id']}** — gated: {', '.join(a['gated']) or 'none'}; hops: {', '.join(a['hops']) or 'none'}")
        Path(args.write).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\nwrote {args.write}")

    return 0 if all(r["arms"]["lane"]["ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
