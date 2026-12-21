"""Build the optional RAG index: chunks on headings, keywords and BGE vectors."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import struct
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = Path(os.environ.get("RAG_DB_PATH", str(HERE / "rag.db")))
CHUNK_BUDGET = 1600
SKIP_DIRS = {".git", "node_modules", "__pycache__"}
EMBEDDING_URL = os.environ.get("EMBEDDING_URL", "http://127.0.0.1:8084/v1/embeddings")

sys.path.insert(0, str(HERE.parent / "graph"))
from okf import is_current_status, is_okf_bundle, parse_frontmatter

SCHEMA = """
DROP TABLE IF EXISTS chunks;
DROP TABLE IF EXISTS chunks_fts;
DROP TABLE IF EXISTS vectors;
DROP TABLE IF EXISTS meta;
CREATE TABLE chunks (
    id INTEGER PRIMARY KEY,
    file TEXT NOT NULL,
    section TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    text TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'chunk'
);
CREATE VIRTUAL TABLE chunks_fts USING fts5(text, file, section);
CREATE TABLE vectors (id INTEGER PRIMARY KEY, vec BLOB NOT NULL);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class EmbeddingError(RuntimeError):
    pass


def probe_embedding(endpoint=EMBEDDING_URL, timeout=30):
    req = urllib.request.Request(
        endpoint,
        data=json.dumps({"input": ["dimension probe"]}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    items = data.get("data") or []
    if not items:
        raise EmbeddingError(f"{endpoint} returned no vectors")
    model = data.get("model") or endpoint
    return model, len(items[0]["embedding"])


def embed_one(text, endpoint=EMBEDDING_URL, timeout=30, floor=200):
    limit = len(text)
    while True:
        payload = json.dumps({"input": text[:limit]}).encode("utf-8")
        req = urllib.request.Request(
            endpoint, data=payload, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))["data"][0]["embedding"]
        except Exception:
            if limit <= floor:
                raise
            limit = max(floor, limit // 2)


def get_embeddings(texts, endpoint=EMBEDDING_URL, batch_size=8):
    out: list = [None] * len(texts)
    total = len(texts)
    for start in range(0, total, batch_size):
        idx = list(range(start, min(start + batch_size, total)))
        batch = [texts[j][:1100] for j in idx]
        payload = json.dumps({"input": batch}).encode("utf-8")
        req = urllib.request.Request(
            endpoint, data=payload, headers={"Content-Type": "application/json"}
        )
        batched = False
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                items = sorted(
                    json.loads(resp.read().decode("utf-8"))["data"],
                    key=lambda x: x.get("index", 0),
                )
            if len(items) == len(idx):
                for pos, item in zip(idx, items):
                    out[pos] = item["embedding"]
                batched = True
        except Exception:
            pass
        if not batched:
            for j in idx:
                try:
                    out[j] = embed_one(texts[j], endpoint)
                except Exception as exc:
                    print(f"  skipped chunk {j}: {exc}")
        if (start // batch_size) % 25 == 0 or start + batch_size >= total:
            print(f"embedded {min(start + batch_size, total)}/{total} chunks...")
    return out, sum(1 for v in out if v is None)


def note_files(corpus):
    root = Path(corpus).resolve()
    starter = HERE.parent.resolve()
    skip_starter = starter != root and root in starter.parents
    out = []
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root)
        if any(part.startswith(".") or part in SKIP_DIRS for part in rel.parts):
            continue
        try:
            path.resolve().relative_to(root)
        except ValueError:
            continue
        if skip_starter and (starter == path.parent or starter in path.parents):
            continue
        out.append(path)
    return out


def sections(lines):
    out = []
    heading, start = None, 0
    for i, line in enumerate(lines):
        if re.match(r"^#{1,3} ", line):
            if i > start or heading is not None:
                out.append((heading, start, i))
            heading, start = line.lstrip("# ").strip(), i
    out.append((heading, start, len(lines)))
    return [(h, s, e) for h, s, e in out if any(l.strip() for l in lines[s:e])]


FRONT_MATTER_FENCE = "---"


def body_lines(lines):
    if not lines or lines[0].strip() != FRONT_MATTER_FENCE:
        return lines, 0
    for i in range(1, len(lines)):
        if lines[i].strip() == FRONT_MATTER_FENCE:
            return lines[i + 1 :], i + 1
    return lines, 0


def chunk_file(path):
    lines, offset = body_lines(path.read_text(encoding="utf-8").splitlines())
    packed = []
    for heading, s, e in sections(lines):
        text = "\n".join(lines[s:e]).strip()
        title = heading or path.stem
        if len(text) <= CHUNK_BUDGET:
            packed.append((title, s + 1 + offset, e + offset, text))
            continue
        buf, buf_start = [], s
        for i in range(s, e):
            buf.append(lines[i])
            if sum(len(l) + 1 for l in buf) >= CHUNK_BUDGET:
                packed.append((title, buf_start + 1 + offset, i + 1 + offset, "\n".join(buf).strip()))
                buf, buf_start = [], i + 1
        if any(l.strip() for l in buf):
            packed.append((title, buf_start + 1 + offset, e + offset, "\n".join(buf).strip()))
    return packed


def okf_skip_reason(path: Path, okf: bool) -> str | None:
    if not okf:
        return None
    if path.name in ("index.md", "log.md"):
        return "reserved"
    try:
        fm, _ = parse_frontmatter(path)
    except ValueError:
        return "malformed"
    if not fm or not str(fm.get("type") or "").strip():
        return "not-concept"
    if not is_current_status(fm.get("status")):
        return "inactive"
    return None


def utf8_out():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main():
    utf8_out()
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True, help="Markdown corpus or OKF bundle directory")
    ap.add_argument("--okf", action="store_true", help="Force OKF bundle filtering even without a root index")
    ap.add_argument("--db", default=str(DB), help="Output RAG SQLite database path")
    args = ap.parse_args()
    corpus = Path(args.corpus)
    db_path = Path(args.db)
    if not corpus.is_dir():
        sys.exit(f"corpus not found: {corpus} — index left untouched")

    files = note_files(corpus)
    if not files:
        sys.exit(f"no markdown found under {corpus} — index left untouched")

    okf = args.okf or is_okf_bundle(corpus)
    docs = []
    skipped = {}
    indexed_files = 0
    root = corpus.resolve()
    for path in files:
        reason = okf_skip_reason(path, okf)
        if reason:
            skipped[reason] = skipped.get(reason, 0) + 1
            continue
        rel = path.relative_to(root).as_posix()
        chunks = chunk_file(path)
        if chunks:
            indexed_files += 1
        for section, s, e, text in chunks:
            label = f"[{rel} § {section}]"
            docs.append((label + "\n" + text, (rel, section, s, e, text, "chunk")))

    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(db_path)
    try:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO meta VALUES ('corpus', ?)", (str(root),))
        chunk_ids = []
        for embed_text, row in docs:
            cur = db.execute(
                "INSERT INTO chunks (file, section, start_line, end_line, text, kind) VALUES (?,?,?,?,?,?)",
                row,
            )
            chunk_ids.append(cur.lastrowid)
            db.execute(
                "INSERT INTO chunks_fts (rowid, text, file, section) VALUES (?,?,?,?)",
                (cur.lastrowid, embed_text, row[0], row[1]),
            )

        model_line = "keyword only (embedding endpoint unavailable)"
        model_name, dim, vecs, skipped_embed, n_vec = "none", 0, [], 0, 0
        try:
            model_name, dim = probe_embedding()
            vecs, skipped_embed = get_embeddings([t for t, _ in docs])
        except Exception as exc:
            print(f"warning: embedding leg unavailable ({exc}); indexing keyword only")
            model_name, dim, vecs, skipped_embed = "none", 0, [], 0
        for chunk_id, vec in zip(chunk_ids, vecs):
            if vec is None:
                continue
            norm = sum(x * x for x in vec) ** 0.5 or 1.0
            blob = struct.pack(f"{len(vec)}f", *(x / norm for x in vec))
            db.execute("INSERT INTO vectors (id, vec) VALUES (?,?)", (chunk_id, blob))
            n_vec += 1
        if n_vec:
            note = f", {skipped_embed} chunk(s) unembedded" if skipped_embed else ""
            model_line = f"model {model_name} ({dim}d) + keyword sqlite fts5 via {EMBEDDING_URL}{note}"
        else:
            model_line = "keyword only sqlite fts5 (embedding leg off); index has no vectors"
        db.execute("INSERT INTO meta VALUES ('embedding_endpoint', ?)", (EMBEDDING_URL,))
        db.execute("INSERT INTO meta VALUES ('embedding_model', ?)", (model_name,))
        db.execute("INSERT INTO meta VALUES ('embedding_dim', ?)", (str(dim),))
        db.execute("INSERT INTO meta VALUES ('embedding_vectors', ?)", (str(n_vec),))
        db.commit()
    finally:
        db.close()
    skip_line = ""
    if skipped:
        skip_line = " (" + ", ".join(f"{k}: {v}" for k, v in sorted(skipped.items())) + " skipped)"
    print(f"indexed {indexed_files} files under {root}, {len(docs)} chunks{skip_line}")
    print(model_line)


if __name__ == "__main__":
    main()
