#!/usr/bin/env python3
"""graph_memory.py — unified CLI for OKF graph memory, hook recall, optional RAG and viz."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
RAG_DIR = SKILL_DIR / "rag"
GRAPH_DIR = SKILL_DIR / "graph"


def _drive_root() -> Path:
    env = os.environ.get("AI_ROOT")
    if env:
        return Path(env).expanduser()
    for parent in Path(__file__).resolve().parents:
        if (parent / "models").is_dir() and (parent / "sh").is_dir():
            return parent
    return Path("/run/media/rodri/AI")


DRIVE = _drive_root()
DEFAULT_CORPUS = os.environ.get("GRAPH_MEMORY_CORPUS", str(DRIVE / "creator-vault"))


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="graph-memory",
        description="Deterministic OKF knowledge graph memory, hook recall, optional RAG and viz",
    )
    sub = parser.add_subparsers(dest="action", required=True)

    p_build = sub.add_parser("build-graph", aliases=["build"], help="Build a deterministic SQLite graph from an OKF bundle or legacy extraction JSONs")
    p_build.add_argument("--db", default=str(SKILL_DIR / "graph.db"), help="Output SQLite database path")
    p_build.add_argument("--okf", default=None, help="OKF v0.3 bundle directory")
    p_build.add_argument("--extraction", default=None, help="Legacy extraction JSONs directory")
    p_build.add_argument("--schema", default=str(GRAPH_DIR / "schema.sql"), help="Path to schema.sql")

    p_recall = sub.add_parser("recall", help="Deterministic k-hop SQL walk over graph knowledge")
    p_recall.add_argument("question", nargs="*", help="Question to seed entities and traverse facts")
    p_recall.add_argument("--db", default=str(SKILL_DIR / "graph.db"), help="Path to graph SQLite database")
    p_recall.add_argument("--hops", type=int, default=3, metavar="N", help="Max traversal depth (default: 3)")
    p_recall.add_argument("--top-k", type=int, default=8, metavar="N", help="Max facts returned (default: 8)")
    p_recall.add_argument("--now", default=None, help="RFC 3339 time used for stale_after checks")

    sub.add_parser("hook", help="Run the UserPromptSubmit graph recall hook from stdin")
    sub.add_parser("rag-hook", help="Run the optional RAG prompt hook from stdin")

    p_search = sub.add_parser("search", help="Search the RAG index via hybrid BM25 + vector reciprocal rank fusion")
    p_search.add_argument("query", nargs="+", help="Query string")
    p_search.add_argument("--table", "-t", action="store_true", help="Render search results as Markdown table")
    p_search.add_argument("--json", action="store_true", help="Output results as JSON")
    p_search.add_argument("--project", "-p", help="Comma-separated fields to project")
    p_search.add_argument("--limit", "-n", type=int, default=3, metavar="LIMIT", help="Max hits (default: 3)")
    p_search.add_argument("--out", "-o", help="Buffer full hits to a file and emit a table receipt")
    p_search.add_argument("--db", default=None, help="RAG SQLite database path")
    p_search.add_argument("--no-autostart", action="store_true", help="Do not start the embedding slot if down")

    p_index = sub.add_parser("index", help="Build the optional RAG index from an OKF bundle or markdown corpus")
    p_index.add_argument("--okf", default=None, help="OKF v0.3 bundle directory")
    p_index.add_argument("--corpus", default=None, help="Markdown corpus directory (default: creator vault)")
    p_index.add_argument("--db", default=None, help="Output RAG SQLite database path")

    p_viz = sub.add_parser("viz", help="Render graph.db to self-contained HTML")
    p_viz.add_argument("--db", default=str(SKILL_DIR / "graph.db"), help="Graph SQLite database path")
    p_viz.add_argument("--out", default=None, help="Output HTML path")
    p_viz.add_argument("--name", default="kem-graph-memory", help="Display title")

    args = parser.parse_args()

    if args.action in ("build-graph", "build"):
        cmd = [sys.executable, str(GRAPH_DIR / "build_graph.py"), "--db", args.db, "--schema", args.schema]
        if args.okf:
            cmd += ["--okf", args.okf]
        if args.extraction:
            cmd += ["--extraction", args.extraction]
        sys.exit(subprocess.run(cmd).returncode)
    if args.action == "recall":
        cmd = [
            sys.executable,
            str(GRAPH_DIR / "recall.py"),
            " ".join(args.question),
            "--db",
            args.db,
            "--hops",
            str(args.hops),
            "--top-k",
            str(args.top_k),
        ]
        if args.now:
            cmd += ["--now", args.now]
        sys.exit(subprocess.run(cmd).returncode)
    if args.action == "hook":
        sys.exit(subprocess.run([sys.executable, str(GRAPH_DIR / "recall_hook.py")]).returncode)
    if args.action == "rag-hook":
        sys.exit(subprocess.run([sys.executable, str(RAG_DIR / "recall_hook.py")]).returncode)
    if args.action == "search":
        cmd = [sys.executable, str(RAG_DIR / "search.py"), *args.query]
        for flag in ("table", "json", "no_autostart"):
            if getattr(args, flag):
                cmd.append("--" + flag.replace("_", "-"))
        for flag in ("project", "limit", "out", "db"):
            value = getattr(args, flag)
            if value is not None:
                cmd += ["--" + flag, str(value)]
        sys.exit(subprocess.run(cmd).returncode)
    if args.action == "index":
        if args.okf and args.corpus:
            parser.error("index: --okf and --corpus are mutually exclusive")
        corpus = args.okf or args.corpus or DEFAULT_CORPUS
        cmd = [sys.executable, str(RAG_DIR / "build_index.py"), "--corpus", corpus]
        if args.okf:
            cmd.append("--okf")
        if args.db:
            cmd += ["--db", args.db]
        sys.exit(subprocess.run(cmd).returncode)
    if args.action == "viz":
        cmd = [sys.executable, str(GRAPH_DIR / "viz.py"), "--db", args.db, "--name", args.name]
        if args.out:
            cmd += ["--out", args.out]
        sys.exit(subprocess.run(cmd).returncode)


if __name__ == "__main__":
    main()
