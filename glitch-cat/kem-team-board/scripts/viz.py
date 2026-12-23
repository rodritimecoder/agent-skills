import argparse
import html
import re
import sys
from pathlib import Path

from board import parse_plan_slices, read_snapshot

LEAD_NAMES = {"coordinator", "lead", "conductor", "orchestrator"}
BLOCKER_WORDS = ("escalat", "blocked")
RESOLVE_WORDS = ("fixed", "resolved", "pass")
KANBAN_COLS = [
    ("todo", "to do", "pc-col--todo", "○", "pc-mark--todo"),
    ("needs", "needs you", "pc-col--needs", "●", "pc-mark--needs"),
    ("doing", "doing", "pc-col--doing", "◐", "pc-mark--doing"),
    ("check", "check", "pc-col--check", "●", "pc-mark--check"),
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
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text);
}
.pc-win__chip {
  flex: none;
  margin-left: auto;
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
.pc-line__seq { flex: none; color: var(--dim); }
.pc-line__agent { flex: none; color: var(--text); font-weight: 600; }
.pc-line--meta { font-size: var(--fs-xs); color: var(--dim); }
.pc-line--title { font-size: var(--fs-lg); font-weight: 600; }
.pc-line__id { color: var(--text); font-weight: 600; }
.pc-mark--todo { color: var(--dim); }
.pc-mark--needs { color: var(--error); }
.pc-mark--doing { color: var(--spin); }
.pc-mark--check { color: var(--ok); }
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
const feed = document.getElementById("feed-body");
const lblFeed = document.getElementById("lbl-feed");
const COLS = { "1": "80ch", "2": "100ch", "3": "120ch" };
document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const key = e.key.toLowerCase();
  if (COLS[key]) {
    if (tile) tile.style.width = COLS[key];
  } else if (key === "f") {
    if (feed) {
      const hidden = feed.classList.toggle("is-hidden");
      if (lblFeed) lblFeed.textContent = hidden ? "open" : "fold";
    }
  } else if (key === "r") {
    window.location.reload();
  }
});
"""


def find_look_dir() -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    look_dir = repo_root / "multimodal" / "design-pack" / "looks" / "pi-console"
    if not (look_dir / "tokens.css").is_file():
        raise FileNotFoundError(f"pi-console look tokens not found at {look_dir}")
    return look_dir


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


def render_kanban(cols: dict[str, list[dict]], done_units: int, total_units: int) -> str:
    col_html: list[str] = []
    for key, label, col_cls, glyph, mark_cls in KANBAN_COLS:
        cards = cols[key]
        if not cards:
            body = (
                '<p class="pc-line pc-line--meta pc-col__empty">'
                '<span class="pc-line__mark">○</span>'
                '<span class="pc-line__text">empty</span></p>'
            )
        else:
            card_parts: list[str] = []
            for card in cards:
                owner = f"@{card['owner']}" if card["owner"] else "unassigned"
                seq = f"#{card['seq']}" if card["seq"] > 0 else "—"
                meta_bits = [html.escape(owner), seq]
                if card["state"]:
                    meta_bits.append(html.escape(card["state"]))
                meta = " · ".join(meta_bits)
                card_parts.append(
                    '<div class="pc-card">'
                    '<p class="pc-line">'
                    f'<span class="pc-line__mark {mark_cls}">{glyph}</span>'
                    f'<span class="pc-line__text"><b class="pc-line__id">{html.escape(card["id"])}</b> · {html.escape(card["title"])}</span>'
                    '</p>'
                    f'<p class="pc-line pc-line--meta"><span class="pc-line__text">{meta}</span></p>'
                    '</div>'
                )
            body = "".join(card_parts)
        col_html.append(
            f'<section class="pc-col {col_cls}" data-col="{key}">'
            f'<div class="pc-col__head"><span class="pc-col__title">[{label}]</span>'
            f'<span class="pc-col__count">{len(cards)}</span></div>'
            f'<div class="pc-col__body">{body}</div>'
            '</section>'
        )
    return (
        '<div class="pc-board">'
        f'<p class="pc-line pc-line--meta"><span class="pc-line__text">┌─ kanban · {done_units} of {total_units} done</span></p>'
        f'<div class="kanban">{"".join(col_html)}</div>'
        '<p class="pc-line pc-line--meta"><span class="pc-line__text">└─</span></p>'
        '</div>'
    )


def render_feed(entries: list[dict]) -> str:
    if not entries:
        return '<p class="pc-line pc-line--meta"><span class="pc-line__text">No board messages yet.</span></p>'
    rows: list[str] = []
    for entry in entries:
        if entry.get("done"):
            mark = '<span class="pc-line__mark pc-mark--check">●</span>'
        else:
            mark = '<span class="pc-line__mark">·</span>'
        rows.append(
            '<p class="pc-line">'
            f'{mark}'
            f'<span class="pc-line__seq">#{int(entry.get("seq", 0))}</span>'
            f'<span class="pc-line__agent">@{html.escape(str(entry.get("agent", "")))}</span>'
            f'<span class="pc-line__text">{html.escape(str(entry.get("text", "")))}</span>'
            '</p>'
        )
    return "".join(rows)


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
        text = f"{len(blocked_agents)} blocked"
    elif total_units and done_units == total_units:
        text = "all done"
    elif doing_count:
        text = f"{doing_count} working"
    else:
        text = "idle"
    return (
        '<div class="pc-work">'
        '<span class="pc-work__rule" aria-hidden="true"></span>'
        '<span class="pc-spin" aria-hidden="true">◐</span>'
        f'<span class="pc-work__text">{html.escape(text)}</span>'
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
) -> str:
    title_path = Path(board_path).parent.name or Path(board_path).name
    blocked_agents = find_blocked_agents(entries)
    cols = build_kanban_columns(slices, entries, agents, blocked_agents)
    if slices:
        total_units = len(slices)
        done_units = sum(1 for item in slices if item["done"])
    else:
        total_units = len(agents)
        done_units = sum(1 for info in agents if info["done"])
    todo_count = len(cols["todo"])
    needs_count = len(cols["needs"])
    doing_count = len(cols["doing"])
    check_count = len(cols["check"])
    pct = round((done_units / total_units) * 100) if total_units else 0
    status_msg = f"head {head} · {len(entries)} messages"
    if agents and done_units == total_units and total_units > 0:
        status_msg = f"all {total_units} done · head {head}"
    if blocked_agents:
        dot, dot_cls = "●", "pc-status__dot--error"
    elif entries and (doing_count > 0 or done_units == total_units):
        dot, dot_cls = "●", "pc-status__dot--ok"
    else:
        dot, dot_cls = "○", "pc-status__dot--idle"
    safe_title = html.escape(title_path)
    safe_msg = html.escape(status_msg)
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
      <span class="pc-win__path">~ › .apiv › {safe_title} › board.jsonl</span>
      <span class="pc-win__chip">team-board</span>
    </div>
    <div class="pc-win__body">
      <p class="pc-line pc-line--title"><span class="pc-line__text">[Board] {safe_title}</span></p>
      <p class="pc-line pc-line--meta"><span class="pc-line__text">{done_units} of {total_units} done · head {head} · {len(entries)} messages · {len(agents)} agents</span></p>
      <p class="pc-line pc-line--meta"><span class="pc-line__text">drag corner to resize · 1/2/3 = 80/100/120 cols · f feed · r reload</span></p>
      {render_kanban(cols, done_units, total_units)}
      <div class="pc-stack">
        <p class="pc-line pc-line--meta"><span class="pc-line__text">┌─ board feed · {len(entries)} messages · to do {todo_count} · needs {needs_count} · doing {doing_count} · check {check_count}</span></p>
        <div class="pc-stack" id="feed-body">{render_feed(entries)}</div>
        <p class="pc-line pc-line--meta"><span class="pc-line__text">└─</span></p>
      </div>
      {render_work(entries, agents, blocked_agents, doing_count, done_units, total_units)}
      <div class="pc-row pc-keybar" aria-label="terminal shortcuts">
        <span class="pc-key"><b>1</b> 80</span>
        <span class="pc-key"><b>2</b> 100</span>
        <span class="pc-key"><b>3</b> 120</span>
        <span class="pc-key"><b>f</b> <span id="lbl-feed">fold</span></span>
        <span class="pc-key"><b>r</b> reload</span>
      </div>
      <div class="pc-meter">
        <span class="pc-meter__seg"><span class="pc-spin" aria-hidden="true">◐</span></span>
        <span class="pc-meter__seg">head <span class="pc-meter__value">{head}</span></span>
        <span class="pc-meter__seg">{len(entries)} msg</span>
        <span class="pc-meter__seg">{len(agents)} agents</span>
        <span class="pc-meter__bar" aria-hidden="true"><i style="--fill:{pct}%"></i></span>
        <span class="pc-meter__seg pc-meter__seg--tight">{done_units}/{total_units}</span>
      </div>
      <div class="pc-status">
        <span class="pc-status__group"><span class="pc-status__dot {dot_cls}">{dot}</span><span>team-board · {safe_msg}</span></span>
        <span class="pc-status__group"><span class="pc-status__meta">{pct}%</span><span class="pc-status__sep">·</span><span class="pc-status__meta">pi-console</span></span>
      </div>
    </div>
  </article>
</main>
<script>
{KEYS_JS}
</script>
</body>
</html>
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="viz.py")
    parser.add_argument("board")
    parser.add_argument("--plan", default=None)
    parser.add_argument("-o", "--output", default=None)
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
    tokens_css = (look_dir / "tokens.css").read_text(encoding="utf-8")
    head, entries, agents = read_snapshot(args.board)
    slices = parse_plan_slices(args.plan)
    out_path = Path(args.output) if args.output else board_path.resolve().parent / "board.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = render_html(args.board, head, entries, agents, slices, tokens_css)
    out_path.write_text(rendered, encoding="utf-8")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
