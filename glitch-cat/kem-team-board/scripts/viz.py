import argparse
import base64
import html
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

EXTRA_CSS = """
body {
  display: grid;
  place-items: start center;
  min-height: 100vh;
  padding: var(--s-8) var(--s-6);
}
.win--paper { width: min(920px, 100%); }
.stage { --sprite-scale: 6px;
  gap: var(--s-6);
  padding-top: var(--s-6);
  padding-bottom: var(--s-3);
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
.slice-row {
  display: flex;
  gap: var(--s-3);
  align-items: baseline;
  font-size: var(--fs-sm);
}
.slice-mark--done { color: var(--mint); flex-shrink: 0; }
.slice-mark--todo { color: var(--yellow); flex-shrink: 0; }
.slice-text { color: var(--text-2); min-width: 0; }
.slice-text--done { color: var(--text); }
.empty-note { color: var(--dim); font-size: var(--fs-sm); }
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


def render_bots(agents: list[dict]) -> str:
    if not agents:
        return (
            '<figure class="bot">'
            '<canvas class="sprite" data-sprite="conductor" data-mood="thinking" style="--sprite-scale:6px"></canvas>'
            '<figcaption><div class="bot__name">coordinator</div>'
            '<div class="bot__status">waiting for posts</div></figcaption></figure>'
        )
    parts: list[str] = []
    for idx, info in enumerate(agents):
        name = info["agent"]
        sprite_name, cls = pick_sprite_slot(name, idx)
        is_lead = name.lower() in LEAD_NAMES
        if info["done"]:
            mood_attr = ""
            status_html = '<span class="ok">done</span>'
        elif is_lead:
            mood_attr = ' data-mood="outputting"'
            status_html = "coordinating"
        else:
            mood_attr = ' data-mood="thinking"'
            status_html = "working"
        offset = idx * 450
        offset_attr = f' data-offset="{offset}"' if offset else ""
        parts.append(
            f'<figure class="{cls}">'
            f'<canvas class="sprite" data-sprite="{sprite_name}"{mood_attr}{offset_attr} style="--sprite-scale:6px"></canvas>'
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


def render_slices(slices: list[dict]) -> str:
    if not slices:
        return ""
    rows = []
    for item in slices:
        if item["done"]:
            mark = '<span class="slice-mark--done">[x]</span>'
            text_cls = "slice-text slice-text--done"
        else:
            mark = '<span class="slice-mark--todo">[ ]</span>'
            text_cls = "slice-text"
        rows.append(
            f'<div class="slice-row">{mark}<span class="{text_cls}">{html.escape(item["text"])}</span></div>'
        )
    return (
        '<section class="section-block">'
        '<div class="section-title">Plan slices</div>'
        f'<div class="feed-list">{"".join(rows)}</div>'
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
    if slices:
        total_units = len(slices)
        done_units = sum(1 for item in slices if item["done"])
        todo_count = total_units - done_units
    else:
        total_units = len(agents)
        done_units = sum(1 for info in agents if info["done"])
        todo_count = 0
    doing_count = sum(1 for info in agents if not info["done"])
    blocked_agents: set[str] = set()
    for entry in entries:
        agent = str(entry.get("agent", "")).lower()
        text = str(entry.get("text", "")).lower()
        if entry.get("done"):
            blocked_agents.discard(agent)
        elif "escalat" in text or "blocked" in text:
            blocked_agents.add(agent)
    needs_count = len(blocked_agents)
    check_count = done_units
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
      {render_bots(agents)}
    </div>
    <div class="progress-row">
      <span class="progress-row__note">*</span>
      {render_meter(done_units, total_units)}
      <span>{done_units} of {total_units}</span>
      <span class="progress-row__msg">&gt; {safe_msg}</span>
    </div>
    {render_slices(slices)}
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
