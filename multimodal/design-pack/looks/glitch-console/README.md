# glitch-console

> A pure dark terminal that moves in discrete pixels. One 16×10 body per worker,
> sampled ink & paper, FantasqueSansM Nerd Font Mono, 30 fps stepped motion.
> No easing, no web controls, no radius.

**Source:** Kem, *The Design Pack* (`https://www.instagram.com/p/DfPlX30teKG/`) — the
method. **Palette and sprites:** sampled 1-to-1 from Kem's Glitch Orchestra stills
(`ref_01_stage_orchestra.png`, `ref_02_conductor_tuning.png`, `ref_05_spawn_sequence.png`,
`ref_10_kanban_board_particles.png`, `ref_11_avatar_alignment_comm_ping.png`).

## Zone 1 · References (what to copy)

| Stills | Source Time | What to copy |
| :--- | :---: | :--- |
| [ref_01_stage_orchestra.png](references/ref_01_stage_orchestra.png) | `0:19.5` | **The stage:** Cream titlebar (`#fef2da`), black-outlined square dots, coral-on-dark `♪ orchestrator` chip, dark `#12131c` screen, double-ruled bottom `>` input bar, and 4 bots (`conductor`, `frontend`, `copy`, `tests`) on one floor. |
| [ref_02_conductor_tuning.png](references/ref_02_conductor_tuning.png) | `0:03.0` | **Conductor boot:** `> /glitch-orchestra`, `└ Tuning up.`, coral conductor on 2-row platform with floating `♪`/`♫` and `✳ warming up`. |
| [ref_05_spawn_sequence.png](references/ref_05_spawn_sequence.png) | `0:19.7`–`0:20.0` | **The floor-rise spawn:** 23-frame (`759 ms` @ 30 fps) stepped rise (`height: 2→4→6→8→10`, holds `[2, 3, 3, 2, 13]`) anchored 2 rows below rest (`offset: 0 → 2` at `500 ms`), with linear sRGB tint lerp from `--spawn-flash` (`#f2f3f8`) to worker accent; zero fade, zero easing. |
| [ref_10_kanban_board_particles.png](references/ref_10_kanban_board_particles.png) | `1:26.5` | **Board & completion:** 1px bordered `Board · 3 of 3 done`, `TO DO 0  NEEDS YOU 0  DOING 0  CHECK 0`, `✓ passed`, and `♪ ■■■■■■■■■■ 3 of 3 > conductor: all three passed`. |
| [ref_11_avatar_alignment_comm_ping.png](references/ref_11_avatar_alignment_comm_ping.png) | `0:59.0` | **Alignment & comm ping:** Coral `● Alignment first.`, yellow `1 2 3` questions, yellow `● May I pull references?`, and `conductor` + `▪ ▪ ▪ ▪` → `■ ■ ■ ■` ping + `frontend`. |

## Zone 2 · Style sheet (8-section contract)

1. **Idea:** A deadpan terminal UI whose constraint is the character cell grid (`0px` corners, 1px/2px rules, zero web controls). Six primitives only (`.win`, `.line`, `.chip`, `.rule`, `.bar`, `.sprite`); keyboard triggers (`1` Hide, `2` Stop, `s` Spawn, `j` Jump, `m` Moods, `g` Ground, `c` Comm ping) drive the stage. Full contract: [context.md](context.md).
2. **Voice:** Deadpan site surveyor — states what was measured, never apologises (`Tuning up.`, `3 of 3 passed`).
3. **Mark:** Four bots on one `REST_ROW = 6` floor (`conductor` on its 2-row `--coral` plate, then `frontend`, `copy`, `tests`).
4. **Colour — by proportion, plus measured contrast:**
   - **Proportion budget:** `78%` dark ink ground/body (`--ink-900` `#0e1118`, `--ink-800` `#12131c`, `--ink-700` `#181a26`, `--ink-600` `#222433`, `--ink-950` `#0a0b10` border/8px shadow) · `12%` text & rules (`--text` `#e5e4eb`, `--text-2` `#b4b4c0`, `--dim` `#8c8c98`, `--rule` `#3a3b48`) · `5%` cream chrome/flash (`--paper` `#fef2da`, `--paper-2` `#f3e4c3`, `--spawn-flash` `#f2f3f8`) · `5%` semantic accents (`--coral` `#e17c51` / `--coral-hi` `#f39f7e` conductor, `--blue` `#62a5ea` frontend, `--pink` `#dd6b95` copy/alert, `--mint` `#6fcbbf` tests/passed, `--yellow` `#f2c94c` attention/`NEEDS YOU`, `--violet` `#7848f6` optional astra / timing chart, `--red` `#ee3d19` alarm, `--dot-pink` `#fb4274` / `--dot-yellow` `#f6d354` / `--dot-mint` `#6fcbbf`, `--ground` `#7dabf3` / `--ground-dot` `#709ee3`, `--sol-face` `#fbdab2`).
   - **Contrast, measured:** `--on-accent` on `--paper` `16.67:1`, `--text` on `--ink-800` `14.64:1`, `--yellow` on `--ink-800` `11.65:1`, `--mint` on `--ink-800` `9.66:1`, `--blue` on `--ink-800` `7.12:1`, `--coral` on `--ink-800` `6.34:1`, `--pink` on `--ink-800` `5.82:1`, `--dim` on `--ink-700` `5.20:1`. **Avoid `--coral` on `--paper` (`2.63:1`)** — keep `.win__chip` on `--ink-800`.
5. **Type:** `--font-mono` / `--font-display`: `"FantasqueSansM Nerd Font Mono", "Fantasque Sans Mono", ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace` everywhere; `10px` floor (`--fs-2xs`) to `36px` (`--fs-3xl`).
6. **Layout:** Discrete `4px` spacing ladder (`--s-1` to `--s-10`), `11×11px` square titlebar dots (`2px solid #0a0b10`), verified across 7 viewports (`375×812` to `1440×900`) with zero overlap and zero horizontal overflow.
7. **Imagery:** Integer-scaled `<canvas>` sprites (`22×18` grid, `imageSmoothingEnabled = false`), Unicode terminal glyphs (`●`, `└`, `✳`, `♪`, `♫`, `✶`, `■`), optional `24×24px` halftone poster ground (`g` or `?ground=1`).
8. **Texture & Motion:** Flat `#12131c` plane inside `8px 8px 0 #0a0b10` hard shadow, `0px` corners, 30 fps pixel-snapped frame gate (`33 ms`), irregular holds (`66–660 ms`), zero easing on chrome.

**Countable inventory:** `6` primitives · `4` bots · `5` moods · `13` hold durations · `7` viewports · `≤100 ms` press latency. Every rule is backed by drawn `DO / DON'T` pairs in `pack.html`.

## The sprite body & unified floor baseline

All 4 bots share the `16×10` body inside a unified `22×18` art-cell grid (`PAD_X = 3`, `GRID_COLS = 22`, `GRID_ROWS = 18`):
- **Body-level horizontal alignment:** ALL bots (`conductor`, `frontend`, `copy`, `tests`) rest at `REST_ROW = 6` (body rows `6..15`), so heads, eyes, arms, torsos, and leg bottoms sit on the exact same horizontal rows.
- **Conductor platform:** `PLAT_ROW = 16`, `PLAT_ROWS = 2` (rows `16..17`) sits directly underneath `conductor`'s feet and remains anchored when `conductor` squats (`dy: +2`) or jumps (`dy: -6`, `topRow = 0`, 6-row air gap).
- **Stage & 5 stepped particle systems (30 fps):** `.stage { align-items: flex-start; }` locks equal-height (`18 * px`) canvases at the same top `y` regardless of caption wraps.
  - `outputting`: stepped `♪`→`♫` conveyor — up, then right, then burst gap (`363 + 330 + 363 + 330 + 792 ms`); notes render as a DOM overlay at the measured slots, including past the canvas edge.
  - `thinking`: 8 measured dot cascades (`0.6×px` dots in `--spawn-flash`/`--yellow` only) (`264 + 198 + 264 + 231×4 + 198 ms`).
  - `absorbing`: `0.95×px` taste blocks (`--yellow`/`--pink`/`--mint`/`--paper`) streaking diagonally up-left over the torso with a `66 ms` `lerpSrgb(bodyRgb, paperRgb, 0.72)` impact flash on steps `2` and `5` (`6×66 + 198 ms`).
  - `aligning`: halo `✶` pair + coral dot traversing over the head (measured 44-frame cycle, `traces/conductor_tells_later/`).
  - `packet` + `Pixels.communicate(stage)`: canvas-idle receiver; `.comm-line` refs dots accumulate in the gap (500 ms cadence, flash white → settle grey, all-flash at 4/4).
- Default 4-bot left-to-right stage order: `conductor` → `frontend` → `copy` → `tests`.

## Files

| File | What it is |
| :--- | :--- |
| `tokens.css` | the contract — sampled ink, paper, accents, monospace type, space, motion |
| `sprites.js` | ASCII maps → canvas; `Pixels.mount`, `Pixels.spawn`, `Pixels.spawnFrame`, `Pixels.staggerSpawn`, `Pixels.jump`, `Pixels.setPaused`, `Pixels.setMood`, `Pixels.cycleMood`, `Pixels.communicate`, `Pixels.pose` |
| `pack.html` | pure-terminal retrieval target across all 5 Design Pack zones + live particles showcase |
| `states.html` | 23-frame `spawn` floor-rise plus deterministic keyframes for all 5 particle moods |
| `examples/terminal.html` | 1-to-1 `/glitch-orchestra` stage with `330 ms` staggered spawn and `1`/`2`/`s`/`j`/`m`/`g` keys |
| `examples/board.html` | 1-to-1 `Board · 3 of 3 done` with `✓ passed` workers, `outputting` conductor, and 10-cell meter |
| `examples/alignment.html` | 1-to-1 `Alignment first.` prompt with `aligning`/`packet` moods and two-phase `▪ ▪ ▪ ▪` → `■ ■ ■ ■` comm-ping |
| `examples/timing.html` | live diagrams rendered from `Pixels.programs` and `Pixels.moods` |

## Gate evidence

- `design-pack verify looks/glitch-console` — PASS (2026-12-12): 8 files, 0 fail / 0 warn.
- `design-pack check looks/glitch-console` — PASS (2026-12-12): 7 HTML targets × 7 viewports = 49 viewport checks, 0 issues (headless Chromium; ≤100 ms press budget, 10 px type floor, 3.0:1 contrast floor).
- Negative controls stay in `tests/fail_control*.html`; the unit suite (22 tests) was green on the same date. Human sign-off is not part of the gate — a PASS is machine conformance and behaviour only.
