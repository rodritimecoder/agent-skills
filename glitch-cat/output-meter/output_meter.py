#!/usr/bin/env python3
"""output_meter - advisory filler-invariant meter and feedback loop.

Mechanism (vault: kem_glitch/artefacts/13_ste_tested, reel DclKZARteCP):
    "Stop hook: score the reply that just finished and write one line to
     meter.log, beside this file. Never blocks, prints nothing."  (meter.py)
    "A regex pass, not a grammar parser: the same for every reply."
    "Every reply scored and fed into the next one." ... "That is enforcement."

Design:
    * SCORING IS A PURE FUNCTION. It counts named filler invariants (regexes),
      never raw length. Length is reported as metadata, never added to score.
    * THE LOOP IS OPT-IN. A marker file is required; default off. The OpenCode
      plugin is the only producer of per-session scores; the next context hook
      injects the violations. Advisory only - never blocks, never overrules.
    * CREATIVE WRITING IS EXCLUDED ("creative writing, marketing copy, anything
      where the voice is the point." - artefact 13 notes).

CLI (machine-readable JSON on stdout, fail-open):
    python3 output_meter.py score   [--text TXT | --file PATH | --text-file -] [--json]
    python3 output_meter.py probe                  # control gate: slop>0, clean==0
    python3 output_meter.py invariants             # list invariant names
    python3 output_meter.py idle   --session ID --root DIR [--text-file - | --text TXT] [--path PATH]
    python3 output_meter.py context --session ID --root DIR
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Named filler invariants. Each entry is a specific pattern, NOT a length rule.
# Mirrors artefact 13's meter.py regex pass (slop list, banned modals, -ing
# clauses, Latin abbreviations, synonym rotation) plus a short filler-phrase
# list. Score = total hits; length is metadata only.
# ---------------------------------------------------------------------------
INVARIANTS = {
    "slop_word": re.compile(
        r"\b(simply|seamlessly|effortlessly|robust|leverag\w*|utiliz\w*|"
        r"comprehensive|powerful|blazingly|streamlin\w*|facilitat\w*|"
        r"performant|plethora|myriad|delve|crucial|pivotal)\b",
        re.I,
    ),
    "filler_phrase": re.compile(
        r"(as an ai language model|i hope this helps|great question|"
        r"let's dive in|in conclusion|it's important to note|"
        r"it's worth noting|that being said|certainly|of course|"
        r"i'd be happy to|happy to help|without further ado)",
        re.I,
    ),
    "hedge": re.compile(
        r"\b(i think|i believe|i guess|perhaps|maybe|arguably|essentially|"
        r"basically|somewhat|kind of|sort of|it seems|one could argue)\b",
        re.I,
    ),
    "banned_modal": re.compile(r"\b(should|would|may|might|could)\b", re.I),
    "ing_clause": re.compile(
        r",\s*(mak|allow|enabl|ensur|highlight|creat|provid|offer|help|"
        r"reduc|improv|lead|caus|result)ing\b",
        re.I,
    ),
    "latin_abbrev": re.compile(r"\b(e\.g\.|i\.e\.|etc\.?)(?=[\s,)]|$)", re.I),
    "synonym_rotation": re.compile(
        r"\b(check|verify|confirm|validate|ensure)\w*\b", re.I
    ),
    "exclamation_stack": re.compile(r"!{2,}"),
    "trailing_offer": re.compile(
        r"(let me know if you have any (questions|thoughts)|"
        r"feel free to ask|happy to help further)",
        re.I,
    ),
}

# Code / markdown scaffolding is not prose: do not score it (artefact 13 does
# the same with strip_code so the counter stays "the same for every reply").
_SLOP_CODE = re.compile(r"```.*?```", re.S)
_SLOP_INLINE = re.compile(r"`[^`\n]+`")
_SLOP_URL = re.compile(r"https?://\S+")
_SLOP_HEAD = re.compile(r"^#+\s.*$", re.M)

# Loop configuration. All overridable by env so tests can isolate a temp root.
MARKER_NAME = "OUTPUT_METER_MARKER"          # override the marker filename
MARKER_DEFAULT = ".output-meter-enabled"     # required marker; default off
CREATIVE_MARKER = ".output-meter-creative"   # marks a creative-writing root
SESSION_REL = ".output-meter/sessions"       # per-session score store, under root
MAX_INJECT_ITEMS = 5

CREATIVE_SEGMENTS = {
    "creative", "creative-writing", "writing", "writer", "writers",
    "fiction", "novel", "novels", "story", "stories", "poetry", "poem",
    "prose", "screenplay", "script", "scripts", "draft", "drafts",
    "marketing", "copy", "copywriting", "blog-post", "blogpost",
}

# Control-probe fixtures. Deliberately disjoint so the gate can actually fail.
SLOPPY_SAMPLE = (
    "Certainly! I'd be happy to help. It's important to note that this is a "
    "robust, comprehensive solution. Simply leverage our powerful framework "
    "to seamlessly streamline the process. I hope this helps - let me know "
    "if you have any questions."
)
CLEAN_SAMPLE = (
    "The build passed. Three tests failed on the parser and I fixed the "
    "off-by-one error in tokenize()."
)


# ---------------------------------------------------------------------------
# Pure scoring
# ---------------------------------------------------------------------------
def _strip_code(text):
    text = _SLOP_CODE.sub(" ", text)
    text = _SLOP_INLINE.sub(" CODESPAN ", text)
    text = _SLOP_URL.sub(" URL ", text)
    return _SLOP_HEAD.sub(" ", text)


def lint(text):
    """Score named filler invariants in `text`.

    Returns a dict. `score` is the sum of invariant hits only; `words` and
    `sentences` are metadata and never influence the score.
    """
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    body = _strip_code(text)
    hits = {}
    for name, rx in INVARIANTS.items():
        if name == "synonym_rotation":
            stems = {m.group(1).lower().rstrip("s") for m in rx.finditer(body)}
            n = max(0, len(stems) - 1)
        else:
            n = len(rx.findall(body))
        if n:
            hits[name] = n
    words = len(body.split())
    sentences = len([p for p in re.split(r"(?<=[.!?])\s+", body) if p.strip()])
    return {
        "score": sum(hits.values()),
        "violations": hits,
        "top": sorted(hits, key=lambda k: (-hits[k], k)),
        "words": words,
        "sentences": sentences,
        "invariants": list(INVARIANTS),
    }


def probe():
    """Kem control probe: seeded slop must score > 0, clean reply exactly 0."""
    sloppy = lint(SLOPPY_SAMPLE)["score"]
    clean = lint(CLEAN_SAMPLE)["score"]
    return {
        "slop_score": sloppy,
        "clean_score": clean,
        "pass": bool(sloppy > 0 and clean == 0),
    }


# ---------------------------------------------------------------------------
# Opt-in gate + creative-writing exclusion
# ---------------------------------------------------------------------------
def marker_enabled(root=None):
    root = Path(root) if root else Path.cwd()
    name = os.environ.get(MARKER_NAME) or MARKER_DEFAULT
    return (root / name).is_file()


def is_creative(path=None, root=None):
    if root and (Path(root) / CREATIVE_MARKER).is_file():
        return True
    if path:
        parts = {p.lower() for p in re.split(r"[/\\]", str(path)) if p}
        if parts & CREATIVE_SEGMENTS:
            return True
    return False


# ---------------------------------------------------------------------------
# Per-session score store (the OpenCode plugin delegates to these exact funcs)
# ---------------------------------------------------------------------------
def _session_path(session_id, root):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(session_id)) or "unknown"
    return Path(root) / SESSION_REL / f"{safe}.json"


def write_session_score(session_id, row, root=None):
    root = Path(root) if root else Path.cwd()
    path = _session_path(session_id, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "session_id": str(session_id),
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "score": int(row.get("score", 0)),
        "violations": dict(row.get("violations", {})),
        "top": list(row.get("top", [])),
    }
    path.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")
    return str(path)


def read_session_score(session_id, root=None):
    root = Path(root) if root else Path.cwd()
    path = _session_path(session_id, root)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def context_injection(session_id, root=None, max_items=MAX_INJECT_ITEMS):
    """Text for the next context hook. Empty string when nothing to say."""
    row = read_session_score(session_id, root)
    if not row:
        return ""
    violations = row.get("violations") or {}
    if not violations:
        return ""
    order = row.get("top") or sorted(violations, key=lambda k: (-violations[k], k))
    lines = ["## Output meter advisory (your last reply)"]
    for name in order[:max_items]:
        if name in violations:
            lines.append("- %s: %d" % (name, violations[name]))
    lines.append("Avoid these next reply. Advisory only - your call.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Loop entry points (called by the plugin; marker-gated and fail-closed on off)
# ---------------------------------------------------------------------------
def idle(session_id, text, root=None, path=None):
    """session.idle: score the just-finished reply, write per-session score."""
    root = Path(root) if root else Path.cwd()
    if not marker_enabled(root):
        return {"skipped": "no_marker"}
    if is_creative(path=path, root=root):
        return {"skipped": "creative"}
    if not isinstance(text, str) or not text.strip():
        return {"skipped": "empty"}
    row = lint(text)
    dest = write_session_score(session_id, row, root)
    return {"written": dest, "score": row["score"], "violations": row["violations"]}


def context(session_id, root=None):
    """Next-context hook: return violations from the last scored reply."""
    root = Path(root) if root else Path.cwd()
    if not marker_enabled(root):
        return {"injection": "", "skipped": "no_marker"}
    return {"injection": context_injection(session_id, root)}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _read_text(args):
    if getattr(args, "text", None) is not None:
        return args.text
    target = getattr(args, "text_file", None)
    if target == "-":
        return sys.stdin.read()
    if target:
        return Path(target).read_text(encoding="utf-8", errors="replace")
    path = getattr(args, "file", None)
    if path:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    return sys.stdin.read()


def build_parser():
    p = argparse.ArgumentParser(prog="output_meter")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("score", help="score text for named filler invariants")
    src = s.add_mutually_exclusive_group()
    src.add_argument("--text")
    src.add_argument("--file")
    src.add_argument("--text-file", help="path, or '-' for stdin")
    s.add_argument("--json", action="store_true", help="explicit; JSON is the default")

    sub.add_parser("probe", help="control probe: slop>0, clean==0")
    sub.add_parser("invariants", help="list the named invariants")

    i = sub.add_parser("idle", help="session.idle: write a per-session score")
    i.add_argument("--session", required=True)
    i.add_argument("--root", required=True)
    i.add_argument("--text")
    i.add_argument("--text-file", default="-")
    i.add_argument("--path", default=None, help="source path, for creative exclusion")

    c = sub.add_parser("context", help="next context: inject last violations")
    c.add_argument("--session", required=True)
    c.add_argument("--root", required=True)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "score":
            out = lint(_read_text(args))
        elif args.cmd == "probe":
            out = probe()
        elif args.cmd == "invariants":
            out = {"invariants": list(INVARIANTS)}
        elif args.cmd == "idle":
            out = idle(args.session, _read_text(args), root=args.root, path=args.path)
        elif args.cmd == "context":
            out = context(args.session, root=args.root)
        else:
            out = {"error": "unknown command"}
    except Exception as exc:  # fail-open: never break the agent run
        out = {"error": str(exc)}
    print(json.dumps(out, sort_keys=True))
    if args.cmd == "probe" and not out.get("pass"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
