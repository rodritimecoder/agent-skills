# `kem-team-board` · Pi extension

Renders the shared team board **inside Pi** (no browser, no server, no daemon): an always-on widget above the editor for the active APIV run, plus `/board [slug]` for the full interactive TUI overlay.

## Behaviour

- **Active run resolution:** reads `.apiv/active` (written by `/apiv use <slug>`) and falls back to `/board <slug>` or the newest `.apiv/<slug>.md`. The widget only shows for a pinned active run or a single `.apiv/*.md`; it hides otherwise.
- **Data:** `.apiv/<slug>.md` `## Slices` checkboxes + `.apiv/<slug>/board.jsonl` (`board.py` posts). A missing `board.jsonl` still shows plan slices; polls file mtime/size every second and repaints.
- **Always-on widget** (above editor, 2 rows): status dot + `board <slug> · done/total · blocked · posts · age` with `/board`, then the four column glyphs/counts/ids (`○ to do · ● needs you · ◐ doing · ● check`).
- **`/board [slug]` overlay** (resizable terminal box in the `pi-console` palette):
  - framed header with follow state/age + column count/done,
  - kanban columns (`to do` / `needs you` / `doing` / `check`) that reflow 4 → 2 → 1 columns by width, cards with glyph, id, title, owner, `#seq`, state,
  - one-line Roster summary (`o` expands the member/state/last/posts/now table),
  - Posts wire (`#seq HH:MM sender → target text`, last 8 + folded earlier count) with selected Message panel,
  - work line, keybar, meter and status rows.
- **Keys:** `↑↓` / `j k` select post (sets follow off), `enter` fold/unfold message, `f` follow (re-selects latest), `p` filter (`anyone` → `needs` → `done`), `o` roster fold-out, `r` reload, `q` / `esc` close. Non-TUI modes (`rpc`, `print`) get the same board as a text notification.

## Layout

- `state.ts` — pure readers/derivers mirroring `scripts/viz.py` + `board.py` (`buildBoardView`, `resolveSlug`, roster/kanban/post logic).
- `render.ts` — pure line renderers (`renderBoardLines`, `renderWidgetLines`, `formatBoardText`) with an injectable `ThemeLike`.
- `overlay.ts` — `BoardOverlay` component (keys, 1s refresh, frame render) for `ctx.ui.custom`.
- `widget.ts` — `BoardWidget` component (2-row live summary, 1s poll) for `ctx.ui.setWidget("board", ...)`.
- `index.ts` — Pi glue: `session_start` widget, `session_shutdown` cleanup, `/board` command.

## Install in Pi

`~/.pi/agent/extensions/` symlinks each extension to its source; add:

```bash
ln -sfn ~/src/my-agent-skills/glitch-cat/kem-team-board/pi-extension ~/.pi/agent/extensions/kem-team-board
```

The live agent dir is `~/.pi/agent` (shared by plain `pi`, T3's Pi provider, and `launch-dev.sh`); restart Pi or start a new session.

## Use during an APIV run

```bash
# in Pi: pin the active run so the widget and /board follow it
/apiv use board-redesign
/board            # full overlay; /board <slug> overrides the active run
```

If agents are posting via `board.py post .apiv/<slug>/board.jsonl --from <agent> --text "..."`, the wire fills in live; even without posts the plan's `## Slices` checkboxes move the kanban.

## Verify

```bash
cd glitch-cat/kem-team-board/pi-extension
node --test "tests/*.test.ts"
```
