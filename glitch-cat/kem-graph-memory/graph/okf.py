"""Project an OKF v0.3 bundle into the deterministic SQLite graph."""

from __future__ import annotations

import posixpath
import re
import sqlite3
import uuid
from datetime import date, datetime
from pathlib import Path
from urllib.parse import unquote

import yaml

RESERVED = {"index.md", "log.md"}
CURRENT_STATUSES = ("stable", "draft")
LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\)")
SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def normalise(name: str) -> str:
    return name.lower().strip().replace(" ", "_")


def entity_id(type_: str, name: str) -> str:
    key = f"{type_}:{normalise(name)}"
    return str(uuid.uuid5(uuid.NAMESPACE_OID, key))


def _yaml_scalar(value) -> str | None:
    if value is None or value == "" or value == []:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, str):
        text = value.strip()
        return text or None
    text = str(value).strip()
    return text or None


def parse_frontmatter(path: Path):
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            raw = "\n".join(lines[1:index])
            try:
                data = yaml.safe_load(raw) if raw.strip() else {}
            except yaml.YAMLError as exc:
                raise ValueError(f"{path}: frontmatter does not parse as YAML: {exc}") from exc
            if data is None:
                data = {}
            if not isinstance(data, dict):
                raise ValueError(f"{path}: frontmatter is not a YAML mapping")
            return data, "\n".join(lines[index + 1 :])
    raise ValueError(f"{path}: unterminated frontmatter")


def normalise_status(value) -> str:
    if value is None or value == "" or value == []:
        return "stable"
    text = str(value).strip().lower()
    return text or "stable"


def is_current_status(status: str) -> bool:
    return normalise_status(status) in CURRENT_STATUSES


def is_okf_bundle(root: Path) -> bool:
    index = root / "index.md"
    if not index.is_file():
        return False
    try:
        fm, _ = parse_frontmatter(index)
    except (OSError, ValueError):
        return False
    return bool(fm.get("okf_version"))


def resolve_path(source_rel: str, target) -> str | None:
    if not isinstance(target, str):
        return None
    target = target.strip()
    if not target or target.startswith("#") or SCHEME_RE.match(target):
        return None
    target = target.split("#", 1)[0].split("?", 1)[0]
    target = unquote(target)
    if target.startswith("/"):
        rel = target.lstrip("/")
    else:
        rel = posixpath.join(posixpath.dirname(source_rel), target)
    rel = posixpath.normpath(rel)
    if rel in (".", "..") or rel.startswith("../") or rel.startswith("/"):
        return None
    return rel


def _body_links(body: str, source_rel: str):
    in_fence = False
    for line in body.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = re.sub(r"`[^`]*`", "", line)
        for match in LINK_RE.finditer(line):
            target = match.group(1).strip("<>")
            rel = resolve_path(source_rel, target)
            if rel:
                yield rel


def _alias_list(value) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def scan_bundle(bundle: Path) -> tuple[dict, list[str]]:
    root = Path(bundle).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"OKF bundle not found: {bundle}")
    warnings: list[str] = []
    concepts: dict[str, dict] = {}
    for path in sorted(root.rglob("*.md"), key=lambda p: p.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        parts = rel.split("/")
        if any(part.startswith(".") for part in parts):
            continue
        if path.name in RESERVED:
            continue
        try:
            resolved = path.resolve()
            resolved.relative_to(root)
        except ValueError:
            warnings.append(f"skipped out-of-root path: {rel}")
            continue
        fm, body = parse_frontmatter(path)
        if not fm or not str(fm.get("type") or "").strip():
            continue
        status = normalise_status(fm.get("status"))
        title = str(fm.get("title") or path.stem.replace("-", " ").replace("_", " ").strip()).strip()
        title = title or path.stem.replace("-", " ").replace("_", " ").strip()
        type_ = str(fm["type"]).strip()
        description = str(fm.get("description") or "").strip()
        stale_after = _yaml_scalar(fm.get("stale_after"))
        raw_superseded = fm.get("superseded_by")
        if raw_superseded == [] or (isinstance(raw_superseded, str) and not raw_superseded.strip()):
            raw_superseded = None
        superseded = resolve_path(rel, raw_superseded) if raw_superseded is not None else None
        if raw_superseded is not None and superseded is None:
            warnings.append(f"{rel}: superseded_by is not an in-bundle path ({raw_superseded!r})")
        x_kem = fm.get("x-kem-graph")
        if not isinstance(x_kem, dict):
            x_kem = {}
        aliases = _alias_list(x_kem.get("aliases"))
        edges: list[tuple[str, str]] = []
        relations = x_kem.get("relations") or []
        if not isinstance(relations, list):
            relations = []
        for item in relations:
            if not isinstance(item, dict):
                continue
            predicate = str(item.get("predicate") or "").strip()
            target = resolve_path(rel, item.get("target"))
            if not predicate or target is None:
                warnings.append(f"{rel}: skipped x-kem-graph relation {item!r}")
                continue
            edges.append((predicate, target))
        for target in _body_links(body, rel):
            if target.endswith(".md"):
                edges.append(("references", target))
        concepts[rel] = {
            "rel": rel,
            "title": title,
            "type": type_,
            "description": description,
            "status": status,
            "stale_after": stale_after,
            "superseded_by": superseded,
            "raw_superseded_by": raw_superseded,
            "aliases": aliases,
            "edges": edges,
        }
    for rel, concept in list(concepts.items()):
        raw = concept.get("raw_superseded_by")
        if raw is not None and concept["superseded_by"] is not None:
            if concept["superseded_by"] not in concepts:
                warnings.append(f"{rel}: superseded_by target missing ({concept['superseded_by']})")
                concept["superseded_by"] = None
    return concepts, warnings


def resolve_active(concepts: dict, rel: str, warnings: list[str] | None = None) -> str | None:
    seen = set()
    current = rel
    while current in concepts and current not in seen:
        seen.add(current)
        concept = concepts[current]
        status = normalise_status(concept["status"])
        if status in CURRENT_STATUSES:
            return current
        if status == "deprecated" and concept.get("superseded_by"):
            current = concept["superseded_by"]
            continue
        return None
    if current in seen and warnings is not None:
        warnings.append(f"superseded_by cycle or loop at {rel}")
    return None


def build_okf(db_path: Path, schema_path: Path, bundle: Path) -> tuple[dict, int, list[str]]:
    db_path = Path(db_path)
    schema_path = Path(schema_path)
    concepts, warnings = scan_bundle(Path(bundle))
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)
    db = sqlite3.connect(db_path)
    try:
        db.executescript(schema_path.read_text(encoding="utf-8"))
        active: dict[str, dict] = {}
        for rel, concept in sorted(concepts.items()):
            if resolve_active(concepts, rel, None) == rel:
                active[rel] = concept
        path_to_eid: dict[str, str] = {}
        for rel, concept in active.items():
            eid = entity_id(concept["type"], concept["title"])
            path_to_eid[rel] = eid
            db.execute(
                "INSERT OR IGNORE INTO entities (id, name, type, description, source_doc, stale_after) "
                "VALUES (?,?,?,?,?,?)",
                (
                    eid,
                    concept["title"],
                    concept["type"],
                    concept["description"],
                    rel,
                    concept["stale_after"],
                ),
            )
        target_to_eid: dict[str, str | None] = dict(path_to_eid)
        for rel in concepts:
            if rel not in target_to_eid:
                resolved = resolve_active(concepts, rel, warnings)
                target_to_eid[rel] = path_to_eid.get(resolved) if resolved else None
        seen_aliases = set()
        for rel, concept in active.items():
            eid = path_to_eid[rel]
            for alias in concept["aliases"]:
                key = (eid, alias)
                if key in seen_aliases:
                    continue
                seen_aliases.add(key)
                db.execute("INSERT INTO aliases (entity_id, alias) VALUES (?,?)", key)
        seen_edges = set()
        for rel, concept in active.items():
            source_eid = path_to_eid[rel]
            for predicate, target_rel in concept["edges"]:
                target_eid = target_to_eid.get(target_rel)
                if target_rel not in concepts:
                    warnings.append(f"{rel}: skipped edge to unknown concept {target_rel}")
                if target_eid is None:
                    continue
                key = (source_eid, target_eid, predicate, rel)
                if key in seen_edges:
                    continue
                seen_edges.add(key)
                db.execute(
                    "INSERT INTO relations (source_id, target_id, predicate, source_doc) VALUES (?,?,?,?)",
                    (source_eid, target_eid, predicate, rel),
                )
        db.commit()
        counts = {
            table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("entities", "relations", "aliases")
        }
        return counts, len(concepts) - len(active), warnings
    finally:
        db.close()
