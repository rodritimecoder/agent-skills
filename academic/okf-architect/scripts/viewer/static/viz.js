(function () {
  const bundle = window.BUNDLE || { nodes: [], edges: [], bodies: {}, types: [], palette: {} };
  const bundleName = window.BUNDLE_NAME || "";
  document.title = bundleName + " — OKF Viewer";
  document.getElementById("bundle-name").textContent = bundleName;
  const typeColors = {
    "BigQuery Dataset": "#9a7ff0",
    "BigQuery Table": "#6ea8fe",
    "Reference": "#5fc9a7",
    "Metric": "#c084fc",
    "Attested Computation": "#a882ff",
    "Policy": "#e0b36a",
    "Skill": "#7dd3fc"
  };
  const defaultColor = "#9aa3b2";
  const accent = "#a882ff";
  const typeSelect = document.getElementById("filter-type");
  for (const t of bundle.types || []) {
    const opt = document.createElement("option");
    opt.value = t;
    opt.textContent = t;
    typeSelect.appendChild(opt);
  }
  const nodeIndex = {};
  for (const n of bundle.nodes || []) nodeIndex[n.data.id] = n.data;
  const backlinks = {};
  const neighbors = {};
  const degree = {};
  function addNeighbor(a, b) {
    if (!neighbors[a]) neighbors[a] = new Set();
    neighbors[a].add(b);
  }
  for (const edge of bundle.edges || []) {
    const source = edge.data.source;
    const target = edge.data.target;
    if (!backlinks[target]) backlinks[target] = [];
    backlinks[target].push(source);
    addNeighbor(source, target);
    addNeighbor(target, source);
    degree[source] = (degree[source] || 0) + 1;
    degree[target] = (degree[target] || 0) + 1;
  }
  function hashId(id) {
    let h = 2166136261;
    for (let i = 0; i < id.length; i++) {
      h ^= id.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }
  const nodes = (bundle.nodes || []).map(function (n, i) {
    const d = n.data;
    const deg = degree[d.id] || 0;
    const h = hashId(d.id);
    const angle = i * 2.399963 + ((h % 628) / 100);
    const dist = 24 + Math.sqrt(i + 1) * 52 + (h % 37);
    return {
      id: d.id,
      label: d.label || d.id,
      type: d.type || "",
      data: d,
      x: Math.cos(angle) * dist,
      y: Math.sin(angle) * dist * 0.75,
      vx: 0,
      vy: 0,
      r: Math.min(16, 5 + 3 * Math.sqrt(deg)),
      color: typeColors[d.type] || defaultColor,
      pinned: false
    };
  });
  const nodeById = {};
  for (const n of nodes) nodeById[n.id] = n;
  const edges = (bundle.edges || []).map(function (e) {
    return {
      source: e.data.source,
      target: e.data.target,
      sourceNode: nodeById[e.data.source],
      targetNode: nodeById[e.data.target]
    };
  }).filter(function (e) { return e.sourceNode && e.targetNode; });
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
    ctx.font = "11px -apple-system, BlinkMacSystemFont, \"Segoe UI\", system-ui, sans-serif";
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
        const hay = ((d.label || "") + " " + d.id + " " + ((d.tags || []).join(" "))).toLowerCase();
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
    for (const e of edges) {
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
    for (const e of edges) {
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
    }
    const selectedNeighbors = selectedId && neighbors[selectedId] ? neighbors[selectedId] : new Set();
    for (const n of nodes) {
      const p = worldToScreen(n.x, n.y);
      const sr = Math.max(2, n.r * cam.zoom);
      const isDim = dimmed.has(n.id);
      ctx.globalAlpha = isDim ? 0.18 : 1;
      ctx.shadowBlur = 0;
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
    ctx.font = "11px -apple-system, BlinkMacSystemFont, \"Segoe UI\", system-ui, sans-serif";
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
  let downHit = null;
  canvas.addEventListener("pointerdown", function (e) {
    const p = canvasPos(e);
    startX = p.x; startY = p.y; lastX = p.x; lastY = p.y;
    downHit = hitTest(p.x, p.y);
    dragging = true;
    dragNode = downHit;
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
    const wasDragNode = dragNode;
    if (wasDragNode) { wasDragNode.pinned = false; wasDragNode.vx = 0; wasDragNode.vy = 0; }
    dragging = false;
    dragNode = null;
    canvas.style.cursor = "grab";
    if (moved < 4) {
      const hit = hitTest(p.x, p.y);
      if (hit) selectNode(hit.id, false);
      else clearSelection();
    }
    downHit = null;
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
  function formatActorEvent(event) {
    if (!event) return "—";
    if (typeof event === "string") return event || "—";
    if (!event.by) return "—";
    return event.at ? event.by + " · " + event.at : String(event.by);
  }
  function asList(v) {
    if (!v) return [];
    return Array.isArray(v) ? v : [v];
  }
  function escapeHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function renderInline(text) {
    const codes = [];
    let out = text.replace(/`([^`]+)`/g, function (m, code) {
      codes.push("<code>" + code + "</code>");
      return "\u0000" + (codes.length - 1) + "\u0000";
    });
    out = out.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, function (m, label, href) {
      const inner = label.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/\*([^*]+)\*/g, "<em>$1</em>");
      return "<a href=\"" + href + "\">" + inner + "</a>";
    });
    out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    out = out.replace(/(^|[^A-Za-z0-9_])_([^_]+)_(?![A-Za-z0-9_])/g, "$1<em>$2</em>");
    out = out.replace(/\u0000(\d+)\u0000/g, function (m, idx) { return codes[Number(idx)]; });
    return out;
  }
  function splitCells(line) {
    let s = line.trim();
    if (s.startsWith("|")) s = s.slice(1);
    if (s.endsWith("|")) s = s.slice(0, -1);
    return s.split("|").map(function (c) { return c.trim(); });
  }
  function isTableSeparator(line) {
    return /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line) || /^\s*:?-{3,}:?\s*$/.test(line.trim());
  }
  function startsBlock(line) {
    const t = line.trim();
    if (!t) return true;
    if (/^```/.test(t)) return true;
    if (/^#{1,6}\s+/.test(t)) return true;
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(t)) return true;
    if (/^>\s?/.test(t)) return true;
    if (/^[-*+]\s+/.test(t)) return true;
    if (/^\d+[.)]\s+/.test(t)) return true;
    return false;
  }
  function renderMarkdown(md) {
    const escaped = escapeHtml(md || "");
    const lines = escaped.split("\n");
    const html = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      const trim = line.trim();
      if (!trim) { i++; continue; }
      if (/^```/.test(trim)) {
        const buf = [];
        i++;
        while (i < lines.length && !/^```/.test(lines[i].trim())) { buf.push(lines[i]); i++; }
        if (i < lines.length) i++;
        html.push("<pre><code>" + buf.join("\n") + "</code></pre>");
        continue;
      }
      const heading = line.match(/^\s*(#{1,6})\s+(.*)$/);
      if (heading) {
        const level = heading[1].length;
        html.push("<h" + level + ">" + renderInline(heading[2].trim()) + "</h" + level + ">");
        i++;
        continue;
      }
      if (/^(-{3,}|\*{3,}|_{3,})$/.test(trim)) {
        html.push("<hr>");
        i++;
        continue;
      }
      if (line.includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
        const headCells = splitCells(line);
        html.push("<table>");
        html.push("<tr>" + headCells.map(function (c) { return "<th>" + renderInline(c) + "</th>"; }).join("") + "</tr>");
        i += 2;
        while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
          const cells = splitCells(lines[i]);
          html.push("<tr>" + cells.map(function (c) { return "<td>" + renderInline(c) + "</td>"; }).join("") + "</tr>");
          i++;
        }
        html.push("</table>");
        continue;
      }
      if (/^>\s?/.test(trim)) {
        const buf = [];
        while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
          buf.push(lines[i].trim().replace(/^>\s?/, ""));
          i++;
        }
        html.push("<blockquote><p>" + renderInline(buf.join(" ")) + "</p></blockquote>");
        continue;
      }
      if (/^[-*+]\s+/.test(trim)) {
        const items = [];
        while (i < lines.length && /^[-*+]\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^[-*+]\s+/, ""));
          i++;
        }
        html.push("<ul>" + items.map(function (it) { return "<li>" + renderInline(it) + "</li>"; }).join("") + "</ul>");
        continue;
      }
      if (/^\d+[.)]\s+/.test(trim)) {
        const items = [];
        while (i < lines.length && /^\d+[.)]\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^\d+[.)]\s+/, ""));
          i++;
        }
        html.push("<ol>" + items.map(function (it) { return "<li>" + renderInline(it) + "</li>"; }).join("") + "</ol>");
        continue;
      }
      const buf = [trim];
      i++;
      while (i < lines.length && lines[i].trim() && !startsBlock(lines[i]) && !(lines[i].includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1]))) {
        buf.push(lines[i].trim());
        i++;
      }
      html.push("<p>" + renderInline(buf.join(" ")) + "</p>");
    }
    return html.join("\n");
  }
  function resolveTarget(href, fromId) {
    let path = href.split("#")[0];
    if (!path || /^[a-z][a-z0-9+.-]*:/i.test(path)) return null;
    try { path = decodeURIComponent(path); } catch (e) { return null; }
    const parts = path.startsWith("/") ? [] : fromId.split("/").slice(0, -1);
    for (const seg of path.split("/")) {
      if (seg === "" || seg === ".") continue;
      if (seg === "..") {
        if (!parts.length) return null;
        parts.pop();
      } else {
        parts.push(seg);
      }
    }
    let joined = parts.join("/");
    if (joined.endsWith(".md")) joined = joined.slice(0, -3);
    return joined || null;
  }
  function rewriteInternalLinks(root, fromId) {
    root.querySelectorAll("a[href]").forEach(function (a) {
      const href = a.getAttribute("href");
      if (!href) return;
      const target = resolveTarget(href, fromId);
      if (target && nodeIndex[target]) {
        a.className = "internal";
        a.setAttribute("href", "javascript:void(0)");
        a.addEventListener("click", function (e) {
          e.preventDefault();
          selectNode(target, true);
        });
        return;
      }
      a.className = "external";
      a.setAttribute("target", "_blank");
      a.setAttribute("rel", "noopener");
    });
  }
  function showDetail(conceptId) {
    const data = nodeIndex[conceptId];
    if (!data) return;
    document.getElementById("detail-empty").hidden = true;
    const content = document.getElementById("detail-content");
    content.hidden = false;
    const chip = document.getElementById("detail-type");
    chip.textContent = data.type || "";
    chip.style.background = "";
    document.getElementById("detail-title").textContent = data.label || conceptId;
    document.getElementById("detail-id").textContent = conceptId;
    document.getElementById("detail-description").textContent = data.description || "—";
    const resourceEl = document.getElementById("detail-resource");
    resourceEl.innerHTML = "";
    if (data.resource) {
      const a = document.createElement("a");
      a.href = data.resource;
      a.textContent = data.resource;
      a.target = "_blank";
      a.rel = "noopener";
      a.className = "external";
      resourceEl.appendChild(a);
    } else {
      resourceEl.textContent = "—";
    }
    const tagsEl = document.getElementById("detail-tags");
    if (data.tags && data.tags.length) tagsEl.textContent = data.tags.join(", ");
    else tagsEl.textContent = "—";
    const badgesEl = document.getElementById("detail-badges");
    badgesEl.innerHTML = "";
    const status = data.status || "stable";
    badgesEl.appendChild(makeBadge(status, "status-" + status));
    const tier = data.trust_tier || "unverified";
    badgesEl.appendChild(makeBadge(tier.replace(/-/g, " "), "trust-" + tier));
    if (data.stale) {
      const label = data.stale_after ? ("stale (since " + data.stale_after + ")") : "stale";
      badgesEl.appendChild(makeBadge(label, "stale"));
    } else if (data.stale_after) {
      badgesEl.appendChild(makeBadge("stale after " + data.stale_after, "fresh"));
    }
    document.getElementById("detail-generated").textContent = formatActorEvent(data.generated);
    const verifiedEl = document.getElementById("detail-verified");
    const verified = asList(data.verified);
    if (verified.length) verifiedEl.textContent = verified.map(formatActorEvent).join("; ");
    else verifiedEl.textContent = "—";
    const sourcesEl = document.getElementById("detail-sources");
    sourcesEl.innerHTML = "";
    const sources = asList(data.sources);
    if (sources.length) {
      const ul = document.createElement("ul");
      ul.className = "sources-list";
      for (const s of sources) {
        const li = document.createElement("li");
        const label = s.title || s.resource || s.id || "source";
        if (s.resource && /^https?:\/\//.test(s.resource)) {
          const a = document.createElement("a");
          a.href = s.resource;
          a.textContent = label;
          a.target = "_blank";
          a.rel = "noopener";
          a.className = "external";
          li.appendChild(a);
          const suffix = document.createElement("span");
          suffix.textContent = " (" + s.resource + ")";
          li.appendChild(suffix);
        } else {
          li.textContent = s.resource ? (label + " (" + s.resource + ")") : label;
        }
        ul.appendChild(li);
      }
      sourcesEl.appendChild(ul);
    } else {
      sourcesEl.textContent = "—";
    }
    const body = (bundle.bodies && bundle.bodies[conceptId]) || "";
    const bodyEl = document.getElementById("detail-body");
    bodyEl.innerHTML = renderMarkdown(body);
    rewriteInternalLinks(bodyEl, conceptId);
    const bl = backlinks[conceptId] || [];
    const blSection = document.getElementById("detail-backlinks");
    const blList = document.getElementById("backlinks-list");
    blList.innerHTML = "";
    if (bl.length) {
      blSection.hidden = false;
      for (const src of bl) {
        const li = document.createElement("li");
        const a = document.createElement("a");
        a.textContent = (nodeIndex[src] && nodeIndex[src].label) || src;
        a.dataset.target = src;
        a.addEventListener("click", function () { selectNode(src, true); });
        li.appendChild(a);
        const muted = document.createElement("span");
        muted.className = "muted";
        muted.textContent = " (" + src + ")";
        li.appendChild(muted);
        blList.appendChild(li);
      }
    } else {
      blSection.hidden = true;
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
  const initial = nodes.find(function (n) { return n.type === "BigQuery Dataset"; }) || nodes[0];
  if (initial) {
    selectedId = initial.id;
    showDetail(initial.id);
  } else {
    clearSelection();
  }
  requestAnimationFrame(frame);
})();
