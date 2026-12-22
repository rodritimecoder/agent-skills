"""Render the deterministic SQLite graph to a self-contained Obsidian-dark HTML view."""

from __future__ import annotations

import argparse
import html
import json
import sqlite3
import sys
from pathlib import Path

from recall import is_stale

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>__TITLE__</title>
<style>
:root {
  --bg: #1e1e1e;
  --panel: #262626;
  --panel-alt: #2e2e2e;
  --border: #3d3d3d;
  --text: #dcddde;
  --muted: #a6a6a6;
  --accent: #a882ff;
  --accent-dim: rgba(168, 130, 255, .22);
  --stale: #d9a441;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif;
  font-size: 14px;
  color: var(--text);
  background: var(--bg);
  display: flex;
  flex-direction: column;
  height: 100vh;
}
header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 16px;
  background: var(--panel);
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}
.title strong { font-size: 16px; margin-right: 8px; }
.muted { color: var(--muted); font-size: 12px; }
.controls { display: flex; gap: 8px; }
.controls input, .controls select, .controls button {
  font-size: 13px;
  padding: 5px 8px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--panel-alt);
  color: var(--text);
}
.controls input { width: 220px; }
.controls input:focus, .controls select:focus {
  border-color: var(--accent);
  outline: none;
}
.controls button { cursor: pointer; }
.controls button:hover { border-color: var(--accent); color: var(--accent); }
main {
  display: flex;
  flex: 1;
  min-height: 0;
}
  [id="graph"] {
  flex: 1 1 auto;
  background: var(--bg);
  min-width: 0;
  position: relative;
  overflow: hidden;
}
  [id="graph-canvas"] {
  display: block;
  width: 100%;
  height: 100%;
}
  [id="detail"] {
  flex: 0 0 380px;
  overflow-y: auto;
  padding: 18px 22px;
  background: var(--panel-alt);
  border-left: 1px solid var(--border);
  scrollbar-color: var(--border) var(--panel-alt);
  scrollbar-width: thin;
}
  [id="detail"]::-webkit-scrollbar { width: 10px; }
  [id="detail"]::-webkit-scrollbar-thumb { background: var(--border); border-radius: 5px; }
  [id="detail"]::-webkit-scrollbar-track { background: var(--panel-alt); }
  [id="detail-empty"] {
  text-align: center;
  margin-top: 40px;
}
.detail-header {
  display: block;
  padding: 0;
  background: transparent;
  border-bottom: none;
  margin-bottom: 12px;
}
.detail-header h1 {
  font-size: 18px;
  margin: 4px 0 2px;
  font-weight: 600;
}
.type-chip {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 11px;
  font-weight: 600;
  color: var(--accent);
  background: var(--accent-dim);
  text-transform: uppercase;
  letter-spacing: 0.5px;
}
dl.frontmatter {
  display: grid;
  grid-template-columns: 90px 1fr;
  row-gap: 4px;
  column-gap: 12px;
  margin: 8px 0 12px;
  font-size: 13px;
}
dl.frontmatter dt {
  color: var(--muted);
  font-weight: 500;
}
dl.frontmatter dd { margin: 0; word-break: break-word; }
dl.frontmatter a { color: var(--accent); word-break: break-all; }
.tag {
  display: inline-block;
  padding: 1px 6px;
  margin: 0 4px 2px 0;
  border-radius: 4px;
  background: var(--panel);
  color: var(--muted);
  font-size: 11px;
}
.badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 8px 0 4px;
}
.badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 11px;
  font-weight: 600;
  border: 1px solid transparent;
  background: transparent;
}
.badge.status-stable { color: #7fb069; border-color: #7fb069; }
.badge.status-draft { color: var(--stale); border-color: var(--stale); }
.badge.status-deprecated { color: var(--muted); border-color: var(--border); text-decoration: line-through; }
.badge.stale { color: var(--stale); border-color: var(--stale); }
.badge.fresh { color: #7fb069; border-color: #7fb069; }
hr { border: none; border-top: 1px solid var(--border); margin: 14px 0; }
.section-title { font-size: 13px; color: var(--muted); margin: 16px 0 6px; }
.relations-list { list-style: none; padding: 0; margin: 0; }
.relations-list li { margin: 4px 0; font-size: 12px; line-height: 1.45; }
.relations-list .predicate { color: var(--accent); }
.relations-list a { color: var(--text); cursor: pointer; text-decoration: none; }
.relations-list a:hover { color: var(--accent); }
</style>
</head>
<body>
<header>
  <div class="title">
    <strong id="bundle-name">__NAME__</strong>
    <span class="muted">__SUMMARY__</span>
  </div>
  <div class="controls">
    <input id="search" type="search" placeholder="Search name / type / description">
    <select id="filter-type">
      <option value="">All types</option>
    </select>
    <button id="reset">Reset view</button>
  </div>
</header>

<main>
  <section id="graph"><canvas id="graph-canvas"></canvas></section>
  <section id="detail">
    <div id="detail-empty" class="muted">Click a node to see its details.</div>
    <article id="detail-content" hidden>
      <header class="detail-header">
        <span class="type-chip" id="detail-type"></span>
        <h1 id="detail-title"></h1>
        <div class="muted" id="detail-id"></div>
      </header>
      <div class="badges" id="detail-badges"></div>
      <dl class="frontmatter">
        <dt>Description</dt><dd id="detail-description"></dd>
        <dt>Source</dt><dd id="detail-source"></dd>
        <dt>Aliases</dt><dd id="detail-aliases"></dd>
      </dl>
      <hr>
      <h2 class="section-title">Relations</h2>
      <ul class="relations-list" id="detail-relations"></ul>
    </article>
  </section>
</main>

<script>
window.GRAPH_NAME = __NAME_DATA__;
window.GRAPH = __GRAPH_DATA__;
</script>
<script>
(function () {
  const graph = window.GRAPH || { nodes: [], links: [] };
  const graphName = window.GRAPH_NAME || "";
  document.title = graphName + " — graph memory";
  const typeColors = {
    POLICY: "#e0b36a",
    ROLE: "#c084fc",
    PERSON: "#7dd3fc",
    PROCESS: "#5fc9a7",
    DOCUMENT: "#6ea8fe",
    METRIC: "#a882ff",
    "Attested Computation": "#a882ff",
    "BigQuery Table": "#6ea8fe",
    "BigQuery Dataset": "#9a7ff0",
    Reference: "#5fc9a7",
    Skill: "#7dd3fc"
  };
  const fallbackColors = ["#a882ff", "#e0b36a", "#6ea8fe", "#c084fc", "#5fc9a7", "#7dd3fc", "#ff6b9d"];
  const defaultColor = "#9aa3b2";
  const accent = "#a882ff";
  const staleColor = "#d9a441";
  const typeSelect = document.getElementById("filter-type");
  const typeList = Array.from(new Set((graph.nodes || []).map(function (n) { return n.type || ""; }).filter(Boolean))).sort();
  const typeColor = {};
  typeList.forEach(function (t, i) {
    typeColor[t] = typeColors[t] || fallbackColors[i % fallbackColors.length];
  });
  for (const t of typeList) {
    const opt = document.createElement("option");
    opt.value = t;
    opt.textContent = t;
    typeSelect.appendChild(opt);
  }
  const nodeIndex = {};
  for (const n of graph.nodes || []) nodeIndex[n.id] = n;
  const incoming = {};
  const outgoing = {};
  const neighbors = {};
  const degree = {};
  function addNeighbor(a, b) {
    if (!neighbors[a]) neighbors[a] = new Set();
    neighbors[a].add(b);
  }
  for (const link of graph.links || []) {
    if (!outgoing[link.source]) outgoing[link.source] = [];
    outgoing[link.source].push(link);
    if (!incoming[link.target]) incoming[link.target] = [];
    incoming[link.target].push(link);
    addNeighbor(link.source, link.target);
    addNeighbor(link.target, link.source);
    degree[link.source] = (degree[link.source] || 0) + 1;
    degree[link.target] = (degree[link.target] || 0) + 1;
  }
  function hashId(id) {
    let h = 2166136261;
    for (let i = 0; i < id.length; i++) {
      h ^= id.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }
  const nodes = (graph.nodes || []).map(function (d, i) {
    const deg = degree[d.id] || 0;
    const h = hashId(d.id);
    const angle = i * 2.399963 + ((h % 628) / 100);
    const dist = 24 + Math.sqrt(i + 1) * 52 + (h % 37);
    return {
      id: d.id,
      label: d.name || d.id,
      type: d.type || "",
      data: d,
      x: Math.cos(angle) * dist,
      y: Math.sin(angle) * dist * 0.75,
      vx: 0,
      vy: 0,
      r: Math.min(16, 5 + 3 * Math.sqrt(deg)),
      color: typeColor[d.type] || defaultColor,
      stale: !!d.stale,
      pinned: false
    };
  });
  const nodeById = {};
  for (const n of nodes) nodeById[n.id] = n;
  const links = (graph.links || []).map(function (l) {
    return {
      source: l.source,
      target: l.target,
      predicate: l.predicate || "",
      sourceNode: nodeById[l.source],
      targetNode: nodeById[l.target]
    };
  }).filter(function (l) { return l.sourceNode && l.targetNode; });
  const graphSection = document.getElementById("graph");
  const canvas = document.getElementById("graph-canvas");
  const ctx = canvas.getContext("2d");
  const cam = { x: 0, y: 0, zoom: 1 };
  let viewW = 800;
  let viewH = 600;
  let dpr = 1;
  let alpha = 1;
  let tickCount = 0;
  let selectedId = null;
  let hoveredId = null;
  let searchQuery = "";
  let typeFilter = "";
  const searchMatches = new Set();
  const dimmed = new Set();
  function resize() {
    const w = graphSection.clientWidth || 800;
    const h = graphSection.clientHeight || 600;
    dpr = window.devicePixelRatio || 1;
    viewW = w;
    viewH = h;
    canvas.width = Math.max(1, Math.round(w * dpr));
    canvas.height = Math.max(1, Math.round(h * dpr));
  }
  function worldToScreen(wx, wy) {
    return { x: (wx - cam.x) * cam.zoom + viewW / 2, y: (wy - cam.y) * cam.zoom + viewH / 2 };
  }
  function screenToWorld(sx, sy) {
    return { x: (sx - viewW / 2) / cam.zoom + cam.x, y: (sy - viewH / 2) / cam.zoom + cam.y };
  }
  function fitCamera() {
    if (!nodes.length) { cam.x = 0; cam.y = 0; cam.zoom = 1; return; }
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const n of nodes) {
      minX = Math.min(minX, n.x - n.r);
      maxX = Math.max(maxX, n.x + n.r);
      minY = Math.min(minY, n.y - n.r);
      maxY = Math.max(maxY, n.y + n.r);
    }
    ctx.font = "11px -apple-system, BlinkMacSystemFont, \\"Segoe UI\\", system-ui, sans-serif";
    function labelBounds(z) {
      let eMinX = minX, eMinY = minY, eMaxX = maxX, eMaxY = maxY;
      for (const n of nodes) {
        const half = (ctx.measureText(n.label).width / 2) / z;
        const below = n.r + 18 / z;
        eMinX = Math.min(eMinX, n.x - half);
        eMaxX = Math.max(eMaxX, n.x + half);
        eMaxY = Math.max(eMaxY, n.y + below);
      }
      return { minX: eMinX, minY: eMinY, maxX: eMaxX, maxY: eMaxY };
    }
    function zoomFor(b) {
      const bw = Math.max(1, b.maxX - b.minX);
      const bh = Math.max(1, b.maxY - b.minY);
      const pad = Math.max(bw, bh) * 0.28 + 30;
      return Math.max(0.2, Math.min(3, Math.min(viewW / (bw + pad * 2), viewH / (bh + pad * 2))));
    }
    let zoom = zoomFor({ minX: minX, minY: minY, maxX: maxX, maxY: maxY });
    let bounds = labelBounds(zoom);
    for (let i = 0; i < 3; i++) {
      zoom = zoomFor(bounds);
      bounds = labelBounds(zoom);
    }
    cam.x = (bounds.minX + bounds.maxX) / 2;
    cam.y = (bounds.minY + bounds.maxY) / 2;
    cam.zoom = zoom;
  }
  function recomputeDimming() {
    dimmed.clear();
    searchMatches.clear();
    for (const n of nodes) {
      let isDim = false;
      if (searchQuery) {
        const d = n.data;
        const hay = [
          d.name || "",
          d.id || "",
          d.type || "",
          d.description || "",
          d.source_doc || "",
          (d.aliases || []).join(" ")
        ].join(" ").toLowerCase();
        if (hay.includes(searchQuery)) searchMatches.add(n.id); else isDim = true;
      }
      if (typeFilter && n.type !== typeFilter) isDim = true;
      if (isDim) dimmed.add(n.id);
    }
  }
  function tick() {
    tickCount += 1;
    alpha = Math.max(0.12, alpha * 0.996);
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        let distSq = dx * dx + dy * dy;
        if (distSq < 0.01) { dx = 0.1; dy = 0.1; distSq = 0.02; }
        const dist = Math.sqrt(distSq);
        const force = (a.r * b.r * 90) / (distSq + 120) * alpha;
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        a.vx -= fx;
        a.vy -= fy;
        b.vx += fx;
        b.vy += fy;
      }
    }
    for (const e of links) {
      const s = e.sourceNode;
      const t = e.targetNode;
      const dx = t.x - s.x;
      const dy = t.y - s.y;
      const dist = Math.max(1, Math.sqrt(dx * dx + dy * dy));
      const diff = (dist - 130) / dist;
      const fx = dx * diff * 0.018 * alpha;
      const fy = dy * diff * 0.018 * alpha;
      s.vx += fx;
      s.vy += fy;
      t.vx -= fx;
      t.vy -= fy;
    }
    for (let i = 0; i < nodes.length; i++) {
      const n = nodes[i];
      n.vx += -n.x * 0.0015 * alpha + Math.sin(tickCount * 0.013 + i * 1.7) * 0.004;
      n.vy += -n.y * 0.0015 * alpha + Math.cos(tickCount * 0.011 + i * 2.3) * 0.004;
    }
    for (const n of nodes) {
      if (n.pinned) { n.vx = 0; n.vy = 0; continue; }
      n.vx *= 0.86;
      n.vy *= 0.86;
      n.x += n.vx;
      n.y += n.vy;
    }
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        let dist = Math.sqrt(dx * dx + dy * dy);
        const minDist = a.r + b.r + 6;
        if (dist < minDist) {
          if (dist < 0.01) { dx = 0.1; dy = 0; dist = 0.1; }
          const overlap = (minDist - dist) / 2;
          const ux = dx / dist;
          const uy = dy / dist;
          if (!a.pinned && !b.pinned) {
            a.x -= ux * overlap; a.y -= uy * overlap;
            b.x += ux * overlap; b.y += uy * overlap;
          } else if (a.pinned && !b.pinned) {
            b.x += ux * overlap * 2; b.y += uy * overlap * 2;
          } else if (!a.pinned && b.pinned) {
            a.x -= ux * overlap * 2; a.y -= uy * overlap * 2;
          }
        }
      }
    }
  }
  function draw() {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, viewW, viewH);
    ctx.fillStyle = "#1e1e1e";
    ctx.fillRect(0, 0, viewW, viewH);
    const focusId = hoveredId || selectedId;
    for (const e of links) {
      const s = worldToScreen(e.sourceNode.x, e.sourceNode.y);
      const t = worldToScreen(e.targetNode.x, e.targetNode.y);
      const touching = focusId && (e.source === focusId || e.target === focusId);
      const isDim = dimmed.has(e.source) || dimmed.has(e.target);
      const baseAlpha = touching ? 0.55 : 0.18;
      const a = isDim ? baseAlpha * 0.18 : baseAlpha;
      ctx.strokeStyle = touching ? "rgba(168,130,255," + a + ")" : "rgba(220,221,222," + a + ")";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(s.x, s.y);
      ctx.lineTo(t.x, t.y);
      ctx.stroke();
      if (touching && e.predicate) {
        ctx.font = "10px -apple-system, BlinkMacSystemFont, \\"Segoe UI\\", system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "bottom";
        ctx.fillStyle = "rgba(168,130,255,0.9)";
        ctx.fillText(e.predicate, (s.x + t.x) / 2, (s.y + t.y) / 2 - 3);
      }
    }
    const selectedNeighbors = selectedId && neighbors[selectedId] ? neighbors[selectedId] : new Set();
    for (const n of nodes) {
      const p = worldToScreen(n.x, n.y);
      const sr = Math.max(2, n.r * cam.zoom);
      const isDim = dimmed.has(n.id);
      ctx.globalAlpha = isDim ? 0.18 : 1;
      ctx.shadowBlur = 0;
      if (n.stale) {
        ctx.strokeStyle = staleColor;
        ctx.lineWidth = 2;
        ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.arc(p.x, p.y, sr + 4, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      ctx.fillStyle = n.color;
      ctx.beginPath();
      ctx.arc(p.x, p.y, sr, 0, Math.PI * 2);
      ctx.fill();
      const isFocus = n.id === selectedId || n.id === hoveredId;
      if (isFocus) {
        ctx.shadowColor = accent;
        ctx.shadowBlur = 14;
        ctx.strokeStyle = accent;
        ctx.lineWidth = 2.5;
        ctx.stroke();
        ctx.shadowBlur = 0;
      } else if (searchQuery && searchMatches.has(n.id)) {
        ctx.strokeStyle = accent;
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }
    ctx.font = "11px -apple-system, BlinkMacSystemFont, \\"Segoe UI\\", system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (const n of nodes) {
      const showLabel = n.id === hoveredId || n.id === selectedId || selectedNeighbors.has(n.id) || cam.zoom >= 0.85;
      if (!showLabel) continue;
      const p = worldToScreen(n.x, n.y);
      const sr = Math.max(2, n.r * cam.zoom);
      ctx.globalAlpha = dimmed.has(n.id) ? 0.9 * 0.18 : 0.9;
      ctx.fillStyle = "#dcddde";
      ctx.fillText(n.label, p.x, p.y + sr + 4);
    }
    ctx.globalAlpha = 1;
  }
  function frame() {
    tick();
    draw();
    requestAnimationFrame(frame);
  }
  function hitTest(sx, sy) {
    for (let i = nodes.length - 1; i >= 0; i--) {
      const n = nodes[i];
      const p = worldToScreen(n.x, n.y);
      const sr = Math.max(2, n.r * cam.zoom);
      const dx = sx - p.x;
      const dy = sy - p.y;
      if (dx * dx + dy * dy <= (sr + 4) * (sr + 4)) return n;
    }
    return null;
  }
  function canvasPos(e) {
    const rect = canvas.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  }
  let dragNode = null;
  let dragging = false;
  let lastX = 0;
  let lastY = 0;
  let startX = 0;
  let startY = 0;
  canvas.addEventListener("pointerdown", function (e) {
    const p = canvasPos(e);
    startX = p.x; startY = p.y; lastX = p.x; lastY = p.y;
    dragNode = hitTest(p.x, p.y);
    dragging = true;
    if (dragNode) {
      dragNode.pinned = true;
      dragNode.vx = 0; dragNode.vy = 0;
      const w = screenToWorld(p.x, p.y);
      dragNode.x = w.x; dragNode.y = w.y;
    }
    try { canvas.setPointerCapture(e.pointerId); } catch (err) {}
    canvas.style.cursor = "grabbing";
  });
  canvas.addEventListener("pointermove", function (e) {
    const p = canvasPos(e);
    if (!dragging) {
      const hit = hitTest(p.x, p.y);
      hoveredId = hit ? hit.id : null;
      canvas.style.cursor = hoveredId ? "pointer" : "grab";
      return;
    }
    if (dragNode) {
      const w = screenToWorld(p.x, p.y);
      dragNode.x = w.x; dragNode.y = w.y;
      dragNode.vx = 0; dragNode.vy = 0;
    } else {
      cam.x -= (p.x - lastX) / cam.zoom;
      cam.y -= (p.y - lastY) / cam.zoom;
    }
    lastX = p.x; lastY = p.y;
  });
  canvas.addEventListener("pointerup", function (e) {
    const p = canvasPos(e);
    const moved = Math.hypot(p.x - startX, p.y - startY);
    if (dragNode) { dragNode.pinned = false; dragNode.vx = 0; dragNode.vy = 0; }
    dragging = false;
    dragNode = null;
    canvas.style.cursor = "grab";
    if (moved < 4) {
      const hit = hitTest(p.x, p.y);
      if (hit) selectNode(hit.id, false);
      else clearSelection();
    }
  });
  canvas.addEventListener("pointerleave", function () { hoveredId = null; });
  canvas.addEventListener("wheel", function (e) {
    e.preventDefault();
    const p = canvasPos(e);
    const before = screenToWorld(p.x, p.y);
    const factor = Math.exp(-e.deltaY * 0.001);
    cam.zoom = Math.max(0.2, Math.min(3, cam.zoom * factor));
    const after = screenToWorld(p.x, p.y);
    cam.x += before.x - after.x;
    cam.y += before.y - after.y;
  }, { passive: false });
  function clearSelection() {
    selectedId = null;
    document.getElementById("detail-empty").hidden = false;
    document.getElementById("detail-content").hidden = true;
  }
  function selectNode(id, center) {
    selectedId = id;
    if (center) {
      const n = nodeById[id];
      if (n) {
        cam.x = n.x; cam.y = n.y;
        cam.zoom = Math.max(cam.zoom, 1.0);
      }
    }
    showDetail(id);
  }
  function makeBadge(text, cls) {
    const span = document.createElement("span");
    span.className = "badge " + cls;
    span.textContent = text;
    return span;
  }
  function relationItem(predicate, targetId, direction) {
    const li = document.createElement("li");
    if (direction === "in") {
      const src = document.createElement("a");
      src.textContent = (nodeIndex[targetId] && nodeIndex[targetId].name) || targetId;
      src.addEventListener("click", function () { selectNode(targetId, true); });
      li.appendChild(src);
      const pred = document.createElement("span");
      pred.className = "predicate";
      pred.textContent = " —" + predicate + "→ ";
      li.appendChild(pred);
      const self = document.createElement("span");
      self.textContent = "this";
      li.appendChild(self);
      return li;
    }
    const pred = document.createElement("span");
    pred.className = "predicate";
    pred.textContent = predicate + " → ";
    li.appendChild(pred);
    const tgt = document.createElement("a");
    tgt.textContent = (nodeIndex[targetId] && nodeIndex[targetId].name) || targetId;
    tgt.addEventListener("click", function () { selectNode(targetId, true); });
    li.appendChild(tgt);
    return li;
  }
  function showDetail(nodeId) {
    const data = nodeIndex[nodeId];
    if (!data) return;
    document.getElementById("detail-empty").hidden = true;
    const content = document.getElementById("detail-content");
    content.hidden = false;
    const chip = document.getElementById("detail-type");
    chip.textContent = data.type || "";
    chip.style.background = "";
    if (data.type && typeColor[data.type]) {
      chip.style.background = typeColor[data.type] + "33";
      chip.style.color = typeColor[data.type];
    }
    document.getElementById("detail-title").textContent = data.name || nodeId;
    document.getElementById("detail-id").textContent = data.id || nodeId;
    document.getElementById("detail-description").textContent = data.description || "—";
    document.getElementById("detail-source").textContent = data.source_doc || "—";
    const aliasesEl = document.getElementById("detail-aliases");
    if (data.aliases && data.aliases.length) aliasesEl.textContent = data.aliases.join(", ");
    else aliasesEl.textContent = "—";
    const badgesEl = document.getElementById("detail-badges");
    badgesEl.innerHTML = "";
    badgesEl.appendChild(makeBadge("current", "status-stable"));
    if (data.stale) {
      const label = data.stale_after ? ("stale — check again · " + data.stale_after) : "stale — check again";
      badgesEl.appendChild(makeBadge(label, "stale"));
    } else if (data.stale_after) {
      badgesEl.appendChild(makeBadge("fresh until " + data.stale_after, "fresh"));
    }
    const relEl = document.getElementById("detail-relations");
    relEl.innerHTML = "";
    const outLinks = outgoing[nodeId] || [];
    const inLinks = incoming[nodeId] || [];
    for (const l of outLinks) relEl.appendChild(relationItem(l.predicate, l.target, "out"));
    for (const l of inLinks) relEl.appendChild(relationItem(l.predicate, l.source, "in"));
    if (!outLinks.length && !inLinks.length) {
      const li = document.createElement("li");
      li.className = "muted";
      li.textContent = "No relations.";
      relEl.appendChild(li);
    }
  }
  document.getElementById("search").addEventListener("input", function (e) {
    searchQuery = e.target.value.trim().toLowerCase();
    recomputeDimming();
  });
  document.getElementById("filter-type").addEventListener("change", function (e) {
    typeFilter = e.target.value;
    recomputeDimming();
  });
  document.getElementById("reset").addEventListener("click", function () {
    fitCamera();
    clearSelection();
    const searchEl = document.getElementById("search");
    searchEl.value = "";
    searchQuery = "";
    typeFilter = "";
    typeSelect.value = "";
    recomputeDimming();
  });
  if (window.ResizeObserver) {
    new ResizeObserver(function () { resize(); }).observe(graphSection);
  }
  window.addEventListener("resize", resize);
  resize();
  recomputeDimming();
  fitCamera();
  const initial = nodes.slice().sort(function (a, b) { return (degree[b.id] || 0) - (degree[a.id] || 0); })[0] || nodes[0];
  if (initial) {
    selectedId = initial.id;
    showDetail(initial.id);
  } else {
    clearSelection();
  }
  requestAnimationFrame(frame);
})();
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
        alias_map: dict[str, list[str]] = {}
        for entity_id, alias in db.execute("SELECT entity_id, alias FROM aliases ORDER BY alias"):
            alias_map.setdefault(entity_id, []).append(alias)
        nodes = [
            {
                "id": row[0],
                "name": row[1],
                "type": row[2],
                "description": row[3],
                "source_doc": row[4],
                "stale_after": row[5],
                "stale": is_stale(row[5]),
                "aliases": alias_map.get(row[0], []),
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
    payload = json.dumps({"nodes": nodes, "links": links}, ensure_ascii=False).replace("</", "<\\/")
    summary = f"{len(nodes)} entities, {len(links)} relations"
    document = (
        TEMPLATE.replace("__TITLE__", html.escape(args.name))
        .replace("__NAME__", html.escape(args.name))
        .replace("__SUMMARY__", html.escape(summary))
        .replace("__NAME_DATA__", json.dumps(args.name).replace("</", "<\\/"))
        .replace("__GRAPH_DATA__", payload)
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(document, encoding="utf-8")
    print(f"{len(nodes)} entities, {len(links)} relations -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
