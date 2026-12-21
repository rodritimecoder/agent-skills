import argparse
import json
import sqlite3
from pathlib import Path

from okf import build_okf, entity_id, normalise

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "graph.db"
DEFAULT_SCHEMA = ROOT / "graph" / "schema.sql"
DEFAULT_EXTRACTION = ROOT / "extraction"


def build(db_path: Path = DEFAULT_DB, schema_path: Path = DEFAULT_SCHEMA, extraction_dir: Path = DEFAULT_EXTRACTION) -> None:
    db_path = Path(db_path)
    schema_path = Path(schema_path)
    extraction_dir = Path(extraction_dir)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)
    db = sqlite3.connect(db_path)
    try:
        db.executescript(schema_path.read_text(encoding="utf-8"))
        files = sorted(extraction_dir.glob("*.json"))
        docs = [json.loads(f.read_text(encoding="utf-8")) for f in files]
        for doc in docs:
            for node in doc["nodes"]:
                db.execute(
                    "INSERT OR IGNORE INTO entities (id, name, type, description, source_doc, stale_after) "
                    "VALUES (?,?,?,?,?,?)",
                    (
                        entity_id(node["type"], node["name"]),
                        node["name"],
                        node["type"],
                        node.get("description", ""),
                        doc["source_doc"],
                        None,
                    ),
                )
        by_name = {
            normalise(name): eid
            for eid, name in db.execute("SELECT id, name FROM entities")
        }
        skipped = []
        for doc in docs:
            for edge in doc["edges"]:
                source = by_name.get(normalise(edge["source"]))
                target = by_name.get(normalise(edge["target"]))
                if source and target:
                    db.execute(
                        "INSERT INTO relations (source_id, target_id, predicate, source_doc) VALUES (?,?,?,?)",
                        (source, target, edge["predicate"], doc["source_doc"]),
                    )
                else:
                    skipped.append((doc["source_doc"], edge))
            for alias in doc.get("aliases", []):
                eid = by_name.get(normalise(alias["entity"]))
                if eid:
                    db.execute(
                        "INSERT INTO aliases (entity_id, alias) VALUES (?,?)",
                        (eid, alias["alias"]),
                    )
        db.commit()
        counts = {
            table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("entities", "relations", "aliases")
        }
    finally:
        db.close()
    print(
        f"built {db_path.name}: {counts['entities']} entities, "
        f"{counts['relations']} relations, {counts['aliases']} aliases "
        f"from {len(files)} docs"
    )
    for doc_name, edge in skipped:
        print(
            f"  skipped edge in {doc_name}: "
            f"{edge['source']} --[{edge['predicate']}]--> {edge['target']} (unknown endpoint)"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build deterministic SQLite knowledge graph from OKF bundle or extracted JSONs")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Path to output SQLite db")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA), help="Path to schema.sql")
    parser.add_argument("--extraction", default=None, help="Path to legacy extraction JSONs directory")
    parser.add_argument("--okf", default=None, help="Path to OKF v0.3 bundle directory")
    args = parser.parse_args()
    if args.okf and args.extraction:
        parser.error("--okf and --extraction are mutually exclusive")
    if args.okf:
        counts, inactive, warnings = build_okf(Path(args.db), Path(args.schema), Path(args.okf))
        print(
            f"built {Path(args.db).name} from OKF: {counts['entities']} entities, "
            f"{counts['relations']} relations, {counts['aliases']} aliases "
            f"({inactive} inactive concept(s) excluded)"
        )
        for warning in warnings:
            print(f"  warning: {warning}")
        return
    build(Path(args.db), Path(args.schema), Path(args.extraction) if args.extraction else DEFAULT_EXTRACTION)


if __name__ == "__main__":
    main()
