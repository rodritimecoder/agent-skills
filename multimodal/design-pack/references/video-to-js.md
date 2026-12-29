# Reference Video to JS (`motion-forge`)

Minimal 3-command toolkit matching the 6-step video remake loop:

1. **Isolate & crop** the clean clip (`motion-forge extract`)
2. **Understand structure + motion** by inspecting `ref.mp4` and `sheet.jpg`
3. **Write deterministic JS** exposing `window.film.frame(t)` (or `window.seek(t)`)
4. **Film your own version** (`motion-forge capture --mp4`)
5. **Compare & gate** (`motion-forge verify --check-loop --sheet diff.jpg --video sbs.mp4`)
6. **Patch and repeat** until visual and temporal checks hold

The agent owns steps 2, 3, and 6. The CLI owns only steps 1, 4, and 5.

> Full pre-simplification tooling (`motion_loop.py`, `fit3d.py`, `sprite_forge.py`, WebGL/scroll scaffolds, audio-onset sync, `inspect`, `feedback`) is archived at git tag **`archive/design-pack-full-2026-12-29`**. Restore any file with:
> `git checkout archive/design-pack-full-2026-12-29 -- multimodal/design-pack/scripts/<file>`

## Commands

Requires Python 3.8+ + Pillow + `ffmpeg`/`ffprobe`, and Node + Playwright/Chromium (via `scripts/browser_launch.mjs`) for `capture` and `verify --html`. Exit codes: `0` pass, `1` gate fail, `2` usage error, `3` missing runtime.

```bash
# 1. Trim/crop reference -> frames/, ref.mp4, sheet.jpg, trace.json
motion-forge extract reel.mp4 --from 111.97 --to 114.97 --rect 144,278,840,840 -o stage/

# 2. Render deterministic HTML/JS -> rendered/ (+ optional render.mp4)
motion-forge capture out/scene.html -o cap/ --fps 30 --frames 89 --width 420 --height 420 --loop-end-sec 12.0 --check-determinism --mp4

# 3. Gate: pixel_mae, silhouette_iou, loop_seam_mae, determinism_mae, browser errors
motion-forge verify stage/ --html out/scene.html --check-loop --period-sec 12.0 --sheet diff.jpg --video sbs.mp4
motion-forge verify stage/ --html out/scene.html --require-pixels   # fails loud if stage/ has no raw frames/

# 4. Negative controls (all must exit 1)
motion-forge verify stage/ --rendered cap/rendered --check-loop --mutate phase
motion-forge verify stage/ --rendered cap/rendered --check-loop --mutate palette
motion-forge verify stage/ --rendered cap/rendered --check-loop --mutate seam
motion-forge verify stage/ --rendered cap/rendered --check-loop --mutate determinism
```

## Contract

- Page exposes `window.film.frame(t)` (OpenFilm-compatible) or `window.seek(t)` over a `#stage` element (override with `--selector`, or `html`/`body`/`page` for full viewport).
- `extract` produces `frames/f_*.png`, `ref.mp4` (skip with `--no-video`), `sheet.jpg` (12-tile contact strip), and minimal `trace.json`.
- `verify` gates:
  - `pixel_mae` (when `stage/frames/` exists; `null` on trace-only stages unless `--require-pixels` is set)
  - `silhouette_iou` (border-background distance mask vs reference frames or `trace.json` bbox)
  - `loop_seam_mae` (`f_00001.png` vs `f_loop_end.png`, gated when `--check-loop`)
  - `determinism_mae` (mid-clip frame re-captured out of order as `f_det_probe.png`)
  - zero `pageerror` / `console.error`
- `--sheet diff.jpg` renders **REF | RENDER | SILHOUETTE** (`gray`=overlap, `red`=ref missed, `cyan`=extra render). `--video sbs.mp4` stitches `ref.mp4 | render.mp4` side by side for direct video comparison.

## Worked example

[`examples/mobius_dg2k/`](../examples/mobius_dg2k/README.md) ships `mobius.html`, `mobius.js`, `sheet.jpg`, and `trace.json` (no raw `frames/`):

```bash
motion-forge verify examples/mobius_dg2k --html examples/mobius_dg2k/mobius.html --check-loop --period-sec 12.0 --json
motion-forge verify examples/mobius_dg2k --html examples/mobius_dg2k/mobius.html --check-loop --period-sec 12.0 --require-pixels --json
```
