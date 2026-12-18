# pi-console

> A dark, mono, TUI-first look for Pi: 86% ink, an exact character grid, functional ANSI colour, and stepped motion. Ghostty is the reference renderer; the HTML pages are a mirror of the same tokens.

## What this look is

`pi-console` describes the thing Pi actually is — a dense instrument surface whose own
state (model, context %, guard) is always visible. It is not a web-first marketing look
and not a second `glitch-console`: there are no sprites, no illustration, no native web
controls inside the terminal window, and no light theme.

**Production constraint.** A terminal renders text cells, not widgets. Every screen is
composed from six primitives on an 80/100/120-column grid, and every action is a
keyboard trigger (`.pc-key`). The `NEVER` block follows from that constraint:

- **NEVER** a `<button>`, `<input>`, `<select>` or `<textarea>` inside `.pc-win`.
- **NEVER** gradients, soft shadows, pills, or a box-shadow anywhere but the window.
- **NEVER** a colour outside the ten sampled palette entries in `tokens.css`.
- **NEVER** easing, springs or smooth interpolation — motion is stepped.
- **NEVER** a second theme or a `data-theme` switch; dark only.

## Palette and measured contrast

| Role | Token | Hex | Source | Used for |
| :--- | :--- | :--- | :--- | :--- |
| ink | `--ink` | `#000000` | sampled | page and window ground |
| panel | `--panel` | `#0b0d10` | derived +1 step | raised panel, dialog body |
| band | `--band` | `#2a3229` | sampled | tool-result band |
| prompt | `--prompt` | `#343540` | sampled | prompt / input band |
| border | `--border` | `#333333` | sampled (2px) | hairlines, window frame |
| text | `--text` | `#d4d4d4` | sampled | primary terminal text |
| dim | `--dim` | `#7d8590` | **lifted** from `#666666` | labels, paths, secondary text |
| ok | `--ok` | `#65c466` | sampled | success chrome (traffic light) |
| accent | `--accent` | `#95bdb7` | sampled | teal content accent: links, selection |
| spin | `--spin` | `#ad95b8` | sampled | working spinner |
| warn | `--warn` | `#f2ca44` | sampled | attention chrome |
| error | `--error` | `#ec6765` | sampled | failure chrome |

`dim` is the only text colour that was changed: the capture's `#666666` measures **3.66:1**
and fails the 4.5 rule in Pi's own `docs/themes.md`, so it is lifted to `#7d8590`.
The capture is a terminal running Pi's `system` theme — these are the terminal's colours,
not a Pi brand palette — so `panel` is one deliberate step off `ink`, and `accent` is the
teal the capture actually uses for content (the only blue on screen is a folder emoji).

Measured WCAG contrast (sRGB):

| pair | ratio |
| :--- | ---: |
| `--text` on `--ink` | **14.17:1** |
| `--text` on `--band` | **8.93:1** |
| `--text` on `--prompt` | **8.19:1** |
| `--dim` on `--ink` | **5.63:1** |
| `--dim` on `--panel` | **5.22:1** |
| `--accent` on `--ink` | **10.24:1** |

**Rule that falls out of the numbers:** `--dim` is **3.55:1 on `--band`** and **3.26:1 on
`--prompt`** — it may never carry body copy on a band. Use `--text` inside bands; reserve
`--dim` for the ground and the panel. This is a rule, not an exception: no `skip_contrast_selectors`
entry is needed if the component layer obeys it.

`principle: label-provenance — changed: each hex keeps one role label and points at references/evidence.json for its pixel coordinates instead of being re-described in prose.`
`principle: measure-then-claim — changed: the four contrast numbers above are computed from the declared tokens, not asserted.`

## Proportion budget

| Share | Spend |
| ---: | :--- |
| **86%** | `--ink` ground and window body — the page is mostly empty terminal |
| **8%** | `--dim` secondary text, paths, labels, rules |
| **4%** | `--accent` functional colour: focus, selection, one active key at a time |
| **2%** | `--ok` / `--warn` / `--error` status only: dots, guards, meters |

Status colour is a signal, not decoration. If a screen is more than 4% accent, it has
stopped reading as Pi.

## Type

- One stack: `--font-mono` = `ui-monospace, "JetBrains Mono", "IBM Plex Mono", "SFMono-Regular", monospace`.
- Ladder: **12 / 13 / 14 / 16 / 20 / 28 px** (`--fs-xs` … `--fs-2xl`), line-height `--lh: 1.5`, tracking `0`.
- Floor: 12 px (`check.min_type_px: 12.0`). There is no display face and no bold ladder: weight is the only emphasis.

## Space, radius, grid

- Spacing is the 4 px ladder `--sp-1` … `--sp-10` = 4 … 40 px.
- Radii are `--r-sm: 6px`, `--r-md: 10px`, `--r-lg: 18px`.
- The layout is a character grid, not a fluid grid: `--cols-compact: 80`,
  `--cols-standard: 100`, `--cols-wide: 120`; `--cell-w: 1ch`, `--cell-h: calc(var(--lh) * 1em)`.

## Primitives and blocks

| Kind | Class | Meaning |
| :--- | :--- | :--- |
| primitive | `.pc-win` | the terminal window (the only shadow in the look) |
| primitive | `.pc-line` | one transcript line: command, output, event, dim |
| primitive | `.pc-band` | inset band grouping lines |
| primitive | `.pc-key` | one keyboard trigger / keybar cell |
| primitive | `.pc-meter` | context / progress segments |
| primitive | `.pc-status` | state dot + label on the status line |
| block | `.pc-dialog` | guard / confirm overlay |
| block | `.pc-diff` | patch view |
| block | `.pc-config` | `pi config` resource list |
| block | `.pc-tool` | collapsed tool card |

Every screen ends with the status line: `.pc-meter` + `.pc-status` showing the model,
context percentage and a state dot at minimum.

## Motion policy

Motion is **stepped only**; `look.json` declares `motion.mode: "stepped"` with
`allow_steps: true`, `allow_linear: true`, no curve-token prefixes, and duration
prefixes `--step-`, `--blink-`, `--spin-`, `--caret-`.

| Token | Value | Applied as |
| :--- | :--- | :--- |
| `--blink-caret` | `1000ms` | caret blink, `steps(2)` |
| `--spin-cycle` | `80ms` (`--step-frame`) | spinner, `steps(8)` |
| `--caret-stream` | `120ms` | streaming caret advance |

No `ease`, `ease-in`, `ease-out`, `ease-in-out`, `cubic-bezier()` or spring may appear.
Under `prefers-reduced-motion: reduce`, every animation and transition is set to `none`
by the component layer (CP2) — the contract freezes, not slows.

## Provenance

The palette was sampled from Pi 1.7.0 `docs/images/interactive-mode.png` (the primary
capture) with 5x5 medians; pixel coordinates, crop files and hexes are recorded in
`references/evidence.json`. Three values are documented derivations rather than samples:
`panel` (one step off a pure-black ground), `dim` (lifted to clear 4.5:1), and the spinner
(thin stroke, not 5x5-measurable — sampled from a flat neighbour). The substrate rules
(grid, ANSI-16, glyphs, truncation, focus, keybar, status row) are in
[`profiles/ghostty.md`](profiles/ghostty.md).

## Gate evidence

- `design-pack verify looks/pi-console` — PASS (2026-12-12): 7 files, 0 fail / 0 warn.
- `design-pack check looks/pi-console` — PASS (2026-12-12): 6 HTML targets × 7 viewports = 42 viewport checks, 0 issues (headless Chromium; ≤100 ms press budget, 12 px type floor, 4.5:1 contrast floor).
- Negative controls stay in `tests/fail_control*.html`; the unit suite (22 tests) was green on the same date. Human sign-off is not part of the gate — a PASS is machine conformance and behaviour only.
