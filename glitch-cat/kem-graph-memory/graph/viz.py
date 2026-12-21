"""Render the deterministic SQLite graph to a self-contained HTML view."""

from __future__ import annotations

import argparse
import html
import sqlite3
import sys
from pathlib import Path

from recall import is_stale

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
body {{ margin: 0; background: #161412; color: #ede7dc; font: 14px system-ui, sans-serif; }}
header {{ padding: 18px 24px; border-bottom: 1px solid #34302a; }}
h1 {{ margin: 0 0 4px; font-size: 18px; }}
p {{ margin: 0; color: #9a9184; font-size: 12px; }}
canvas {{ display: block; width: 100vw; height: calc(100vh - 70px); cursor: grab; }}
</style>
</head>
<body>
<header><h1>{title}</h1><p>{summary}</p></header>
<canvas id="graph"></canvas>
<script id="graph-data" type="application/json">{data}</script>
<script>
const data = JSON.parse(document.getElementById("graph-data").textContent);
const canvas = document.getElementById("graph");
const ctx = canvas.getContext("2d");
const nodes = data.nodes.map((n, i) => ({{
  ...n,
  x: Math.cos(i * 2.399) * 180 + window.innerWidth / 2,
  y: Math.sin(i * 2.399) * 180 + window.innerHeight / 2,
  vx: 0, vy: 0
}}));
const byId = new Map(nodes.map(n => [n.id, n]));
const links = data.links.filter(l => byId.has(l.source) && byId.has(l.target));
const types = [...new Set(nodes.map(n => n.type))].sort();
const palette = ["#ff2d78", "#5ec8f2", "#f2c14e", "#7bd88f", "#b48cff", "#ff8f5e", "#9a9184"];
const colorFor = type => palette[Math.max(0, types.indexOf(type)) % palette.length];
function resize() {{
  canvas.width = window.innerWidth * devicePixelRatio;
  canvas.height = (window.innerHeight - 70) * devicePixelRatio;
  canvas.style.width = window.innerWidth + "px";
  canvas.style.height = (window.innerHeight - 70) + "px";
  ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
}}
window.addEventListener("resize", resize);
function step() {{
  const w = window.innerWidth, h = window.innerHeight - 70;
  for (let i = 0; i < nodes.length; i++) {{
    const a = nodes[i];
    for (let j = i + 1; j < nodes.length; j++) {{
      const b = nodes[j];
      const dx = a.x - b.x || 0.01, dy = a.y - b.y || 0.01;
      const d2 = dx * dx + dy * dy;
      const force = 9000 / Math.max(d2, 100);
      a.vx += dx * force * 0.0004; a.vy += dy * force * 0.0004;
      b.vx -= dx * force * 0.0004; b.vy -= dy * force * 0.0004;
    }}
    a.vx += (w / 2 - a.x) * 0.0006;
    a.vy += (h / 2 - a.y) * 0.0006;
  }}
  for (const l of links) {{
    const a = byId.get(l.source), b = byId.get(l.target);
    const dx = b.x - a.x, dy = b.y - a.y, dist = Math.hypot(dx, dy) || 1;
    const pull = (dist - 140) * 0.0009;
    a.vx += dx * pull; a.vy += dy * pull;
    b.vx -= dx * pull; b.vy -= dy * pull;
  }}
  for (const n of nodes) {{
    n.vx *= 0.86; n.vy *= 0.86;
    n.x += n.vx; n.y += n.vy;
  }}
  ctx.clearRect(0, 0, w, h);
  ctx.lineWidth = 1;
  ctx.strokeStyle = "#5c554d";
  for (const l of links) {{
    const a = byId.get(l.source), b = byId.get(l.target);
    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
    ctx.fillStyle = "#9a9184"; ctx.font = "10px system-ui";
    ctx.fillText(l.predicate, (a.x + b.x) / 2, (a.y + b.y) / 2 - 3);
  }}
  for (const n of nodes) {{
    ctx.beginPath(); ctx.arc(n.x, n.y, 9, 0, Math.PI * 2);
    ctx.fillStyle = n.stale ? "#f2c14e" : colorFor(n.type); ctx.fill();
    ctx.fillStyle = "#ede7dc"; ctx.font = "11px system-ui";
    ctx.fillText(n.name, n.x + 13, n.y + 4);
  }}
  requestAnimationFrame(step);
}}
resize();
step();
</script>
</body>
</html>
"""


def load_graph(db_path: Path):
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"graph database not found: {db_path}")
    db = sqlite3.connect(db_path)
    try:
        nodes = [
            {
                "id": row[0],
                "name": row[1],
                "type": row[2],
                "description": row[3],
                "source_doc": row[4],
                "stale_after": row[5],
                "stale": is_stale(row[5]),
            }
            for row in db.execute(
                "SELECT id, name, type, description, source_doc, stale_after "
                "FROM entities ORDER BY name"
            )
        ]
        links = [
            {"source": row[0], "target": row[1], "predicate": row[2], "source_doc": row[3]}
            for row in db.execute(
                "SELECT source_id, target_id, predicate, source_doc FROM relations ORDER BY predicate, source_doc"
            )
        ]
        return nodes, links
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render a graph-memory SQLite database to self-contained HTML")
    parser.add_argument("--db", default=str(Path(__file__).resolve().parents[1] / "graph.db"))
    parser.add_argument("--out", default=None)
    parser.add_argument("--name", default="kem-graph-memory")
    args = parser.parse_args(argv)
    db_path = Path(args.db)
    out_path = Path(args.out) if args.out else db_path.with_suffix(".html")
    try:
        nodes, links = load_graph(db_path)
    except FileNotFoundError as exc:
        print(f"viz: {exc}", file=sys.stderr)
        return 1
    import json

    payload = json.dumps({"nodes": nodes, "links": links}, ensure_ascii=False).replace("</", "<\\/")
    summary = f"{len(nodes)} entities, {len(links)} relations"
    document = TEMPLATE.format(
        title=html.escape(args.name),
        summary=html.escape(summary),
        data=payload,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(document, encoding="utf-8")
    print(f"{len(nodes)} entities, {len(links)} relations -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
