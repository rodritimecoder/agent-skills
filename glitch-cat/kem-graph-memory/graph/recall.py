"""Query the graph: seed entities from the question, walk k hops, return triples."""

import argparse
import os
import re
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("GRAPH_MEMORY_DB", str(ROOT / "graph.db")))

WALK = """
WITH RECURSIVE walk(entity_id, depth) AS (
  SELECT id, 0 FROM entities WHERE id IN ({seeds})
  UNION
  SELECT CASE WHEN r.source_id = w.entity_id
              THEN r.target_id ELSE r.source_id END,
         w.depth + 1
  FROM relations r JOIN walk w
    ON w.entity_id IN (r.source_id, r.target_id)
  WHERE w.depth < ?
)
SELECT e1.name, r.predicate, e2.name, r.source_doc,
       MIN((SELECT MIN(depth) FROM walk WHERE entity_id = r.source_id),
           (SELECT MIN(depth) FROM walk WHERE entity_id = r.target_id)) AS near
FROM relations r
JOIN entities e1 ON e1.id = r.source_id
JOIN entities e2 ON e2.id = r.target_id
WHERE r.source_id IN (SELECT entity_id FROM walk)
  AND r.target_id IN (SELECT entity_id FROM walk)
ORDER BY near
"""


def _parse_ts(value) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    else:
        text = str(value).strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            dt = datetime.fromisoformat(text).replace(tzinfo=timezone.utc)
        else:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_stale(stale_after, now=None) -> bool:
    if stale_after is None or str(stale_after).strip() == "":
        return False
    try:
        when = _parse_ts(stale_after)
    except (TypeError, ValueError):
        return True
    try:
        current = _parse_ts(now) if now is not None else datetime.now(timezone.utc)
    except (TypeError, ValueError):
        current = datetime.now(timezone.utc)
    return current >= when


@dataclass
class Facts:
    triples: list
    notes: list
    stale: list = field(default_factory=list)
    ms: float = 0.0

    def as_text(self) -> str:
        header = f"memory: {len(self.triples)} facts recalled in {self.ms:.0f} ms"
        if not self.triples:
            return header + "\n(no memory matches for this prompt)"
        width = max(len(f"{s} --[{p}]--> {t}") for s, p, t, _ in self.triples)
        lines = [
            f"{f'{s} --[{p}]--> {t}':<{width}}   ({doc})"
            for s, p, t, doc in self.triples
        ]
        text = header + "\n\n" + "\n".join(lines)
        if self.notes:
            text += "\n\nwhere:\n" + "\n".join(
                f"  {name}: {desc}" for name, desc in self.notes
            )
        if self.stale:
            text += "\n\nstale — check again:\n" + "\n".join(
                f"  {name}: stale_after {when}" for name, when in self.stale
            )
        return text


def _seeds(db: sqlite3.Connection, question: str) -> list:
    q = question.lower()
    found = {}
    rows = list(db.execute("SELECT id, name FROM entities"))
    rows += list(db.execute("SELECT entity_id, alias FROM aliases"))
    for eid, text in rows:
        if re.search(rf"\b{re.escape(text.lower())}\b", q):
            found[eid] = True
    return list(found)


def recall(question: str, hops: int = 3, top_k: int = 8, db_path: Path = DB, now=None) -> Facts:
    started = time.perf_counter()
    db_path = Path(db_path)
    if not db_path.exists():
        return Facts([], [], [], (time.perf_counter() - started) * 1000)
    db = sqlite3.connect(db_path)
    try:
        seeds = _seeds(db, question)
        if not seeds:
            return Facts([], [], [], (time.perf_counter() - started) * 1000)
        marks = ",".join("?" * len(seeds))
        rows = db.execute(WALK.format(seeds=marks), (*seeds, hops)).fetchall()
        triples = [(s, p, t, doc) for s, p, t, doc, _ in rows[:top_k]]
        names = {n for s, _, t, _ in triples for n in (s, t)}
        notes = []
        stale = []
        if names:
            marks = ",".join("?" * len(names))
            entity_rows = db.execute(
                f"SELECT name, description, stale_after FROM entities WHERE name IN ({marks}) ORDER BY name",
                (*names,),
            ).fetchall()
            for name, description, stale_after in entity_rows:
                if description:
                    notes.append((name, description))
                if is_stale(stale_after, now):
                    stale.append((name, stale_after))
        return Facts(triples, notes, stale, (time.perf_counter() - started) * 1000)
    finally:
        db.close()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Query knowledge graph using deterministic k-hop SQL walk")
    parser.add_argument("question", nargs="*", help="Question to query memory with")
    parser.add_argument("--db", default=str(DB), help="Path to graph SQLite database")
    parser.add_argument("--hops", type=int, default=3, metavar="N", help="Max graph traversal hops (default: 3)")
    parser.add_argument("--top-k", type=int, default=8, metavar="N", help="Max facts to return (default: 8)")
    parser.add_argument("--now", default=None, help="RFC 3339 time used for stale_after checks")
    args = parser.parse_args()
    question = " ".join(args.question) or "what do we know?"
    facts = recall(question, hops=args.hops, top_k=args.top_k, db_path=Path(args.db), now=args.now)
    print(facts.as_text())


if __name__ == "__main__":
    main()
