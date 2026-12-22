# `kem-team-board`

Portable append-only team board and standby-teammate protocol layered on top of [`kem-apiv-loop`](../kem-apiv-loop/SKILL.md). Solo APIV stays the default; escalate here only when a reviewed `.apiv/<slug>.md` plan hits a parallel limit.

## Files

- [`SKILL.md`](./SKILL.md) — protocol for `#seq` pointers, `@name`/`@all` mentions, `[done]` exits, standby roles (Lead, Builders, Verifier, optional Monitor), deterministic gates, and honest per-harness wake bindings.
- [`SOURCES.md`](./SOURCES.md) — vault provenance and explicit distinction between source concepts and modeled/operator-directed components.
- [`scripts/board.py`](./scripts/board.py) — zero-dependency Python 3 stdlib CLI (`init`, `post`, `read`, `status`, `done`) using `fcntl.flock` + `os.fsync` on a local JSONL file.
- [`tests/test_board.py`](./tests/test_board.py) — stdlib `unittest` suite covering monotonic `seq`, `--since`, `--mentions` (incl. `@all`), `--limit`, `done`/`status`, missing-file exit `2`, and concurrent writes.

## Usage

```bash
BOARD=".apiv/my-task/board.jsonl"
python3 glitch-cat/kem-team-board/scripts/board.py init "$BOARD"
python3 glitch-cat/kem-team-board/scripts/board.py post "$BOARD" --from lead --text "@builder-a start slice 1"
python3 glitch-cat/kem-team-board/scripts/board.py read "$BOARD" --since 0 --mentions builder-a --json
python3 glitch-cat/kem-team-board/scripts/board.py done "$BOARD" --from builder-a --summary "slice 1 green"
python3 glitch-cat/kem-team-board/scripts/board.py status "$BOARD" --json
```

No daemon, no database, no custom UI.
