import argparse
import base64
import html
import re
import sys
from pathlib import Path

from board import parse_plan_slices, read_snapshot

BOT_SLOTS = [
    ("conductor", "bot"),
    ("frontend", "bot bot--blue"),
    ("copy", "bot bot--pink"),
    ("tests", "bot bot--mint"),
]

LEAD_NAMES = {"coordinator", "lead", "conductor", "orchestrator"}
BLOCKER_WORDS = ("escalat", "blocked")
RESOLVE_WORDS = ("fixed", "resolved", "pass")
KANBAN_COLS = [
    ("todo", "to do", "kcol--todo"),
    ("needs", "needs you", "kcol--needs"),
    ("doing", "doing", "kcol--doing"),
    ("check", "check", "kcol--check"),
]

EXTRA_CSS = """
body {
  display: grid;
  place-items: start center;
  min-height: 100vh;
  padding: var(--s-8) var(--s-6);
}
.win--paper { width: min(1040px, 100%); }
.stage { --sprite-scale: 5px;
  gap: var(--s-6);
  padding-top: var(--s-5);
  padding-bottom: var(--s-2);
  flex-wrap: wrap;
}
.stage.is-hidden { display: none; }
.meter-wrap { display: inline-flex; }
.section-block {
  margin-top: var(--s-5);
  border-top: var(--b-1) solid var(--rule);
  padding-top: var(--s-4);
}
.section-title {
  font-size: var(--fs-xs);
  color: var(--dim);
  letter-spacing: var(--track-label);
  text-transform: uppercase;
  margin-bottom: var(--s-3);
}
.kanban {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--s-4);
}
.kcol {
  background: var(--ink-700);
  border: var(--b-1) solid var(--rule);
  border-top-width: var(--b-2);
  padding: var(--s-3);
  display: flex;
  flex-direction: column;
  gap: var(--s-3);
  min-height: 140px;
}
.kcol--todo { border-top-color: var(--dim); }
.kcol--needs { border-top-color: var(--yellow); }
.kcol--doing { border-top-color: var(--coral); }
.kcol--check { border-top-color: var(--mint); }
.kcol__head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: var(--fs-xs);
  letter-spacing: var(--track-label);
  text-transform: uppercase;
  padding-bottom: var(--s-2);
  border-bottom: var(--b-1) solid var(--ink-500);
}
.kcol--todo .kcol__title { color: var(--dim); }
.kcol--needs .kcol__title { color: var(--yellow); }
.kcol--doing .kcol__title { color: var(--coral); }
.kcol--check .kcol__title { color: var(--mint); }
.kcol__count { color: var(--text); }
.kcol__empty {
  color: var(--dim);
  font-size: var(--fs-xs);
  padding-top: var(--s-2);
}
.kcard {
  background: var(--ink-800);
  border: var(--b-1) solid var(--rule);
  padding: var(--s-3);
  display: flex;
  flex-direction: column;
  gap: var(--s-2);
  font-size: var(--fs-xs);
}
.kcard--needs { border-color: var(--yellow); }
.kcard--check { border-color: var(--mint); }
.kcard__top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--s-2);
}
.kcard__id {
  color: var(--paper);
  letter-spacing: var(--track-label);
}
.kcard__seq { color: var(--dim); }
.kcard__title {
  color: var(--text);
  line-height: var(--lh-tight);
  word-break: break-word;
}
.kcard__meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--s-2);
  color: var(--text-2);
  font-size: var(--fs-2xs);
}
.kcard__owner--lead { color: var(--coral); }
.kcard__owner--blue { color: var(--blue); }
.kcard__owner--pink { color: var(--pink); }
.kcard__owner--mint { color: var(--mint); }
.kcard__state { color: var(--yellow); }
.feed-list {
  display: flex;
  flex-direction: column;
  gap: var(--s-2);
  font-size: var(--fs-sm);
}
.feed-row {
  display: flex;
  gap: var(--s-3);
  align-items: baseline;
  word-break: break-word;
}
.feed-seq { color: var(--dim); flex-shrink: 0; }
.feed-agent { color: var(--coral); flex-shrink: 0; }
.feed-agent--done { color: var(--mint); }
.feed-text { color: var(--text); min-width: 0; }
.empty-note { color: var(--dim); font-size: var(--fs-sm); }
@media (max-width: 820px) {
  .kanban { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 520px) {
  .kanban { grid-template-columns: 1fr; }
}
"""

KEYS_JS = """
const stage = document.getElementById("stage");
const lblHide = document.getElementById("lbl-hide");
const lblStop = document.getElementById("lbl-stop");
document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const key = e.key.toLowerCase();
  if (key === "1") {
    const hidden = stage.classList.toggle("is-hidden");
    if (lblHide) lblHide.textContent = hidden ? "Show" : "Hide";
  } else if (key === "2") {
    const next = !Pixels.isPaused();
    Pixels.setPaused(next);
    if (lblStop) lblStop.textContent = next ? "Run" : "Stop";
  } else if (key === "g") {
    document.body.classList.toggle("is-ground");
  }
});
"""


def find_look_dir() -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    look_dir = repo_root / "multimodal" / "design-pack" / "looks" / "glitch-console"
    if not (look_dir / "tokens.css").is_file() or not (look_dir / "sprites.js").is_file():
        raise FileNotFoundError(f"glitch-console look assets not found at {look_dir}")
    return look_dir


def pick_sprite_slot(agent_name: str, index: int) -> tuple[str, str]:
    lowered = agent_name.lower()
    if lowered in LEAD_NAMES:
        return BOT_SLOTS[0]
    if "verify" in lowered or "test" in lowered:
        return BOT_SLOTS[3]
    if "doc" in lowered or "copy" in lowered or "plan" in lowered:
        return BOT_SLOTS[2]
    return BOT_SLOTS[1 + (index % 3)]


def owner_color_class(agent_name: str) -> str:
    lowered = agent_name.lower()
    if lowered in LEAD_NAMES:
        return "kcard__owner--lead"
    if "verify" in lowered or "test" in lowered:
        return "kcard__owner--mint"
    if "doc" in lowered or "copy" in lowered or "plan" in lowered:
        return "kcard__owner--pink"
    return "kcard__owner--blue"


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


def render_bots(agents: list[dict], blocked_agents: dict[str, dict]) -> str:
    if not agents:
        return (
            '<figure class="bot">'
            '<canvas class="sprite" data-sprite="conductor" data-mood="thinking" style="--sprite-scale:5px"></canvas>'
            '<figcaption><div class="bot__name">coordinator</div>'
            '<div class="bot__status">waiting for posts</div></figcaption></figure>'
        )
    parts: list[str] = []
    for idx, info in enumerate(agents):
        name = info["agent"]
        lowered = name.lower()
        sprite_name, cls = pick_sprite_slot(name, idx)
        is_lead = lowered in LEAD_NAMES
        if info["done"]:
            mood_attr = ""
            status_html = '<span class="ok">done</span>'
        elif lowered in blocked_agents:
            mood_attr = ' data-mood="attention"'
            status_html = "blocked"
        elif is_lead:
            mood_attr = ' data-mood="outputting"'
            status_html = "coordinating"
        elif "verify" in lowered or "test" in lowered:
            mood_attr = ' data-mood="aligning"'
            status_html = "verifying"
        else:
            mood_attr = ' data-mood="thinking"'
            status_html = "working"
        offset = idx * 450
        offset_attr = f' data-offset="{offset}"' if offset else ""
        parts.append(
            f'<figure class="{cls}">'
            f'<canvas class="sprite" data-sprite="{sprite_name}"{mood_attr}{offset_attr} style="--sprite-scale:5px"></canvas>'
            f'<figcaption>'
            f'<div class="bot__name">{html.escape(name)}</div>'
            f'<div class="bot__status">{status_html}</div>'
            f'</figcaption></figure>'
        )
    return "\n".join(parts)


def render_meter(done_count: int, total_count: int) -> str:
    filled = 0
    if total_count > 0:
        filled = round((done_count / total_count) * 10)
    cells = []
    for idx in range(10):
        cell_cls = "bar__cell bar__cell--on" if idx < filled else "bar__cell bar__cell--dim"
        cells.append(f'<i class="{cell_cls}"></i>')
    return f'<span class="meter-wrap"><span class="bar">{"".join(cells)}</span></span>'


def render_kanban(cols: dict[str, list[dict]]) -> str:
    col_html: list[str] = []
    for key, label, col_cls in KANBAN_COLS:
        cards = cols[key]
        if not cards:
            body = '<div class="kcol__empty">empty</div>'
        else:
            card_parts: list[str] = []
            for card in cards:
                mod = ""
                if key == "needs":
                    mod = " kcard--needs"
                elif key == "check":
                    mod = " kcard--check"
                seq_txt = f"#{card['seq']}" if card["seq"] > 0 else "—"
                owner_html = ""
                if card["owner"]:
                    owner_cls = owner_color_class(card["owner"])
                    owner_html = f'<span class="{owner_cls}">@{html.escape(card["owner"])}</span>'
                else:
                    owner_html = "<span>unassigned</span>"
                state_html = f'<span class="kcard__state">{html.escape(card["state"])}</span>' if card["state"] and key == "needs" else ""
                card_parts.append(
                    f'<article class="kcard{mod}">'
                    f'<div class="kcard__top"><span class="kcard__id">{html.escape(card["id"])}</span>'
                    f'<span class="kcard__seq">{seq_txt}</span></div>'
                    f'<div class="kcard__title">{html.escape(card["title"])}</div>'
                    f'<div class="kcard__meta">{owner_html}{state_html}</div>'
                    f'</article>'
                )
            body = "".join(card_parts)
        col_html.append(
            f'<div class="kcol {col_cls}">'
            f'<div class="kcol__head"><span class="kcol__title">{label}</span>'
            f'<span class="kcol__count">{len(cards)}</span></div>'
            f'{body}</div>'
        )
    return (
        '<section class="section-block">'
        '<div class="section-title">Kanban board</div>'
        f'<div class="kanban">{"".join(col_html)}</div>'
        '</section>'
    )


def render_feed(entries: list[dict]) -> str:
    if not entries:
        return '<div class="empty-note">No board messages yet.</div>'
    rows = []
    for entry in entries:
        agent_cls = "feed-agent feed-agent--done" if entry.get("done") else "feed-agent"
        rows.append(
            '<div class="feed-row">'
            f'<span class="feed-seq">#{int(entry.get("seq", 0))}</span>'
            f'<span class="{agent_cls}">@{html.escape(str(entry.get("agent", "")))}</span>'
            f'<span class="feed-text">{html.escape(str(entry.get("text", "")))}</span>'
            '</div>'
        )
    return f'<div class="feed-list">{"".join(rows)}</div>'


def render_html(
    board_path: str,
    head: int,
    entries: list[dict],
    agents: list[dict],
    slices: list[dict],
    tokens_css: str,
    sprites_js: str,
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
    status_msg = f"head {head} · {len(entries)} messages"
    if agents and done_units == total_units and total_units > 0:
        status_msg = f"all {total_units} done · head {head}"
    safe_title = html.escape(title_path)
    safe_msg = html.escape(status_msg)
    sprites_b64 = base64.b64encode(sprites_js.encode("utf-8")).decode("ascii")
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
<main class="win win--paper">
  <div class="win__bar">
    <div class="win__dots">
      <i class="win__dot win__dot--pink"></i>
      <i class="win__dot win__dot--yellow"></i>
      <i class="win__dot win__dot--mint"></i>
    </div>
    <span class="win__path">/{safe_title}</span>
    <span class="win__chip">team-board</span>
  </div>
  <div class="win__body">
    <section class="board" id="board">
      <div class="board__title">Board · {done_units} of {total_units} done</div>
      <div class="board__sub">{len(agents)} agents · head {head} · {len(entries)} messages</div>
      <div class="cols">
        <span class="col col--todo"><span class="col__name">to do</span><span class="col__n">{todo_count}</span></span>
        <span class="col col--needs"><span class="col__name">needs you</span><span class="col__n">{needs_count}</span></span>
        <span class="col col--doing"><span class="col__name">doing</span><span class="col__n">{doing_count}</span></span>
        <span class="col col--check"><span class="col__name">check</span><span class="col__n">{check_count}</span></span>
      </div>
    </section>
    <div class="stage" id="stage">
      {render_bots(agents, blocked_agents)}
    </div>
    <div class="progress-row">
      <span class="progress-row__note star">*</span>
      {render_meter(done_units, total_units)}
      <span>{done_units} of {total_units}</span>
      <span class="progress-row__msg">&gt; {safe_msg}</span>
    </div>
    {render_kanban(cols)}
    <section class="section-block">
      <div class="section-title">Board feed</div>
      {render_feed(entries)}
    </section>
    <div class="keybar" aria-label="terminal shortcuts">
      <span><b class="keybar__k">1</b><span id="lbl-hide">Hide</span></span>
      <span><b class="keybar__k">2</b><span id="lbl-stop">Stop</span></span>
      <span><b class="keybar__k">g</b>Ground</span>
    </div>
    <div class="term-input" aria-label="prompt">
      <span class="term-input__prompt">&gt;</span>
      <span class="term-input__caret" aria-hidden="true"></span>
    </div>
  </div>
</main>
<script src="data:text/javascript;base64,{sprites_b64}"></script>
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
    sprites_js = (look_dir / "sprites.js").read_text(encoding="utf-8")
    head, entries, agents = read_snapshot(args.board)
    slices = parse_plan_slices(args.plan)
    out_path = Path(args.output) if args.output else board_path.resolve().parent / "board.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = render_html(args.board, head, entries, agents, slices, tokens_css, sprites_js)
    out_path.write_text(rendered, encoding="utf-8")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
