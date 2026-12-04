# pi-console · Ghostty profile — terminal substrate

A profile is the same look on a different substrate, not a second look. This
one covers the real terminal: character cells, ANSI colour, keyboard only.
The HTML page is the mirror of this surface, not the other way round.

## 1 · What this profile is

The terminal **is** the substrate. `.pc-win`, `.pc-band`, `.pc-key` and
`.pc-status` are the HTML mirror of things a terminal already owns: a window,
a full-width band, a reverse-video key hint, a bottom status row. Ghostty is
the reference renderer; nothing here depends on Ghostty-only features, so
any 16-colour terminal with a block cursor can render the look.

Three rules carry it:

1. **One palette.** The ten look tokens are the only colours. The capture's
   teal and purple (see §Exceptions) collapse into `accent` and `dim`; no
   eleventh colour is added at the terminal layer.
2. **One grid.** Layout is measured in cells, never in pixels. Resizing the
   font changes the cell size, not the column count.
3. **The status row is mandatory.** Every screen ends on it; no dialog, no
   scrollback, no full-screen tool may take it away.

Measured basis (crop coordinates in `references/evidence.json`; the raw
pixels are `#000000` ink, not the contract token):

| fact | coordinate | sampled |
| :--- | :--- | :--- |
| ink / one background | `ref_01_window.png` (600, 240) | `#000000` |
| tool-result band | `ref_02_transcript.png` (600, 400) | `#2a3229` |
| window frame, 2 px | `ref_02_transcript.png` (14, 16) | `#333333` |
| text (bold glyph) | `ref_02_transcript.png` (112, 309) | `#d4d4d4` |
| dim (footer glyph) | `ref_03_footer.png` (1205, 148) | `#666666` |
| ok (chrome only) | `ref_01_window.png` (136, 48) | `#65c466` |
| accent (chrome only) | `ref_01_window.png` (184, 40) | `#88cbf1` |

The contract's `dim` `#7d8590` is 5.22:1 on `ink` and 4.65:1 on `band`;
the sampled `#666666` is 3.66:1 and fails the 4.5 rule in `docs/themes.md`.
That lift is deliberate — it is the profile's one usability derivation.

## 2 · Character grid

Three widths, one height floor. `cell = 1ch × 1.5em`; at the reference
14 px mono that is 8.4 × 21 px, but the grid is defined in `ch` so the
column count survives any font size.

| columns | text budget | grid at 14 px | window at 14 px | use |
| ---: | ---: | :--- | :--- | :--- |
| 80 | 78 cells | 672 px | 688 px | minimum; header collapses |
| 100 | 98 cells | 840 px | 856 px | default transcript |
| 120 | 118 cells | 1008 px | 1024 px | wide tool output |

- **Padding:** 8 px (`2 × --sp-1`) on all four sides
  (`window-padding-x = 8`, `window-padding-y = 8`). Bands span the full
  column count inside that padding; band text is inset 1 cell each side, so
  the budget is `columns − 2`.
- **Rows:** minimum 24. The 24-row skeleton is fixed:

  | row | content |
  | ---: | :--- |
  | 1 | header / resource title (`[Context]` …) |
  | 2–3 | startup or session meta |
  | 4–20 | transcript (bands and output) |
  | 21 | working line |
  | 22 | input row |
  | 23 | keybar |
  | 24 | status line (mandatory) |

  At 30+ rows the transcript grows; rows 21–24 never move.
- **Rounding:** a window size rounds **down** to whole columns and rows and
  leaves the remainder as outer inset. No fractional cells, no scrollbars.
  If the result is under 80 × 24, say so in the status line rather than
  shrinking type.

## 3 · ANSI-16 mapping

Hexes are the look tokens (the HTML mirror uses the same values). The
sampled pixels and the delta are in `references/README.md`; where the
capture differs the token wins, because a terminal theme and an HTML page
must not disagree.

| # | role | token | hex | where used |
| ---: | :--- | :--- | :--- | :--- |
| 0 | black | `--ink` | `#000000` | ink: page and window background |
| 1 | red | `--error` | `#ec6765` | failure, removed diff, blocked dot |
| 2 | green | `--ok` | `#65c466` | success chrome: running dot, passed test |
| 3 | yellow | `--warn` | `#f2ca44` | attention: line ranges, pending guard |
| 4 | blue | `--accent` | `#95bdb7` | links, paths, selection — teal, as captured |
| 5 | magenta | `--spin` | `#ad95b8` | working spinner (capture purple) |
| 6 | cyan | `--accent` | `#95bdb7` | alias of 4: the capture's content accent *is* teal |
| 7 | white | `--text` | `#d4d4d4` | body, prompt, labels |
| 8 | bright black | `--dim` | `#7d8590` | hints, truncation markers, inactive meta |
| 9 | bright red | `--error` | alias of 1 — unused |
| 10 | bright green | `--ok` | alias of 2 — unused |
| 11 | bright yellow | `--warn` | alias of 3 — unused |
| 12 | bright blue | `--accent` | alias of 4 — unused |
| 13 | bright magenta | `--spin` | alias of 5 — unused |
| 14 | bright cyan | `--accent` | alias of 6 — unused |
| 15 | bright white | `--text` | alias of 7 — unused |

- 9–15 are **aliases, not new colours**: the look never emits bright SGR,
  so a program that does cannot drift outside the palette. Bold is weight,
  not hue.
- No 256-colour or truecolour values. Eight slots carry the whole look.
- Contrast on `--ink`: text **14.17** · dim **5.63** · ok **9.64** ·
  accent **10.24** · spin **7.77** · warn **13.31** · error **6.69**.
  Two traps: `--dim` is **3.55 on `--band`** and `--error` is **4.22 on
  `--band`** — neither may carry copy on a band. Bands use `--text`.

## 4 · Box drawing and glyphs

Exactly this set. All are single-cell, BMP, present in any reasonable mono;
no Nerd Font, no emoji, no private-use codepoints.

| glyph | name | use |
| :---: | :--- | :--- |
| `─` | U+2500 | horizontal rule: working line, band separators, dialog dividers |
| `│` | U+2502 | vertical divider: panes, config columns |
| `┌` `┐` `└` `┘` | U+250C 2510 2514 2518 | corners of `.pc-dialog` and `.pc-config` |
| `├` `┤` `┬` `┴` `┼` | U+251C 2524 252C 2534 253C | junctions: config tree, diff header, table grid |
| `·` | U+00B7 | separator: keybar (`enter select · esc cancel`), status (`model · 10.3%`) |
| `●` | U+25CF | filled dot: running/ok state; selected row marker |
| `○` | U+25CB | hollow dot: idle/pending state |
| `▸` | U+25B8 | collapsed tool card; tree node (`ctrl+o` expands) |
| `◐` | U+25D0 | working state: half-filled dot between idle `○` and running `●` |
| `↑` `↓` | U+2191 2193 | move/scroll hints in the keybar and the footer meter |
| `›` | U+203A | breadcrumb / prompt continuation (`~/pi › agent`) |
| `$` | U+0024 | shell command prefix (capture: `$ pwd && find …`) |
| `>` | U+003E | input prompt and "return" hint |

The capture's working line is `∴ Woolgathering…` between two `─` runs; the
`∴` (U+2234) is optional decoration and may be dropped at 80 columns. The
ellipsis is always `…` U+2026, one cell — never three dots, never `...`.

## 5 · Truncation and overflow

- **Hard budget:** `columns − 2` cells for band text (1-cell inset each
  side); `columns` for rules. Measure the budget in cells, not bytes.
- **One logical line = one row.** No wrapping inside a band, a tool card or
  the keybar. A wrapped band reads as two results.
- **Truncate, don't reflow:** keep `budget − 1` cells and append `…` in the
  last cell. If the truncation lands on a wide (2-cell) glyph, replace the
  partial glyph with a space, then `…`.
- **Tool output is folded, not cut:** the visible form is the capture's
  `… (N earlier lines, ctrl+o to expand)`. `N` is computed; `ctrl+o` expands
  in place and the band grows by whole rows, never by half a row.
- **No horizontal scroll.** Long paths and model ids truncate; the terminal
  owns vertical scrollback, the app owns the viewport.

## 6 · Focus and selection

- **Selection is reverse video** (SGR 7): `selection-background = text`,
  `selection-foreground = ink`. No hue change, no blue highlight.
- **Focus is reverse video** on the active pane's title cell or the input
  prompt cell. Unfocused panes are `dim`. Focus never uses `accent`.
- **Caret is a block**, one cell, `cursor-style = block`. Blink 1 s
  `steps(2)`, frozen under `prefers-reduced-motion`. No bar cursor, no
  underline cursor.
- The terminal's own "unfocused cursor" is hollow; that is the one place the
  look accepts the host's rendering.

## 7 · Keybar

One row, row 23, right-aligned to the last column, above the status line.
A key is a `.pc-key`: key name in `text`, action in `dim`, joined by ` · `.

```
                              enter select · esc cancel
```

- Minimum form at 80 columns: `enter select · esc cancel`.
- Full form at 100+: `↑↓ move · enter select · esc cancel`.
- Overflow drops whole ` · ` segments **from the left**; the last segment
  (`esc cancel`) is never dropped. No wrapping, no smaller type.
- The keybar is the only place a key name is capitalised; actions are
  lowercase, imperative, two words maximum.

## 8 · Status line

The last grid row (row 24), always:

```
● gpt-5.6-sol · 10.3% · $0.076
```

- **Contents, minimum:** state dot · model · context %. Tokens, cost, branch
  and mode are optional extras, in that order, `dim`.
- **State dot:** `●` in `ok` = running; `●` in `warn` = waiting on input;
  `●` in `error` = failed; `○` in `dim` = idle. The dot is functional colour,
  not decoration.
- **Alignment:** dot + model left, context % and cost right-aligned to the
  last column. At 80 columns drop cost first, then model from the right with
  `…`; never drop the dot or the percentage.
- At 30+ rows the capture's two-row footer may be used (path, then tokens /
  cost / model); at 24 rows it compresses to the one mandatory row.
- The line is repainted every frame and never scrolled away.

## 9 · Exceptions — what the terminal cannot do

| HTML mirror can | terminal cannot | rule here |
| :--- | :--- | :--- |
| 1 px hairline borders, 6/10/18 px radii, window shadow | cells are atomic; a border is a glyph row | use `─ │ ┌ ┐ └ ┘`; no 1 px frame, no radius, no shadow |
| 0.5ch insets, half-cell bars, sub-cell chart marks | no half cells | every inset is a whole cell (1ch); no half-cell indicators |
| ship JetBrains Mono, guarantee metrics | the user owns the font | require any mono with the glyph set in §4; ligatures off (`=>` must not collapse); no Nerd Font |
| absolute hex, guaranteed contrast | ANSI slots are user-remappable | the look is guaranteed only with this palette installed; state that in the README |
| hover, click, pointer targets | keyboard only | no hover states; expand with `ctrl+o`, select with `enter` |
| gradient, blur, opacity | none | flat fills only; dim is a colour, not alpha |
| inline images, sprites | no image protocol | no sixel/kitty graphics; the mark is text |

The capture's content accents — teal `#95bdb7` on paths and the `pi` mark,
purple `#ad95b8` on the spinner — are real pixels but not in the ten-colour
contract. Until the lead widens the palette, they map to `accent` and `dim`.
That is the one place this profile knowingly renders differently from the
screenshot it was measured against.
