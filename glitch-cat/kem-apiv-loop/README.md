# `kem-apiv-loop`

Pure-Markdown **Align -> Plan -> Implement -> Verify** loop grounded in Kem Glitch's creator vault (`artefact 17`, `DgpsiYcgOqp`, `DgXrTEBAGWv`, `DgkilgfATtA`), with an optional zero-dependency Python 3 stdlib shared board for hosts lacking a native swarm board.

## Files

- [`SKILL.md`](./SKILL.md) — single-screen APIV loop (skip for trivial fixes; fast default cuts disjoint vertical slices and runs ready slices in parallel, verifying finished branches in parallel before ordered `Verified-by:` Lead commits, serial only for shared-file/dependency chains per Artefact 17 §5, with independent Reviewer and swarm-aligned wake etiquette).
- [`references/board-and-views.md`](./references/board-and-views.md) — optional shared board CLI contract, board rules, live views, `apiv` CLI details, deterministic gates, detailed role notes, and per-harness wake bindings (moved out of `SKILL.md` to stay under the 10,000-character JIT loader budget).
- [`SOURCES.md`](./SOURCES.md) — provenance table mapping loop and board mechanics to Kem's vault notes and operator decisions.
- [`scripts/plan_check.py`](./scripts/plan_check.py) — optional observe-first plan linter (defaults to `observe` mode; `--enforce` blocks on missing sections, unresolved review, >2 source-module slices, `parallel_file_overlap`, missing `bar`, and missing `## Proof`; `--strict` enforces `bar` and `## Proof` on serial plans too).
- [`scripts/brief.py`](./scripts/brief.py) — optional strict bounded worker brief generator (`brief.py <plan.md> --slice <N>`) requiring `files` and `bar` and emitting `TASK`/`FILES`/`BAR`/`WORKSPACE`/`FILTER`/`REPORT`/`PLAN`.
- [`bin/apiv`](./bin/apiv) + [`scripts/apiv.py`](./scripts/apiv.py) — optional structured state-machine CLI (`init`, `active`, `status`, `phase`, `slice`, `pid`, `brief`, `board`, `project`, `check`, `close`) managing `.apiv/active` and `.apiv/<slug>/state.json` on top of `plan_check.py` and `board.py`.
- [`scripts/board.py`](./scripts/board.py) — optional zero-dependency stdlib CLI (`init`, `post`, `read`, `status`, `stall`, `done`, `watch`) with `fcntl.flock`, `os.fsync`, `O_NOFOLLOW`, bounded reads, and deterministic stall detection on `.apiv/<slug>/board.jsonl`.
- [`scripts/viz.py`](./scripts/viz.py) — optional offline renderer turning `board.jsonl` (+ optional `--plan <plan.md>`) into a self-contained `pi-console` terminal-tile Kanban + Posts wire `board.html` (`--watch` re-renders on board/plan changes; passes `design-pack verify/check --look pi-console`).
- [`pi-extension/`](./pi-extension/README.md) — optional Pi-native live view: always-on 2-row widget above the editor for the active APIV run plus `/board [slug]` framed TUI overlay; `node --test "tests/*.test.ts"`.
- [`tests/test_plan_check.py`](./tests/test_plan_check.py), [`tests/test_brief.py`](./tests/test_brief.py), [`tests/test_apiv.py`](./tests/test_apiv.py), [`tests/test_board.py`](./tests/test_board.py), [`tests/test_viz.py`](./tests/test_viz.py) — stdlib `unittest` suites for the five scripts.

## Working State

Plans live gitignored at `.apiv/<slug>.md` (flat state, one file per build). Every plan passes a fresh-context four-question review before execution, cuts file-disjoint slices that dispatch in parallel when independent, commits in small vertical slices (`Verified-by:` each), and updates `Progress` per slice. Serialize only shared-file/dependency chains and batch the full repo/publish gate per merged batch. No reference trees or engine daemons required; `scripts/plan_check.py` and the board are optional.

## Optional shared board

```bash
BOARD=".apiv/my-task/board.jsonl"
python3 glitch-cat/kem-apiv-loop/scripts/board.py init "$BOARD"
python3 glitch-cat/kem-apiv-loop/scripts/board.py post "$BOARD" --from lead --text "@builder-a start slice 1"
python3 glitch-cat/kem-apiv-loop/scripts/board.py read "$BOARD" --since 0 --mentions builder-a --json
python3 glitch-cat/kem-apiv-loop/scripts/board.py done "$BOARD" --from builder-a --summary "slice 1 green"
python3 glitch-cat/kem-apiv-loop/scripts/board.py status "$BOARD" --json
python3 glitch-cat/kem-apiv-loop/scripts/board.py stall "$BOARD" --plan .apiv/my-task.md
python3 glitch-cat/kem-apiv-loop/scripts/brief.py .apiv/my-task.md --slice 1
python3 glitch-cat/kem-apiv-loop/scripts/board.py watch "$BOARD" --plan .apiv/my-task.md
python3 glitch-cat/kem-apiv-loop/scripts/viz.py "$BOARD" --plan .apiv/my-task.md -o .apiv/my-task/board.html
# live watch: re-renders board.html on board/plan change; open it in a browser
python3 glitch-cat/kem-apiv-loop/scripts/viz.py "$BOARD" --plan .apiv/my-task.md --watch --interval 1.0
# inside Pi: widget appears for the pinned active run; /board opens the full overlay
#   /apiv use my-task
#   /board
```
