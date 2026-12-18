# later tells — halo sparkles, refs ping, colour flash

Measured from `kem_glitch/2026-10-06_glitch_orchestra_alignment_first_DeKBMCQNRXU/source.mp4`
with `sprite-forge particles` (same method as `conductor_tells_boot/`).

```bash
sprite-forge particles <source.mp4> --rect 170,690,280,150 \
    --from 54.6 --to 57.6 --map 16x10 --pitch 18.1 -o traces/conductor_tells_later/halo/
sprite-forge particles <source.mp4> --rect 285,820,140,120 \
    --from 61.4 --to 64.8 --map 16x10 --pitch 10.5 -o traces/conductor_tells_later/ping/
sprite-forge particles-verify traces/conductor_tells_later/halo/   # PASS 0.123 cells
sprite-forge particles-verify traces/conductor_tells_later/ping/   # PASS 0.125 cells
# both FAIL under --mutate (shifted step measures >1.0 cells)
```

## Halo sparkles (`aligning`, frames 8–64 of the halo window)

Two white sparkle stars hover at a fixed height **3.97 cells above the body
top**, traversing right→left in hops of 1.88 cells every ~3–7 frames, plus a
small coral dot (0.5 cells) that traverses left→right and grows into a star.
Star glyph: sharp 6-point star (✶ shape, bbox 2.15×2.38 cells, fill ratio
0.43, colour #f8f8f5). Slot centres (body-relative x, from full-frame
re-measurement — see errata below): 1.95 + 1.87·k for table slots 0..7
(true grid 0.04 + 1.87·k, k=0..8; table slots map to true slots 1..8).

Measured step table (44-frame loop, frames 8–51 of the window; S=star slots,
D=dot slots, holds in frames):

| Step | Stars | Dots | Holds |
| :--- | :--- | :--- | :--- |
| 0 | {0,7} | {2} | 4 |
| 1 | {0,7} | {3} | 3 |
| 2 | {6} | {3} | 3 |
| 3 | {6} | {4} | 5 |
| 4 | {5} | {} | 7 |
| 5 | {4} | {6} | 4 |
| 6 | {3} | {6} | 3 |
| 7 | {3} | {0,7} | 3 |
| 8 | {2} | {0,7} | 5 |
| 9 | {1} | {7} | 3 |
| 10 | {1,7} | {} | 4 |

**Implemented:** `ALIGNING_STEPS` in `sprites.js` is this table verbatim
(star × slot centre −3.97 cells over the top, baseline via the same font
conversion as the notes). The previous right-to-left glyph wave with coral
specks is replaced. Loop point {1,7} → {0,7} is one hop plus a dot respawn,
continuous enough that no seam was added. Dot colour: measured mode is muddy
(#8a5e4b) because the dot is ~9 px; the dot reads as the far/depth element
(darker than the stars), so it is implemented as `--dim` grey per operator
correction — the earlier `--coral` conversion made it pop like a foreground
accent and broke the depth read.

**Errata (centring correction, two rounds):** the halo rect (x=170) clipped
the conductor's left edge (body abs x=158), and `frame_metrics` took its
origin from the visible head-top sliver (abs x≈192), not the body origin —
so trace slot x values sat ~1.9 cells left of body-relative truth. First
fix used a +0.77 correction derived from the wrong origin assumption and
was still visibly off-centre. Settled by full-frame re-measurement (body
bbox + star centroids per frame, 54.6–57.6 s): true slot grid is
0.04 + 1.87·k (k=0..8), stars anchored 3.97 cells over the *rest* top
(not the current pose top). `sprites.js` now uses 1.95 + 1.87·k for table
slots 0..7 (true slots 1..8); rendered ink centres re-measured from
screenshots match within 0.15 cells. Note the reel pair midpoint itself
sits +0.5 cells right of body centre — that asymmetry is in the source,
not an implementation error.

## Refs ping (`packet`, frames 0–~85 of the ping window)

White square dots (1.25 cells) accumulate in the gap between conductor and
frontend, **one every 500 ms** (arrivals at window frames 13/28/43 for dots
2/3/4; dot 1 already present), left→right slots at frontend-relative
x −7.5/−5.5/−3.75/−1.75 (y +2.25, head height), in sync with the
`refs n/4` caption counter. Each dot flashes near-white (#fcf6fd) on arrival
and decays over ~15 frames to settled grey (#a29fa5); at 4/4 all four flash
white again. After ~frame 90 the edit zooms in, which moves the dots
apparently — camera, not animation, excluded from the model. Dot 2's spawn
has a 1-frame transient at dot 3's slot (f13) before settling at its own
slot (f14); unmodelled, noted here.

**Implemented:** the ping lives in the `.comm-line` between bots, not on a
sprite canvas (slots 3–4 would fall outside the 22-cell canvas).
`Pixels.communicate()` now accumulates dots on the measured 500 ms cadence:
flash (`--spawn-flash`) → mid (`--text`) at +200 ms → settled (`--text-2`) at
+400 ms, all-flash at completion — and then the dots **stay up** (bright),
matching the "Four are up" zoom tiles where the row persists white after the
flash. An earlier revision reset to dim 1 s after the flash; that was wrong
against the reel and was corrected per operator review. The 3-step decay is
the measured ~15-frame fade compressed to three states (documented
modelling). Canvas `packet` mood now draws nothing — the receiver sprite is
idle in the reel while the gap dots fill.

## Surveyed, not implemented in this pass

- **Sol passed-flash:** at 85.33–85.40 sol's whole body flashes green for
  exactly 3 frames on the `fixing 2 → ✓ passed` flip, orange before/after.
  Needs a per-bot status system the pack doesn't have; recorded here as
  measured-but-not-implemented.
- **Status glyphs:** `● meeting` (white disc, ~67–72 s), `◷ checking` (pink
  clock, sol ~84 s), green `✓` pops over heads at verification (~73–77 s).
  Pack implements spinner (✱ cycle) and static ✓ passed text only.
- **Confetti** (board celebration pixel rain, ~86–89 s): explicitly out of
  scope per operator instruction.
