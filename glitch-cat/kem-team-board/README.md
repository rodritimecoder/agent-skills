# `kem-team-board`

Portable append-only team board and standby-teammate protocol layered on top of [`kem-apiv-loop`](../kem-apiv-loop/SKILL.md). APIV defaults to parallel disjoint slices; use this board when a reviewed `.apiv/<slug>.md` plan dispatches parallel slices and the harness lacks a native board (or you want portable `board.jsonl`/`viz.py`).

## Files

- [`SKILL.md`](./SKILL.md) — protocol for `#seq` pointers, `@name`/`@all` mentions, `[done]` exits, standby roles (Lead, Builders, Reviewer, optional Monitor), deterministic gates, and honest per-harness wake bindings.
- [`SOURCES.md`](./SOURCES.md) — vault provenance and explicit distinction between source concepts and modeled/operator-directed components.
- [`scripts/board.py`](./scripts/board.py) — zero-dependency Python 3 stdlib CLI (`init`, `post`, `read`, `status`, `done`, `watch`) using `fcntl.flock` + `os.fsync` on a local JSONL file.
- [`scripts/viz.py`](./scripts/viz.py) — zero-dependency renderer turning `board.jsonl` (+ optional `--plan <plan.md>`) into a self-contained offline `pi-console` terminal-tile Kanban + wire `board.html`: resizable `.pc-win` tile (drag corner, or keys `1`/`2`/`3` = 80/100/120 cols), 4-column kanban (`to do` / `needs you` / `doing` / `check`, `○`/`●`/`◐` state glyphs, `[S1]` / `Slice 1` tags), one-line Roster summary with `o` fold-out member table, Posts wire (`#seq HH:MM sender → target text`, last 8 + folded earlier count) with selected Message panel (`↑↓` select, `enter` fold), `f` follow, `p` filter (`anyone`/`needs`/`done`), `r` reload; `--watch [--interval 1.0]` re-renders on board/plan changes so the page follows live; inlined `tokens.css`, zero sprites/CDN/server; passes `design-pack verify/check --look pi-console`.
- [`pi-extension/`](./pi-extension/README.md) — Pi-native live view: `state.ts` + `render.ts` + `overlay.ts` (`/board [slug]` framed TUI overlay: live kanban, roster fold-out, Posts wire + Message, keys, 1s refresh) + `widget.ts` (always-on 2-row widget above editor for the active APIV run) + `index.ts` glue; reads `.apiv/active`, `.apiv/<slug>.md` and `.apiv/<slug>/board.jsonl` (missing board tolerated); `node --test "tests/*.test.ts"`.
- [`tests/test_board.py`](./tests/test_board.py) — stdlib `unittest` suite covering monotonic `seq`, `--since`, `--mentions` (incl. `@all`), `--limit`, `done`/`status`, `watch --once`, missing-file exit `2`, and concurrent writes.
- [`tests/test_viz.py`](./tests/test_viz.py) — stdlib `unittest` suite covering `pi-console` resizable terminal Kanban + wire HTML rendering, roster/message/filter markup, `[S1]` tag moves, unresolved blocker clearing, HTML escaping, empty board, `--watch` rerender on board change, and missing-file exit `2`.

## Usage

```bash
BOARD=".apiv/my-task/board.jsonl"
python3 glitch-cat/kem-team-board/scripts/board.py init "$BOARD"
python3 glitch-cat/kem-team-board/scripts/board.py post "$BOARD" --from lead --text "@builder-a start slice 1"
python3 glitch-cat/kem-team-board/scripts/board.py read "$BOARD" --since 0 --mentions builder-a --json
python3 glitch-cat/kem-team-board/scripts/board.py done "$BOARD" --from builder-a --summary "slice 1 green"
python3 glitch-cat/kem-team-board/scripts/board.py status "$BOARD" --json
python3 glitch-cat/kem-team-board/scripts/board.py watch "$BOARD" --plan .apiv/my-task.md
python3 glitch-cat/kem-team-board/scripts/viz.py "$BOARD" --plan .apiv/my-task.md -o .apiv/my-task/board.html
# live watch: re-renders board.html on board/plan change; open it in a browser
python3 glitch-cat/kem-team-board/scripts/viz.py "$BOARD" --plan .apiv/my-task.md --watch --interval 1.0
# inside Pi: widget appears for the pinned active run; /board opens the full overlay
#   /apiv use my-task
#   /board
```

No daemon, no database, no server.
