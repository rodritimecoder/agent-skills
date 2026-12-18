#!/usr/bin/env python3
"""Ripgrep retrieval core for the vectorless skill catalog.

Slice 2 of vectorless-skill-search. Reads the static skill catalog JSONL
(one {"name","description","path"} object per line) and returns the top-k
entries whose name+description match the query terms.

ripgrep does the substring scan against the JSONL (superset recall, never a
miss on a true name/description hit); a pure-Python scorer then computes
precision and ordering with no rg dependency. The empty result is the
abstain signal consumed by the agent arm.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Sequence, Tuple


def _find_rg() -> str:
    pi_rg = Path.home() / ".pi" / "agent" / "bin" / "rg"
    if pi_rg.is_file():
        return str(pi_rg)
    found = shutil.which("rg")
    if found:
        return str(Path(found).resolve())
    return "/usr/bin/rg"


RG_BIN = _find_rg()

# Filler and stopwords that carry no retrieval signal. Content words and
# punctuation-bearing tokens (--vulkan, FTS5, SKILL.md, rm -rf) are kept.
STOPWORDS: frozenset = frozenset({
    "a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for",
    "with", "by", "from", "as", "is", "are", "was", "were", "be", "been",
    "do", "does", "did", "have", "has", "had", "can", "could", "should",
    "would", "will", "shall", "may", "might", "must", "i", "you", "he",
    "she", "it", "we", "they", "me", "him", "her", "us", "them", "my",
    "your", "his", "its", "our", "their", "this", "that", "these", "those",
    "what", "which", "when", "where", "who", "whom", "why", "how",
    "please", "help", "need", "want", "use", "using", "used", "via",
    "get", "got", "about", "into", "than", "then", "there", "here",
    "just", "only", "also", "very", "really", "make", "makes", "made",
})


def heuristic_term_extract(query: str) -> List[str]:
    """Drop stopwords/filler; keep content words and punctuation-bearing tokens."""
    terms: List[str] = []
    for token in query.split():
        if token.lower() in STOPWORDS:
            continue
        if token:
            terms.append(token)
    return terms


def _entry_text(entry: Dict) -> str:
    name = str(entry.get("name") or "")
    desc = str(entry.get("description") or "")
    return name + " " + desc


def score_entry(entry: Dict, terms: Sequence[str]) -> Tuple[int, Tuple[int, ...]]:
    """Pure scorer with no rg dependency.

    Returns ``(matched_count, sorted_match_positions)`` where matched_count is
    the number of distinct query terms found (case-insensitively) in the
    entry's name+description, and the positions are the earliest occurrence of
    each matched term, ascending. Name matches sort before description matches
    because the name precedes the description in the combined text.
    """
    text = _entry_text(entry)
    positions: List[int] = []
    for term in terms:
        if not term:
            continue
        match = re.search(re.escape(term), text, re.IGNORECASE)
        if match is not None:
            positions.append(match.start())
    positions.sort()
    return (len(positions), tuple(positions))


def _matched_terms(entry: Dict, terms: Sequence[str]) -> List[str]:
    text = _entry_text(entry)
    return [t for t in terms if t and re.search(re.escape(t), text, re.IGNORECASE)]


def _safe_load(line: str) -> Dict | None:
    try:
        obj = json.loads(line)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    return obj


def search(
    terms: Sequence[str],
    catalog_path: Path,
    top_k: int = 5,
) -> List[Dict]:
    """Return ``[{"skill","path","matches","score"}]`` sorted best-first.

    An empty list means no query term matched any entry: that is the abstain
    signal for the caller.
    """
    terms = [t for t in terms if t]
    if not terms:
        return []

    argv: List[str] = [
        RG_BIN,
        "--no-config",
        "-i",
        "-F",
        "--no-heading",
        "--no-filename",
        "--no-line-number",
    ]
    for term in terms:
        argv.extend(["-e", term])
    argv.extend(["--", str(catalog_path)])

    proc = subprocess.run(argv, capture_output=True, text=True)
    if proc.returncode == 1:  # rg: no matches found -> abstain
        return []
    if proc.returncode != 0:
        raise RuntimeError(
            f"rg exited {proc.returncode}: {(proc.stderr or '').strip()}"
        )

    scored: List[Tuple[int, Tuple[int, ...], Dict, List[str]]] = []
    for line in proc.stdout.splitlines():
        entry = _safe_load(line.strip())
        if entry is None:
            continue
        score, positions = score_entry(entry, terms)
        if score == 0:
            continue
        scored.append((score, positions, entry, _matched_terms(entry, terms)))

    scored.sort(key=lambda row: (-row[0], row[1]))

    return [
        {
            "skill": entry.get("name", ""),
            "name": entry.get("name", ""),
            "description": entry.get("description", ""),
            "path": entry.get("path", ""),
            "matches": matched,
            "score": score,
        }
        for score, _positions, entry, matched in scored[:top_k]
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="rg_retrieve",
        description="Retrieve matching skills from the static catalog JSONL.",
    )
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--query", required=True)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument(
        "--terms",
        help="comma-separated explicit terms (bypass heuristic extraction)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON output to stdout (default)",
    )
    args = parser.parse_args(argv)

    if args.terms is not None:
        terms = [t for t in args.terms.split(",") if t]
    else:
        terms = heuristic_term_extract(args.query)

    results = search(terms, args.catalog, args.top_k)
    print(json.dumps({
        "results": results,
        "abstain": len(results) == 0,
        "terms": terms,
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
