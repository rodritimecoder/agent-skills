# conductor tells @ boot — notes, thinking dots, caption status, star spinner

Frame-exact measurement of the conductor's tells in
`kem_glitch/2026-10-06_glitch_orchestra_alignment_first_DeKBMCQNRXU/source.mp4`
(1080×1920 @ 30 fps), window 2.50–10.00 s (frames 75–309, after the boot
scroll settles). Rect `140,640,520,360`, pitch 18.50 px (body 292 px / 16 cells).

```bash
sprite-forge particles <source.mp4> --rect 140,640,520,360 \
    --from 2.5 --to 10.0 --map 16x10 -o traces/conductor_tells_boot/
sprite-forge particles-verify traces/conductor_tells_boot/
# PASS — max position error 0.125 art cells, tint 16, 0 mismatches (225 frames, 42 steps)
sprite-forge particles-verify traces/conductor_tells_boot/ --mutate 2
# FAIL (exit 1) — shifted step measures 1.065 cells: the gate can fail
```

`sheet.png` is the first frame of each of the first 12 steps with detections
boxed. All coordinates below are body-relative art cells (origin = body bbox
top-left, x right, y down) unless stated canvas-relative (origin top-left of
the 22×18 canvas, body at PAD_X=3, REST_ROW=6).

## Music notes (`outputting`) — stepped conveyor, 11-frame tick

Each note spawns as ♪, morphs to ♫ **in place** after one tick (~11 frames =
363 ms, observed range 10–12), despawns or hops one slot right. Slots, glyph
bbox 26×44 px (1.41×2.38 cells) for ♪, 36×49 px (1.95×2.65) for ♫, all coral
`#e17c51` family:

| Slot | ♪ centre | ♫ centre |
| :--- | :--- | :--- |
| S1 (beside head) | (16.90, 0.10) | (16.87, 0.24) |
| S2 (upper right) | (18.75, −3.75) | (18.70, −3.59) |
| S3 | (20.60, −3.75) | — (hops+morphs to S4) |
| S4 | — | (22.40, −3.59) |

Bursts spawn at window frames 0, 65, 136, 205 (period 65–71 frames). Within a
burst: tick0 ♪@S1 · tick1 ♫@S1 + ♪@S2 · tick2 ♫@S2 + ♪@S3 · tick3 ♫@S4.

**Implemented (corrected after operator review):** the full burst cycle —
♪@S1 → ♫@S1+♪@S2 (up) → ♫@S2+♪@S3 (right along the top) → ♫@S4 → 792 ms
gap — rendered as a DOM overlay (`.note-layer`) at the measured centres, so
S3/S4 appear past the canvas edge in the gap exactly as in the reel instead
of being clamped or omitted. Earlier revision omitted S3/S4 and looped
without the burst gap, which read too fast and truncated the path; that was
wrong against this measurement. Glyph ink centres verified by screenshot
measurement to within 0.3 cells of the slots above (font 3.3×px).

## Thinking dots (`thinking`) — frames 82–138 (5.23–7.10 s)

8 steps, holds [8,6,8,7,7,7,7,6] frames, dot counts [8,6,7,8,5,5,14,5]. Dots
are 0.6 cells (11 px); slots span x 2.5–14.5, y −5.0…−3.5 body-relative in two
bands. Colours are **white and yellow only** (424 detections, zero coral) —
the previous model's coral third colour and settle-into-band finale were
invented and are gone. Step 6's 14-dot set is a real dense frame at f126.

**Implemented:** the 8 measured sets verbatim in `THINKING_STEPS`
(dx = left edge, rowAbove from rest top), palette `--spawn-flash`/`--yellow`,
dot size 0.6. The pack loops the 8 steps; the reel switches mood at f139.

## Caption status text — frame-exact changes in the boot window

Two different texts exist and must not be conflated: the transcript line
`└ Tuning up.` (capital T, full stop, ~2.5 s) and the caption line under the
platform, `✱ warming up`. Caption-band diff scan (status text region, star
excluded) finds exactly two changes before the scene cut at f309 (10.30 s):

| Frames | Status (after coral `✱`, grey `--dim` text) |
| :--- | :--- |
| ≤156 (…–5.20 s) | `warming up` |
| 157–230 (5.23–7.67 s) | `in tune` |
| 231–308 (7.70–10.27 s) | `ready` |

`caption_frames.png` shows f150/f165/f225/f240. Later verbs surveyed at 1 s
sampling (contact sheets, not frame-exact): `conducting` (stage, ~25–36 s),
`listening` (~37–39 s), `his taste` (~40–41 s, while taste blocks fall),
`aligning` (~56–63 s), with yellow `you: intent?` / `you: answers` /
`you: refs?` / `you: these?` prompts replacing the status line (~54–66 s).

**Implemented:** `examples/terminal.html` conductor caption reads
`warming up` (the boot moment its transcript line depicts); `pack.html` stage
conductor reads `conducting`. Board conductor status was not measured in this
pass and is left blank rather than guessed.

## Star spinner — 6 glyphs, 43-frame cycle

The `.star` glyph cycles through six distinct shapes (template-matched per
frame; dot-phase starts measured 43 frames apart at f106/149/191/234/277):

`✳` (7f) → `·` (8f) → `✚` (7f) → `✱` (7f) → `✶` (7f) → `✻` (7f) → repeat

Glyph bbox ≈44×44 px (2.4 cells), coral. `star_sheet.png` shows one exemplar
per glyph in cycle order (frames 102, 106, 113, 121, 90, 134).

**Implemented:** `sprites.js` tick() advances every `.star` caption span
through this cycle on the 33 ms frame gate. HTML ships `✳` (cycle start) as
the no-JS/reduced-motion frame; paused and reduced-motion freeze the glyph.
