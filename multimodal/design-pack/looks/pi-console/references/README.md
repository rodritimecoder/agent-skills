# pi-console · measured references

Raw evidence for the `pi-console` palette. The captures come from Pi
`1.7.0`, file `docs/images/interactive-mode.png` (1500 × 1736, 2× device
scale). Every colour in this look is allowed to trace to a pixel here; the
two lifts that cannot (ink/panel and dim) are named at the end of this file.

## Crops

Cropped with PIL, no scaling, saved as PNG. Coordinates below are in the
source image; `evidence.json` stores coordinates in the **crop file**, where
`crop_x = source_x − left` and `crop_y = source_y − top`.

| file | source box | size | bytes | shows |
| :--- | :--- | :--- | ---: | :--- |
| `ref_01_window.png` | `(100, 60, 1400, 700)` | 1300 × 640 | 60 448 | window chrome (three traffic lights, folder glyph, `π - pi`), startup block (`pi v0.85.1`, key hints), and the full resource header: `[Context]`, `[Skills]`, `[Prompts]`, `[Extensions]`, `[Themes]` |
| `ref_02_transcript.png` | `(100, 700, 1400, 1420)` | 1300 × 720 | 65 098 | prompt band, planning line, tool-call band `read docs …`, tool-output block (`$ pwd && find …`, the `… (1 earlier lines, ctrl+o to expand)` truncation, `Dirs:` listing, `Took 0.0s`), second tool-call band with the yellow `1332–3031` line range |
| `ref_03_footer.png` | `(100, 1410, 1400, 1600)` | 1300 × 190 | 21 314 | working line `∴ Woolgathering…` with the `──` rules, block caret on the input row, and the two-line footer: path, `↑14k ↓206 R1.4k CH10.3% $0.076 (sub) 9.7%/272k (auto)`, model `(openai-codex) gpt-5.6-sol • high` |

## Sampling method

For every entry in `evidence.json`:

1. Open the crop, `convert("RGB")`.
2. Read the 5 × 5 patch centred on `(x, y)` — 25 pixels.
3. Take the **median** of the 25 red values, the 25 green values and the 25
   blue values independently; write the result as `#rrggbb`.

A median over a 5 × 5 patch rejects a single anti-aliased fringe pixel and
does not depend on one pixel's phase. The cost is that thin strokes cannot
be measured: a 2 px rule or a 2 px glyph stem is a minority of a 25-pixel
patch, so a colour is only recorded where the patch is substantially one
colour. `references/evidence.json` is the machine-readable form of this
page; every entry is re-checked against its crop with the same median.

## Palette: sampled vs contract

`ΔRGB` is the Euclidean distance between a sample and the shipped token.
Three tokens are derivations, not samples, and say so. Contrast is the
contract colour on its real surface (ink `#000000` or band `#2a3229`),
computed with WCAG relative luminance.

| role | sampled | contract token | source | contrast |
| :--- | :--- | :--- | :--- | ---: |
| `ink` | `#000000` | `#000000` | sampled | — (bg) |
| `panel` | `#000000` | `#0b0d10` | derived: one step off a black ground | — (bg) |
| `band` | `#2a3229` | `#2a3229` | sampled (tool band) | — (bg) |
| `prompt` | `#343540` | `#343540` | sampled (prompt band) | — (bg) |
| `border` | `#333333` | `#333333` | sampled (2 px frame) | 1.66 on ink |
| `text` | `#d4d4d4` | `#d4d4d4` | sampled | 14.17 on ink · 8.93 on band |
| `dim` | `#666666` | `#7d8590` | **lifted**: `#666` is 3.66:1 and fails 4.5 | 5.63 on ink · **3.55 on band** |
| `ok` | `#65c466` | `#65c466` | sampled (traffic light; no green content text exists) | 9.64 on ink · 6.08 on band |
| `accent` | teal `#95bdb7` (noted) | `#95bdb7` | noted, not 5x5-measurable (thin link stroke) | 10.24 on ink · 6.45 on band |
| `spin` | `#ad95b8` (noted) | `#ad95b8` | noted, not 5x5-measurable (thin stroke) | 7.77 on ink · 4.90 on band |
| `warn` | `#f2ca44` | `#f2ca44` | sampled (traffic light) | 13.31 on ink · 8.39 on band |
| `error` | `#ec6765` | `#ec6765` | sampled (traffic light) | 6.69 on ink · **4.22 on band** |

The blue `#88cbf1` sample is the title-bar folder glyph, **not** the accent:
the capture's content accent is teal, and the folder glyph is an emoji
gradient that never appears in the design. It is recorded in `evidence.json`
under `accent` with that caveat, so the role is not silently dropped.

Two surface rules follow:
- `--dim` never carries copy on `--band`/`--prompt` (3.55 / 3.26).
- `--error` never carries copy on `--band` (4.22) — error text sits on ink.

## Roles that could not be measured cleanly

| role | why | what was recorded instead |
| :--- | :--- | :--- |
| `ok` (green tool/output text) | the capture has no green content text; tool output is grey `#808080` | traffic-light green `#65c466` at `ref_01 (136, 48)`; labelled as chrome in `evidence.json` |
| `accent` (blue numbers/links) | no blue UI text; numbers are yellow, paths are teal | title-bar folder glyph `#88cbf1` at `ref_01 (184, 40)`; teal `#95bdb7` noted but not 5 × 5-measurable |
| `warn` | no warning text; the yellow `1332–3031` range is 2 px strokes | traffic-light yellow `#f2ca44` at `ref_01 (90, 48)`; the content blend `#dfe04e` is recorded as `highlight` |
| `error` | no error surface in the capture | traffic-light red `#ec6765` at `ref_01 (40, 48)` |
| `text` (regular weight) | regular glyph stems are thinner than 5 px, so the median blends toward the band | bold command glyph interior `#d4d4d4` at `ref_02 (112, 309)` |
| `border` (clean) | the frame is 2 px; no flat 5 × 5 patch exists | frame/band junction at `ref_02 (14, 16)` (see above) |

## Reproduce

```python
import json, statistics
from PIL import Image
for e in json.load(open("references/evidence.json")):
    im = Image.open("references/" + e["file"]).convert("RGB")
    x, y = e["x"], e["y"]
    vals = [im.getpixel((x+i, y+j)) for i in range(-2, 3) for j in range(-2, 3)]
    med = tuple(int(statistics.median(v[k] for v in vals)) for k in range(3))
    assert "#%02x%02x%02x" % med == e["hex"], e
```

13 entries, all exact. The four functional colours are the only samples
taken from chrome rather than content; that is the honest limit of this
capture, and the reason `tokens.css` ships the contract values, not the raw
pixels.
