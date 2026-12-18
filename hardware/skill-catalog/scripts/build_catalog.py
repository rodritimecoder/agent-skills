#!/usr/bin/env python3
"""Static skill-catalog builder.

Walks a skills root, reads the YAML frontmatter of every canonical ``SKILL.md``
with a minimal hand-rolled parser (no PyYAML), and emits a deterministic JSONL
catalog — one ``{"name", "description", "path"}`` object per line, sorted by
name — to disk. ``path`` is repo-relative to the SKILL.md file.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

DESCRIPTION_LIMIT = 1024

# Directories that never contain a canonical skill. Matched by name at any
# depth; symlinked directories are not followed, so a skill's canonical home is
# discovered once rather than through a root-level symlink.
EXCLUDED_DIRS = frozenset({"surface", ".apiv", "archived", ".git", ".t3", "node_modules", ".venv"})

_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):[ \t]*(.*)$")


def _strip_scalar(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _dedent(lines):
    nonempty = [ln for ln in lines if ln.strip()]
    if not nonempty:
        return list(lines)
    indent = min(len(ln) - len(ln.lstrip(" \t")) for ln in nonempty)
    return [ln[indent:] if len(ln) >= indent else ln.lstrip(" \t") for ln in lines]


def _fold_block(lines):
    """YAML folded scalar: single newlines become spaces, blank lines become
    paragraph breaks (newlines). Case and punctuation are preserved."""
    paragraphs = []
    buf = []
    for ln in _dedent(lines):
        if ln.strip():
            buf.append(ln.strip())
        elif buf:
            paragraphs.append(" ".join(buf))
            buf = []
    if buf:
        paragraphs.append(" ".join(buf))
    return "\n".join(paragraphs)


def _literal_block(lines):
    """YAML literal scalar: preserve newlines, strip common indentation."""
    return "\n".join(_dedent(lines)).strip()


def split_frontmatter(text: str):
    """Return ``(frontmatter_lines, body)``, or ``(None, text)`` if the text has
    no leading ``---`` block."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None, text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines[1:i], "\n".join(lines[i + 1:])
    return None, text


def parse_frontmatter(lines):
    """Parse a minimal YAML frontmatter into a dict of top-level scalars.

    Supports ``key: value``, quoted scalars, and folded (``>``) / literal
    (``|``) block scalars. Nested mappings (e.g. ``metadata:``) are ignored.
    """
    fields = {}
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        m = _KEY_RE.match(line)
        if not m:
            i += 1
            continue
        key = m.group(1)
        rest = m.group(2).strip()
        if rest and rest[0] in ">|":
            style = rest[0]
            i += 1
            value_lines = []
            while i < n:
                nxt = lines[i]
                if nxt.strip() == "":
                    value_lines.append(nxt)
                    i += 1
                    continue
                if nxt[0] in " \t":
                    value_lines.append(nxt)
                    i += 1
                else:
                    break
            fields[key] = _fold_block(value_lines) if style == ">" else _literal_block(value_lines)
        else:
            fields[key] = _strip_scalar(rest)
            i += 1
    return fields


def discover_skill_files(skills_root: Path):
    """Yield ``Path`` objects for every SKILL.md under ``skills_root``."""
    for dirpath, dirnames, filenames in os.walk(str(skills_root)):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIRS)
        if "SKILL.md" in filenames:
            yield Path(dirpath) / "SKILL.md"


def build_catalog(skills_root, description_limit: int = DESCRIPTION_LIMIT):
    """Return the list of catalog entries (sorted by name, deduped by name)."""
    root = Path(skills_root).resolve()
    entries = []
    for skill_md in discover_skill_files(root):
        try:
            text = skill_md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        frontmatter, _body = split_frontmatter(text)
        if frontmatter is None:
            continue
        fields = parse_frontmatter(frontmatter)
        name = fields.get("name", "").strip()
        if not name:
            continue
        description = fields.get("description", "").strip()
        if len(description) > description_limit:
            description = description[:description_limit]
        rel = skill_md.resolve().relative_to(root).as_posix()
        entries.append({"name": name, "description": description, "path": rel})

    # One home per name: sort by (name, path) so the winner is deterministic,
    # then keep the first occurrence of each name.
    entries.sort(key=lambda e: (e["name"], e["path"]))
    by_name = {}
    for entry in entries:
        by_name.setdefault(entry["name"], entry)
    return [by_name[name] for name in sorted(by_name)]


def serialize_catalog(entries) -> str:
    """Render entries as JSONL text (trailing newline included)."""
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries)


def write_catalog(entries, out: Path) -> int:
    """Write entries to ``out`` atomically if changed; return the byte count."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    encoded = serialize_catalog(entries).encode("utf-8")
    if out.is_file() and out.read_bytes() == encoded:
        return len(encoded)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=out.parent,
            prefix=f".{out.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, out)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return len(encoded)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build the static skill catalog.")
    parser.add_argument("--skills-root", required=True,
                        help="Repo root containing canonical SKILL.md files.")
    parser.add_argument("--out", required=True, help="Destination JSONL path.")
    parser.add_argument("--json", action="store_true",
                        help="Emit structured JSON summary to stdout")
    args = parser.parse_args(argv)

    entries = build_catalog(args.skills_root)
    nbytes = write_catalog(entries, args.out)
    if args.json:
        print(json.dumps({"skills": len(entries), "out": str(args.out), "bytes": nbytes}))
    else:
        print(f"{len(entries)} skills -> {args.out} ({nbytes} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
