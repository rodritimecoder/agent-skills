import argparse
import html
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from board import parse_plan_slices, read_snapshot

LEAD_NAMES = {"coordinator", "lead", "conductor", "orchestrator"}
BLOCKER_WORDS = ("escalat", "blocked")
RESOLVE_WORDS = ("fixed", "resolved", "pass")
POST_LIMIT = 8
KANBAN_COLS = [
    ("todo", "to do", "○", "todo"),
    ("needs", "needs you", "●", "needs"),
    ("doing", "doing", "◐", "doing"),
    ("check", "check", "●", "check"),
]

EXTRA_CSS = """
*, *::before, *::after { box-sizing: border-box; }
html { background: var(--ink); }
body {
  margin: 0;
  min-height: 100vh;
  background: var(--ink);
  color: var(--text);
  font-family: var(--font-mono);
  font-size: var(--fs-md);
  line-height: var(--lh);
  letter-spacing: var(--tracking);
  padding: var(--sp-4);
  display: grid;
  place-items: start center;
}
p { margin: 0; }
.page {
  width: 100%;
  max-width: 100%;
  display: grid;
  justify-items: center;
  gap: var(--sp-3);
}
.pc-win {
  display: grid;
  width: min(var(--win-max-w), 100%);
  max-width: 100%;
  min-width: 0;
  resize: both;
  overflow: auto;
  background: var(--ink);
  border: var(--bw-1) solid var(--border);
  border-radius: var(--r-md);
  color: var(--text);
}
.pc-win__bar {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  min-width: 0;
  padding: var(--sp-1) var(--sp-2);
  border-bottom: var(--bw-1) solid var(--border);
  border-radius: var(--r-md) var(--r-md) 0 0;
  font-size: var(--fs-xs);
  color: var(--dim);
}
.pc-win__lights { display: flex; flex: none; gap: var(--sp-1); }
.pc-win__light {
  display: block;
  width: var(--sp-2);
  height: var(--sp-2);
  border-radius: var(--r-sm);
  background: var(--border);
}
.pc-win__light--error { background: var(--error); }
.pc-win__light--warn { background: var(--warn); }
.pc-win__light--ok { background: var(--ok); }
.pc-win__path {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text);
  text-align: center;
}
.pc-win__chip {
  flex: none;
  padding: 0 var(--sp-1);
  border: var(--bw-1) solid var(--border);
  border-radius: var(--r-sm);
  color: var(--dim);
  white-space: nowrap;
}
.pc-win__body {
  display: grid;
  gap: var(--sp-2);
  min-width: 0;
  padding: var(--sp-2);
}
.pc-stack { display: grid; gap: 0; min-width: 0; }
.pc-line {
  display: flex;
  align-items: baseline;
  gap: var(--sp-1);
  min-width: 0;
  font-size: var(--fs-md);
  color: var(--text);
}
.pc-line__mark { flex: none; }
.pc-line__text {
  flex: 1 1 auto;
  min-width: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.pc-line--meta { font-size: var(--fs-xs); color: var(--dim); }
.pc-line--title { font-size: var(--fs-md); font-weight: 600; }
.pc-line--sec {
  font-size: var(--fs-md);
  color: var(--text);
  border-top: var(--bw-1) solid var(--border);
  padding-top: var(--sp-2);
}
.pc-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--sp-1) var(--sp-3);
  min-width: 0;
}
.pc-head__left { font-size: var(--fs-md); color: var(--text); font-weight: 600; }
.pc-head__right { font-size: var(--fs-xs); color: var(--dim); white-space: nowrap; }
.pc-sep { color: var(--dim); }
.pc-mark--todo { color: var(--dim); }
.pc-mark--needs { color: var(--error); }
.pc-mark--doing { color: var(--spin); }
.pc-mark--check { color: var(--ok); }
.st--wait { color: var(--dim); }
.st--work { color: var(--spin); }
.st--ok { color: var(--ok); }
.st--needs { color: var(--error); }
.pc-board { container-type: inline-size; display: grid; gap: var(--sp-2); min-width: 0; }
.kanban {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--sp-2);
  min-width: 0;
}
@container (max-width: 600px) {
  .kanban { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@container (max-width: 340px) {
  .kanban { grid-template-columns: 1fr; }
}
.pc-col {
  display: grid;
  grid-template-rows: auto 1fr;
  min-width: 0;
  background: var(--panel);
  border: var(--bw-1) solid var(--border);
  border-radius: var(--r-sm);
}
.pc-col__head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: var(--sp-1);
  min-width: 0;
  padding: 0 var(--sp-2);
  border-bottom: var(--bw-1) solid var(--border);
  font-size: var(--fs-xs);
  color: var(--text);
}
.pc-col__count { color: var(--text); }
.pc-col__body { display: grid; gap: 0; min-width: 0; }
.pc-card { min-width: 0; padding: var(--sp-1) var(--sp-2); }
.pc-card + .pc-card { border-top: var(--bw-1) solid var(--border); }
.pc-col__empty { padding: var(--sp-1) var(--sp-2); }
.pc-card .pc-line { font-size: var(--fs-sm); }
.pc-card .pc-line--meta { font-size: var(--fs-xs); color: var(--dim); }
.pc-card__id { font-weight: 600; }
.pc-table { display: grid; gap: 0; min-width: 0; }
.pc-table__row {
  display: grid;
  align-items: baseline;
  gap: var(--sp-2);
  min-width: 0;
  font-size: var(--fs-sm);
  color: var(--text);
}
.pc-table__row > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pc-table__head { font-size: var(--fs-xs); color: var(--dim); }
.pc-roster .pc-table__row { grid-template-columns: 13ch 8ch 7ch 6ch minmax(0, 1fr); }
.pc-posts .post {
  display: grid;
  grid-template-columns: 1ch 4ch 5ch minmax(13ch, 1.1fr) minmax(0, 2.4fr);
  gap: var(--sp-2);
  align-items: baseline;
  min-width: 0;
  font-size: var(--fs-sm);
  color: var(--text);
  padding: 0 var(--sp-1);
}
.pc-posts .post > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pc-posts .post.is-filtered { display: none; }
.pc-posts .post__mark { color: var(--dim); }
.pc-posts .post.is-sel .post__mark { color: var(--accent); }
.pc-posts .post__seq { color: var(--dim); }
.pc-posts .post__time { color: var(--dim); }
.pc-posts .post__route { color: var(--dim); }
.pc-posts .post.is-sel .post__route { color: var(--text); }
.pc-posts .post__text { color: var(--text); }
.pc-posts .post.is-sel .post__text { font-weight: 600; }
.pc-msg {
  border-top: var(--bw-1) solid var(--border);
  padding-top: var(--sp-2);
  display: grid;
  gap: var(--sp-1);
  min-width: 0;
}
.pc-msg__head { font-size: var(--fs-sm); color: var(--text); }
.pc-msg__body {
  font-size: var(--fs-sm);
  color: var(--text);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  padding-left: var(--sp-4);
}
.pc-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--sp-1) var(--sp-3);
  min-width: 0;
}
.pc-key {
  display: inline-flex;
  align-items: baseline;
  gap: var(--sp-1);
  padding: 0 var(--sp-2);
  border: var(--bw-1) solid var(--border);
  border-radius: var(--r-sm);
  font-size: var(--fs-xs);
  line-height: var(--lh);
  color: var(--dim);
  background: transparent;
  white-space: nowrap;
}
.pc-key b { color: var(--text); font-weight: 600; }
.pc-keybar {
  justify-content: flex-end;
  gap: var(--sp-1);
  padding-top: var(--sp-1);
  border-top: var(--bw-1) solid var(--border);
}
.pc-work {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  min-width: 0;
  font-size: var(--fs-sm);
  color: var(--text);
}
.pc-work__rule {
  flex: 1 1 0;
  min-width: var(--sp-4);
  border-top: var(--bw-1) solid var(--border);
}
.pc-work__text { flex: none; }
.pc-meter {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-1) var(--sp-2);
  min-width: 0;
  padding-top: var(--sp-1);
  border-top: var(--bw-1) solid var(--border);
  font-size: var(--fs-xs);
  color: var(--dim);
}
.pc-meter__seg {
  display: inline-flex;
  align-items: baseline;
  gap: var(--sp-1);
  white-space: nowrap;
}
.pc-meter__seg--tight { gap: 0; }
.pc-meter__value { color: var(--text); }
.pc-meter__sep { color: var(--dim); }
.pc-meter__bar {
  display: inline-block;
  align-self: center;
  width: 8ch;
  height: calc(var(--bw-1) * 2);
  background: var(--border);
}
.pc-meter__bar i {
  display: block;
  height: 100%;
  width: var(--fill, 0%);
  background: var(--accent);
}
.pc-status {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--sp-1) var(--sp-3);
  min-width: 0;
  padding-top: var(--sp-1);
  border-top: var(--bw-1) solid var(--border);
  font-size: var(--fs-sm);
  color: var(--text);
}
.pc-status__group {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--sp-1) var(--sp-2);
  min-width: 0;
}
.pc-status__dot { flex: none; }
.pc-status__dot--ok { color: var(--ok); }
.pc-status__dot--error { color: var(--error); }
.pc-status__dot--idle { color: var(--dim); }
.pc-status__meta { color: var(--dim); }
.pc-status__sep { color: var(--dim); }
.is-hidden { display: none; }
.pc-spin {
  display: inline-block;
  color: var(--spin);
  animation: pc-spin var(--spin-cycle) steps(8) infinite;
}
@keyframes pc-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation: none !important;
    transition: none !important;
  }
}
@media (max-width: 700px) {
  body { padding: var(--sp-3) var(--sp-2); }
  .page { gap: var(--sp-4); }
}
"""

KEYS_JS = """
const tile = document.getElementById("tile");
const posts = [...document.querySelectorAll(".post")];
const msgHead = document.getElementById("msg-head");
const msgBody = document.getElementById("msg-body");
const msgPanel = document.getElementById("message-panel");
const followEl = document.getElementById("follow");
const filterEl = document.getElementById("filter");
const ageEl = document.getElementById("age");
const rosterPanel = document.getElementById("roster-panel");
const COLS = { "1": "80ch", "2": "100ch", "3": "120ch" };
const FILTERS = [
  { label: "anyone", test: () => true },
  { label: "needs", test: (p) => p.dataset.blocked === "1" },
  { label: "done", test: (p) => p.dataset.done === "1" },
];
let follow = true;
let filterIdx = 0;
let sel = Math.max(0, posts.findIndex((p) => p.classList.contains("is-sel")));
function paint() {
  posts.forEach((p, i) => {
    const isSel = i === sel;
    p.classList.toggle("is-sel", isSel);
    const mark = p.querySelector(".post__mark");
    if (mark) mark.textContent = isSel ? ">" : " ";
  });
  const p = posts[sel];
  if (p && msgHead && msgBody) {
    const lines = p.dataset.lines || "1";
    msgHead.textContent = `Message · #${p.dataset.seq} ${p.dataset.sender} → ${p.dataset.route || "all"} · ${p.dataset.time} · lines 1–${lines} of ${lines}`;
    msgBody.textContent = p.dataset.text || "";
  }
}
function visiblePosts() {
  return posts.map((p, i) => ({ p, i })).filter((x) => !x.p.classList.contains("is-filtered"));
}
function move(delta) {
  const vis = visiblePosts();
  if (!vis.length) return;
  const cur = vis.findIndex((x) => x.i === sel);
  const next = cur < 0 ? 0 : Math.max(0, Math.min(vis.length - 1, cur + delta));
  sel = vis[next].i;
  paint();
}
function applyFilter() {
  const f = FILTERS[filterIdx];
  if (filterEl) filterEl.textContent = f.label;
  posts.forEach((p) => p.classList.toggle("is-filtered", !f.test(p)));
  if (posts[sel] && posts[sel].classList.contains("is-filtered")) {
    const vis = visiblePosts();
    sel = vis.length ? vis[0].i : Math.max(0, sel);
  }
  paint();
}
function updateAge() {
  if (!ageEl) return;
  const ts = Date.parse(ageEl.dataset.lastTs || "");
  if (!Number.isFinite(ts)) return;
  const sec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  ageEl.textContent = sec < 60 ? `${sec}s` : sec < 3600 ? `${Math.floor(sec / 60)}m` : `${Math.floor(sec / 3600)}h`;
}
document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const key = e.key.toLowerCase();
  if (key === "arrowdown" || key === "j") {
    move(1);
  } else if (key === "arrowup" || key === "k") {
    move(-1);
  } else if (key === "enter" && msgPanel) {
    msgPanel.classList.toggle("is-hidden");
  } else if (key === "f") {
    follow = !follow;
    if (followEl) followEl.textContent = follow ? "on" : "off";
  } else if (key === "p") {
    filterIdx = (filterIdx + 1) % FILTERS.length;
    applyFilter();
  } else if (key === "o" && rosterPanel) {
    rosterPanel.classList.toggle("is-hidden");
  } else if (key === "r") {
    window.location.reload();
  } else if (COLS[key]) {
    if (tile) tile.style.width = COLS[key];
  }
});
paint();
updateAge();
setInterval(updateAge, 1000);
if (LIVE_MS > 0) {
  const scrollKey = `kem-team-board-scroll:${location.pathname}`;
  try {
    const saved = sessionStorage.getItem(scrollKey);
    if (saved !== null) window.scrollTo(0, Number(saved));
    window.addEventListener("beforeunload", () => sessionStorage.setItem(scrollKey, String(window.scrollY)));
  } catch (err) {
  }
  setTimeout(() => window.location.reload(), LIVE_MS);
}
"""


def find_look_dir() -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    look_dir = repo_root / "multimodal" / "design-pack" / "looks" / "pi-console"
    if not (look_dir / "tokens.css").is_file():
        raise FileNotFoundError(f"pi-console look tokens not found at {look_dir}")
    return look_dir


def esc(value: object) -> str:
    return html.escape(str(value))


def find_blocked_agents(entries: list[dict]) -> dict[str, dict]:
    blocked: dict[str, dict] = {}
    for entry in entries:
        agent = str(entry.get("agent", "")).lower()
        text = str(entry.get("text", "")).lower()
        if entry.get("done"):
            blocked.pop(agent, None)
        elif any(word in text for word in BLOCKER_WORDS):
            blocked[agent] = entry
    return blocked


def match_slice_numbers(text: str, total_slices: int) -> list[int]:
    matched: set[int] = set()
    for pat in (r"\[s(\d+)\]", r"\bslice\s*(\d+)\b"):
        for hit in re.findall(pat, text, flags=re.IGNORECASE):
            num = int(hit)
            if 1 <= num <= total_slices:
                matched.add(num)
    return sorted(matched)


def extract_slice_label(text: str, num: int) -> tuple[str, str]:
    cleaned = re.sub(r"^\s*\d+[.)]\s*", "", text).strip()
    cleaned = re.sub(r"^\s*\[s\d+\]\s*", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"^\s*slice\s*\d+\s*[:—-]\s*", "", cleaned, flags=re.IGNORECASE).strip()
    return f"S{num}", cleaned or text.strip()


def build_kanban_columns(
    slices: list[dict],
    entries: list[dict],
    agents: list[dict],
    blocked_agents: dict[str, dict],
) -> dict[str, list[dict]]:
    cols: dict[str, list[dict]] = {"todo": [], "needs": [], "doing": [], "check": []}
    if slices:
        state_by_num: dict[int, dict] = {
            idx + 1: {
                "owner": "",
                "seq": 0,
                "touched": False,
                "blocked": False,
                "done_msg": False,
                "note": "",
            }
            for idx in range(len(slices))
        }
        blocked_with_slice: set[str] = set()
        for entry in entries:
            text = str(entry.get("text", ""))
            lowered = text.lower()
            agent = str(entry.get("agent", ""))
            seq = int(entry.get("seq", 0))
            is_done = bool(entry.get("done"))
            nums = match_slice_numbers(text, len(slices))
            for num in nums:
                info = state_by_num[num]
                info["touched"] = True
                info["seq"] = seq
                if agent:
                    info["owner"] = agent
                if is_done:
                    info["done_msg"] = True
                    info["blocked"] = False
                    info["note"] = "done"
                elif any(word in lowered for word in BLOCKER_WORDS):
                    info["blocked"] = True
                    info["note"] = "blocked"
                    blocked_with_slice.add(agent.lower())
                elif any(word in lowered for word in RESOLVE_WORDS):
                    info["blocked"] = False
                    info["note"] = "re-check"
                else:
                    info["note"] = "active"
            if is_done:
                blocked_with_slice.discard(agent.lower())
        for idx, item in enumerate(slices):
            num = idx + 1
            info = state_by_num[num]
            card_id, title = extract_slice_label(item["text"], num)
            if item["done"]:
                target = "check"
            elif info["blocked"]:
                target = "needs"
            elif info["done_msg"]:
                target = "check"
            elif info["touched"]:
                target = "doing"
            else:
                target = "todo"
            cols[target].append(
                {
                    "id": card_id,
                    "title": title,
                    "owner": info["owner"],
                    "seq": info["seq"],
                    "state": info["note"],
                }
            )
        for agent_key, entry in blocked_agents.items():
            if agent_key in blocked_with_slice:
                continue
            cols["needs"].append(
                {
                    "id": "BLK",
                    "title": str(entry.get("text", "")),
                    "owner": str(entry.get("agent", "")),
                    "seq": int(entry.get("seq", 0)),
                    "state": "blocked",
                }
            )
        return cols

    for info in agents:
        agent = str(info["agent"])
        agent_key = agent.lower()
        card = {
            "id": "AGT",
            "title": "done" if info["done"] else "active",
            "owner": agent,
            "seq": int(info["last_seq"]),
            "state": "",
        }
        if info["done"]:
            cols["check"].append(card)
        elif agent_key in blocked_agents:
            card["title"] = str(blocked_agents[agent_key].get("text", "blocked"))
            card["state"] = "blocked"
            cols["needs"].append(card)
        else:
            cols["doing"].append(card)
    return cols


def build_roster(
    agents: list[dict],
    entries: list[dict],
    cols: dict[str, list[dict]],
    blocked_agents: dict[str, dict],
) -> list[dict]:
    doing_by_owner: dict[str, list[str]] = {}
    for card in cols.get("doing", []):
        owner = str(card.get("owner", "")).lower()
        if owner:
            doing_by_owner.setdefault(owner, []).append(str(card.get("title", "")))
    post_counts: dict[str, int] = {}
    for entry in entries:
        key = str(entry.get("agent", "")).lower()
        post_counts[key] = post_counts.get(key, 0) + 1
    rows: list[dict] = []
    for info in agents:
        name = str(info["agent"])
        key = name.lower()
        if key in blocked_agents:
            state, kind, glyph = "blocked", "needs", "●"
            now = str(blocked_agents[key].get("text", "blocked"))
        elif info["done"]:
            state, kind, glyph = "done", "ok", "●"
            now = "done"
        elif "monitor" in key:
            state, kind, glyph = "rules", "wait", "○"
            now = "rule-based · checks every 30s"
        elif key in doing_by_owner:
            state, kind, glyph = "working", "work", "◐"
            now = " · ".join(doing_by_owner[key])
        else:
            state, kind, glyph = "waiting", "wait", "○"
            now = "parked until you or an @mention" if key in LEAD_NAMES else "parked"
        rows.append(
            {
                "name": name,
                "state": state,
                "kind": kind,
                "glyph": glyph,
                "last": f"#{int(info['last_seq'])}" if int(info["last_seq"]) > 0 else "—",
                "posts": post_counts.get(key, 0),
                "now": now,
            }
        )
    return rows


def render_kanban(
    cols: dict[str, list[dict]],
    total_units: int,
    unit_label: str,
    needs_count: int,
) -> str:
    col_html: list[str] = []
    for key, label, glyph, mark in KANBAN_COLS:
        cards = cols[key]
        if not cards:
            body = (
                '<p class="pc-line pc-line--meta pc-col__empty">'
                f'<span class="pc-line__mark pc-mark--{mark}">{glyph}</span>'
                '<span class="pc-line__text">empty</span></p>'
            )
        else:
            card_parts: list[str] = []
            for card in cards:
                owner = f"@{card['owner']}" if card["owner"] else "unassigned"
                seq = f"#{card['seq']}" if card["seq"] > 0 else "—"
                meta_bits = [esc(owner), seq]
                if card["state"]:
                    meta_bits.append(esc(card["state"]))
                meta = " · ".join(meta_bits)
                card_parts.append(
                    '<div class="pc-card">'
                    '<p class="pc-line">'
                    f'<span class="pc-line__mark pc-mark--{mark}">{glyph}</span>'
                    f'<span class="pc-line__text"><b class="pc-card__id">{esc(card["id"])}</b> · {esc(card["title"])}</span>'
                    '</p>'
                    f'<p class="pc-line pc-line--meta"><span class="pc-line__text">{meta}</span></p>'
                    '</div>'
                )
            body = "".join(card_parts)
        col_html.append(
            f'<section class="pc-col" data-col="{key}">'
            f'<div class="pc-col__head"><span class="pc-col__title">[{label}]</span>'
            f'<span class="pc-col__count">{len(cards)}</span></div>'
            f'<div class="pc-col__body">{body}</div>'
            '</section>'
        )
    title_bits = [f"Kanban · {total_units} {unit_label}"]
    if needs_count:
        title_bits.append(f"{needs_count} needs you")
    return (
        '<section class="pc-board">'
        f'<p class="pc-line pc-line--title"><span class="pc-line__text">{" · ".join(title_bits)}</span></p>'
        f'<div class="kanban">{"".join(col_html)}</div>'
        '</section>'
    )


def render_roster(rows: list[dict]) -> str:
    working = sum(1 for row in rows if row["state"] == "working")
    blocked = sum(1 for row in rows if row["state"] == "blocked")
    if rows:
        chips = []
        for row in rows:
            chips.append(
                f'<span class="st--{row["kind"]}">{row["glyph"]}</span> {esc(row["name"])}'
            )
        summary = f'<b>Roster</b> · {working} working · {blocked} blocked · '
        summary += ' <span class="pc-sep">·</span> '.join(chips)
    else:
        summary = "<b>Roster</b> · 0 members"
    table_rows = [
        '<div class="pc-table__row pc-table__head">'
        '<span>member</span><span>state</span><span>last</span><span>posts</span><span>now</span></div>'
    ]
    for row in rows:
        table_rows.append(
            '<div class="pc-table__row">'
            f'<span><span class="st--{row["kind"]}">{row["glyph"]}</span> {esc(row["name"])}</span>'
            f'<span class="st--{row["kind"]}">{esc(row["state"])}</span>'
            f'<span>{esc(row["last"])}</span>'
            f'<span>{row["posts"]}</span>'
            f'<span>{esc(row["now"])}</span>'
            '</div>'
        )
    return (
        f'<p class="pc-line pc-line--meta"><span class="pc-line__text">{summary}</span></p>'
        f'<div class="pc-table pc-roster is-hidden" id="roster-panel">{"".join(table_rows)}</div>'
    )


def format_post_time(ts: str) -> str:
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt.strftime("%H:%M")
    except ValueError:
        return "--:--"


def format_age(ts: str) -> str:
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        sec = max(0, int((datetime.now(timezone.utc) - dt).total_seconds()))
    except ValueError:
        return "—"
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m"
    return f"{sec // 3600}h"


def post_route(entry: dict) -> str:
    mentions = entry.get("mentions") or []
    return ", ".join(str(m) for m in mentions) if mentions else "all"


def render_posts(entries: list[dict], selected_seq: int) -> str:
    if not entries:
        return '<p class="pc-line pc-line--meta"><span class="pc-line__text">No board messages yet.</span></p>'
    recent = entries[-POST_LIMIT:]
    hidden = len(entries) - len(recent)
    rows: list[str] = []
    if hidden > 0:
        rows.append(
            f'<p class="pc-line pc-line--meta"><span class="pc-line__text">… {hidden} earlier posts</span></p>'
        )
    for entry in recent:
        seq = int(entry.get("seq", 0))
        sender = str(entry.get("agent", ""))
        route = post_route(entry)
        text = str(entry.get("text", ""))
        tm = format_post_time(str(entry.get("ts", "")))
        lines = max(1, len(text.splitlines()))
        selected = seq == selected_seq
        sel_cls = " is-sel" if selected else ""
        blocked_flag = "1" if any(word in text.lower() for word in BLOCKER_WORDS) else "0"
        done_flag = "1" if entry.get("done") else "0"
        rows.append(
            f'<div class="post{sel_cls}" data-seq="{seq}" data-time="{esc(tm)}" '
            f'data-sender="{esc(sender)}" data-route="{esc(route)}" data-text="{esc(text)}" '
            f'data-lines="{lines}" data-blocked="{blocked_flag}" data-done="{done_flag}">'
            f'<span class="post__mark">{"&gt;" if selected else " "}</span>'
            f'<span class="post__seq">#{seq}</span>'
            f'<span class="post__time">{esc(tm)}</span>'
            f'<span class="post__route">{esc(sender)} → {esc(route)}</span>'
            f'<span class="post__text">{esc(text)}</span>'
            '</div>'
        )
    return f'<div class="pc-posts pc-stack">{"".join(rows)}</div>'


def render_message(entry: dict | None) -> str:
    if not entry:
        return ""
    seq = int(entry.get("seq", 0))
    sender = str(entry.get("agent", ""))
    route = post_route(entry)
    tm = format_post_time(str(entry.get("ts", "")))
    text = str(entry.get("text", ""))
    lines = max(1, len(text.splitlines()))
    return (
        '<div class="pc-msg" id="message-panel">'
        f'<p class="pc-msg__head" id="msg-head">Message · #{seq} {esc(sender)} → {esc(route)} · {esc(tm)} · lines 1–{lines} of {lines}</p>'
        f'<p class="pc-msg__body" id="msg-body">{esc(text)}</p>'
        '</div>'
    )


def render_work(
    entries: list[dict],
    agents: list[dict],
    blocked_agents: dict[str, dict],
    doing_count: int,
    done_units: int,
    total_units: int,
) -> str:
    if not entries and not agents:
        text = "waiting for posts"
    elif blocked_agents:
        parts = [f"{len(blocked_agents)} blocked"]
        if doing_count:
            parts.insert(0, f"{doing_count} working")
        text = " · ".join(parts) + " · follow scrolls on new posts"
    elif total_units and done_units == total_units:
        text = "all done"
    elif doing_count:
        text = f"{doing_count} working · follow scrolls on new posts"
    else:
        text = "idle"
    return (
        '<div class="pc-work">'
        '<span class="pc-work__rule" aria-hidden="true"></span>'
        '<span class="pc-spin" aria-hidden="true">◐</span>'
        f'<span class="pc-work__text">{esc(text)}</span>'
        '<span class="pc-work__rule" aria-hidden="true"></span>'
        '</div>'
    )


def render_html(
    board_path: str,
    head: int,
    entries: list[dict],
    agents: list[dict],
    slices: list[dict],
    tokens_css: str,
    refresh_ms: int = 0,
) -> str:
    path = Path(board_path)
    title_path = path.parent.name or path.name
    blocked_agents = find_blocked_agents(entries)
    cols = build_kanban_columns(slices, entries, agents, blocked_agents)
    if slices:
        total_units = len(slices)
        done_units = sum(1 for item in slices if item["done"])
        unit_label = "slices"
    else:
        total_units = len(agents)
        done_units = sum(1 for info in agents if info["done"])
        unit_label = "agents"
    needs_count = len(cols["needs"])
    doing_count = len(cols["doing"])
    pct = round((done_units / total_units) * 100) if total_units else 0
    status_msg = f"head {head} · {len(entries)} messages"
    if agents and done_units == total_units and total_units > 0:
        status_msg = f"all {total_units} done · head {head}"
    if blocked_agents:
        dot, dot_cls = "●", "pc-status__dot--error"
    elif entries and (doing_count > 0 or (total_units and done_units == total_units)):
        dot, dot_cls = "●", "pc-status__dot--ok"
    else:
        dot, dot_cls = "○", "pc-status__dot--idle"
    last_entry = entries[-1] if entries else None
    last_ts = str(last_entry.get("ts", "")) if last_entry else ""
    age_text = format_age(last_ts) if last_ts else "—"
    selected_seq = int(last_entry.get("seq", 0)) if last_entry else 0
    roster_rows = build_roster(agents, entries, cols, blocked_agents)
    safe_title = esc(title_path)
    safe_name = esc(path.name or "board.jsonl")
    keys = [
        ("↑↓", "select"),
        ("enter", "expand"),
        ("f", "follow"),
        ("p", "filter"),
        ("o", "roster"),
        ("1 2 3", "cols"),
        ("r", "reload"),
    ]
    keybar = "".join(
        f'<span class="pc-key"><b>{esc(k)}</b> {esc(a)}</span>' for k, a in keys
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>kem-team-board · {safe_title}</title>
<style>
{tokens_css}
{EXTRA_CSS}
</style>
</head>
<body>
<main class="page">
  <article class="pc-win" id="tile" aria-label="team board terminal">
    <div class="pc-win__bar">
      <span class="pc-win__lights" aria-hidden="true"><i class="pc-win__light pc-win__light--error"></i><i class="pc-win__light pc-win__light--warn"></i><i class="pc-win__light pc-win__light--ok"></i></span>
      <span class="pc-win__path">pi › kem-team-board › {safe_title} › {safe_name}</span>
      <span class="pc-win__chip">team-board</span>
    </div>
    <div class="pc-win__body">
      <div class="pc-head">
        <span class="pc-head__left">Board {safe_title} · {len(entries)} posts · <span id="age" data-last-ts="{esc(last_ts)}">{esc(age_text)}</span> · [follow: <span id="follow">on</span>]</span>
        <span class="pc-head__right">pi-console · 4 cols · {done_units}/{total_units} done</span>
      </div>
      {render_kanban(cols, total_units, unit_label, needs_count)}
      {render_roster(roster_rows)}
      <p class="pc-line pc-line--sec"><span class="pc-line__text"><b>Posts</b> · {len(entries)} · from: anyone · to: <span id="filter">anyone</span></span></p>
      {render_posts(entries, selected_seq)}
      {render_message(last_entry)}
      {render_work(entries, agents, blocked_agents, doing_count, done_units, total_units)}
      <div class="pc-row pc-keybar" aria-label="terminal shortcuts">{keybar}</div>
      <div class="pc-meter">
        <span class="pc-meter__seg"><span class="pc-spin" aria-hidden="true">◐</span></span>
        <span class="pc-meter__seg">head <span class="pc-meter__value">{head}</span></span>
        <span class="pc-meter__seg">{len(entries)} msg</span>
        <span class="pc-meter__seg">{len(agents)} agents</span>
        <span class="pc-meter__bar" aria-hidden="true"><i style="--fill:{pct}%"></i></span>
        <span class="pc-meter__seg pc-meter__seg--tight">{done_units}/{total_units}</span>
      </div>
      <div class="pc-status">
        <span class="pc-status__group"><span class="pc-status__dot {dot_cls}">{dot}</span><span>team-board · {esc(status_msg)}</span></span>
        <span class="pc-status__group"><span class="pc-status__meta">{done_units}/{total_units} done</span><span class="pc-status__sep">·</span><span class="pc-status__meta">{pct}%</span><span class="pc-status__sep">·</span><span class="pc-status__meta">pi-console</span></span>
      </div>
    </div>
  </article>
</main>
<script>
const LIVE_MS = {int(refresh_ms)};
{KEYS_JS}
</script>
</body>
</html>
"""


def stat_sig(path: str | None) -> tuple[int, int] | None:
    if not path:
        return None
    target = Path(path)
    if not target.is_file():
        return None
    st = target.stat()
    return (st.st_mtime_ns, st.st_size)


def render_to_file(
    board_path: str,
    plan_path: str | None,
    out_path: Path,
    look_dir: Path,
    refresh_ms: int,
) -> None:
    tokens_css = (look_dir / "tokens.css").read_text(encoding="utf-8")
    head, entries, agents = read_snapshot(board_path)
    slices = parse_plan_slices(plan_path)
    rendered = render_html(
        board_path,
        head,
        entries,
        agents,
        slices,
        tokens_css,
        refresh_ms=refresh_ms,
    )
    tmp_path = out_path.with_name(out_path.name + ".tmp")
    tmp_path.write_text(rendered, encoding="utf-8")
    os.replace(tmp_path, out_path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="viz.py")
    parser.add_argument("board")
    parser.add_argument("--plan", default=None)
    parser.add_argument("-o", "--output", default=None)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--interval", type=float, default=1.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    board_path = Path(args.board)
    if not board_path.is_file():
        print(f"error: board file not found: {args.board}", file=sys.stderr)
        return 2
    if args.plan and not Path(args.plan).is_file():
        print(f"error: plan file not found: {args.plan}", file=sys.stderr)
        return 2
    look_dir = find_look_dir()
    out_path = Path(args.output) if args.output else board_path.resolve().parent / "board.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not args.watch:
        render_to_file(str(board_path), args.plan, out_path, look_dir, 0)
        print(f"wrote {out_path}")
        return 0
    interval = max(0.1, float(args.interval))
    refresh_ms = max(1, round(interval * 1000))
    last_sig = None
    try:
        while True:
            sig = (stat_sig(args.board), stat_sig(args.plan))
            if sig != last_sig:
                try:
                    render_to_file(str(board_path), args.plan, out_path, look_dir, refresh_ms)
                    print(f"wrote {out_path}", flush=True)
                except OSError as exc:
                    print(f"error: {exc}", file=sys.stderr, flush=True)
                last_sig = sig
            time.sleep(interval)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
