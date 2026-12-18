#!/usr/bin/env python3
"""build_index.py — build/rebuild the colbert-router skill index cache.

Discovers every canonical SKILL.md under --skills-root (excluding surface/,
.apiv/, archived/, node_modules and any git worktree dirs), parses
name + description from YAML frontmatter with a minimal parser (no PyYAML),
encodes the text with ColbertScorer, and writes a single .npz cache.

On rebuild, skills whose text SHA256 is unchanged are reused (not re-encoded).
"""
import argparse
import hashlib
import importlib.util
import os
import pathlib
import sys

import numpy as np

SCHEMA_VERSION = 1
DIM = 128
MAX_TEXT_CHARS = 1024

EXCLUDED_DIRS = {
    "surface",
    ".apiv",
    "archived",
    "node_modules",
    ".git",
    ".t3",
}


def load_colbert_scorer():
    """Import ColbertScorer from the sibling colbert_scorer.py (slice 2 contract)."""
    scorer_path = pathlib.Path(__file__).with_name("colbert_scorer.py")
    spec = importlib.util.spec_from_file_location("colbert_scorer", str(scorer_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {scorer_path}")
    mod = importlib.util.module_from_spec(spec)
    # dataclasses (and other module-aware decorators) look the module up in
    # sys.modules while executing; register it before exec or ColbertConfig
    # fails with "'NoneType' object has no attribute '__dict__'".
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.ColbertScorer


# --------------------------------------------------------------------------- #
# Minimal YAML frontmatter parsing (no PyYAML)
# --------------------------------------------------------------------------- #

def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _fold_block(lines):
    """Fold a YAML folded block scalar: single newlines -> spaces, blanks -> newline."""
    out = []
    for line in lines:
        if line == "":
            if out and out[-1] != "\n":
                out.append("\n")
        else:
            if out and out[-1] not in ("\n", " "):
                out.append(" ")
            out.append(line)
    return "".join(out).strip()


def parse_frontmatter(src):
    """Return a dict of top-level frontmatter scalars (name, description, …).

    Handles `key: value` (quoted or plain) and `key: >` / `key: |` block
    scalars. No external dependencies.
    """
    if not src.startswith("---"):
        return {}
    lines = src.splitlines()
    if lines[0].strip() != "---":
        return {}
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}

    data = {}
    fm_lines = lines[1:end]
    i = 0
    while i < len(fm_lines):
        raw = fm_lines[i]
        if not raw.strip() or raw.lstrip().startswith("#"):
            i += 1
            continue
        idx = raw.find(":")
        if idx == -1:
            i += 1
            continue
        key = raw[:idx].strip()
        inline = raw[idx + 1:].strip()

        if inline.startswith(">") or inline.startswith("|"):
            style = "folded" if inline.startswith(">") else "literal"
            base_indent = len(raw) - len(raw.lstrip(" "))
            buf = []
            j = i + 1
            while j < len(fm_lines):
                nxt = fm_lines[j]
                if not nxt.strip():
                    buf.append("")
                    j += 1
                    continue
                nxt_indent = len(nxt) - len(nxt.lstrip(" "))
                if nxt_indent <= base_indent:
                    break
                buf.append(nxt.strip())
                j += 1
            i = j
            value = _fold_block(buf) if style == "folded" else "\n".join(buf).strip()
            data[key] = value
            continue

        data[key] = _unquote(inline)
        i += 1
    return data


# --------------------------------------------------------------------------- #
# Discovery
# --------------------------------------------------------------------------- #

def _is_worktree_dir(path):
    # A linked git worktree carries a `.git` file (not a directory) -> gitdir.
    return (path / ".git").is_file()


def discover_skills(skills_root):
    """Yield every SKILL.md path under skills_root, pruning excluded/worktree dirs."""
    root = pathlib.Path(skills_root).resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        keep = []
        for d in dirnames:
            if d in EXCLUDED_DIRS:
                continue
            full = pathlib.Path(dirpath) / d
            if _is_worktree_dir(full):
                continue
            keep.append(d)
        dirnames[:] = keep
        if "SKILL.md" in filenames:
            yield pathlib.Path(dirpath) / "SKILL.md"


def build_records(skill_files, skills_root):
    records = []
    for p in skill_files:
        try:
            src = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fm = parse_frontmatter(src)
        name = (fm.get("name") or p.parent.name).strip()
        description = (fm.get("description") or "").strip()
        text = f"{name} {description}".strip()[:MAX_TEXT_CHARS]
        rel = p.relative_to(skills_root).as_posix()
        records.append({
            "skill_id": name,
            "rel_path": rel,
            "text": text,
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        })
    records.sort(key=lambda r: r["rel_path"])
    return records


# --------------------------------------------------------------------------- #
# Cache read/write
# --------------------------------------------------------------------------- #

def load_existing_tokens(out_path):
    """Return {sha256: tokens_array} from an existing cache, or None on mismatch."""
    if not pathlib.Path(out_path).exists():
        return None
    try:
        data = np.load(out_path, allow_pickle=True)
        if int(data["schema_version"]) != SCHEMA_VERSION:
            return None
        sha256s = [str(s) for s in data["sha256s"]]
        offsets = np.asarray(data["offsets"], dtype=np.int64)
        tokens = np.asarray(data["tokens"])
        return {
            sha256s[i]: tokens[offsets[i]:offsets[i + 1]]
            for i in range(len(sha256s))
        }
    except Exception:
        return None


def build(skills_root, out_path, model_dir):
    root = pathlib.Path(skills_root).resolve()
    records = build_records(discover_skills(root), root)

    existing = load_existing_tokens(out_path)
    ColbertScorer = load_colbert_scorer()
    scorer = ColbertScorer(model_dir)

    to_encode = [r for r in records if existing is None or r["sha256"] not in existing]
    new_tensors = scorer.encode_documents([r["text"] for r in to_encode]) if to_encode else []

    tensors = []
    ti = 0
    reused = 0
    for r in records:
        if existing is not None and r["sha256"] in existing:
            tensors.append(existing[r["sha256"]])
            reused += 1
        else:
            tensors.append(new_tensors[ti])
            ti += 1

    if tensors:
        tokens = np.concatenate(
            [np.asarray(t, dtype=np.float16) for t in tensors], axis=0
        )
    else:
        tokens = np.zeros((0, DIM), dtype=np.float16)

    offsets = np.zeros(len(records) + 1, dtype=np.int64)
    total = 0
    for i, t in enumerate(tensors):
        total += t.shape[0]
        offsets[i + 1] = total

    out = pathlib.Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(
        out,
        schema_version=np.int64(SCHEMA_VERSION),
        dim=np.int64(DIM),
        skill_ids=np.array([r["skill_id"] for r in records], dtype=object),
        rel_paths=np.array([r["rel_path"] for r in records], dtype=object),
        sha256s=np.array([r["sha256"] for r in records], dtype=object),
        offsets=offsets,
        tokens=tokens,
    )
    return len(records), len(to_encode), out.stat().st_size


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the colbert-router skill index cache")
    parser.add_argument("--skills-root", required=True, help="checkout root to scan for SKILL.md")
    parser.add_argument("--out", required=True, help="output .npz cache path")
    parser.add_argument("--model-dir", required=True, help="ColBERT model directory")
    args = parser.parse_args(argv)

    total, encoded, size = build(args.skills_root, args.out, args.model_dir)
    print(
        f"indexed {total} skills ({encoded} encoded, {total - encoded} reused) "
        f"-> {args.out} ({size} bytes)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
