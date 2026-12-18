# Mobius Disk Example (`Dg2kHl_Ntic`, 30 fps Video to JS)

Worked reference-video-to-JS example for [design-pack](../../SKILL.md) using [motion-forge](../../references/video-to-js.md). The trace and renderer are fitted to the steady single `THIRD GO` Mobius disk directly out of native 30 fps source frames (`111.97s–114.97s`, crop `144,278,840,840`, Instagram reel `Dg2kHl_Ntic`) — bypassing SVG coordinate tracing — and reproduce it with a zero-dependency Canvas 2D 3D renderer ([mobius.js](mobius.js), [mobius.html](mobius.html)). The reference contact sheet now shows the original p5.js Gen Art Bench Mobius ring frames extracted from the *AI Avengers — Unite!* stream (`r-uKhp1a9II`, 2026-12-16, clean window `39:20.8` onward, 89 consecutive frames at 30 fps, `400x400` crop `[583, 349, 400, 400]` from the `1920x1080` screen share).

![89-frame 30 fps reference contact sheet (r-uKhp1a9II)](sheet.jpg)

## Provenance (`cite-what-you-claim` / `label-provenance`)

**Kem verbatim quotes (Instagram reel `Dg2kHl_Ntic`):**
- `[00:19]` *"Models generally reach for SVG, which is basically drawing by typing in coordinates, and it often just looks awful because it doesn't really understand visual semantics."*
- `[00:39]` *"That's why I generally lean towards JavaScript with strong visual references"*
- `[01:05]` *"Temporality, it's the pacing and how something feels when it moves."*
- `[01:28]` *"Astra was only allowed to watch. It filmed its own version, spotted its own mistakes, and by the third go, it had it in my ink style and it loops perfectly."*
- `[01:55]` *"you can show it what you mean instead of trying to describe it."*

**Kem verbatim quotes (AI Avengers stream `r-uKhp1a9II`, 2026-12-16, Gen Art Bench walkthrough):**
- `[39:29]` *"And this is a Mobius ring."*
- `[39:40]` *"in this case it's inked threeD, so it's actually twoD, right, but it just has the effect of being threeD."*
- `[40:08]` *"this is being rendered as stra- flat [UH] JavaScript. So so so it's not WebGL."*
- `[40:34]` *"it's literally P five dot J S, right?"*
- `[40:42]` *"This is a classic tool for creating generative art."*

**Ours (measurements & model inference, not Kem's words):**
- Extracted 89 consecutive native 30.00 fps frames strictly inside `111.97s–114.97s` at `840x840` (`[144, 278, 840, 840]`) — after the zoom-in settles and before the `115.07s` dissolve wipe — for the `trace.json` geometry and fitted renderer.
- Replaced `sheet.jpg`'s 12-tile reference strip (`f001`–`f089`, `0.00s`–`2.93s`) with frames extracted via ffmpeg from `r-uKhp1a9II`'s clean Mobius screen-share window: `mobius_seg.mp4` starts at `38:30`, `--from 50.8 --to 53.7667 --rect 583,349,400,400` (ring phase aligned to the fitted stage; ends before the `40:32` Google/p5.js tab switch).
- Measured warm paper `#e4e2e0` (`bg_luma` `p5=219.3`, `p50=226.3`, `p95=232.3`) and deep engraving shadow ink `#1b1a1f`.
- Measured outer `aspect` closing from `0.978` (`0.00s`) to `0.384` (`2.93s`) while normalized centroid `cy_norm` completes an exact **60-frame (`2.00s`)** secondary period (`r = 0.999` autocorrelation).
- Model inference: pairing a `2.00s` internal twist-orbit with a `12.00s` full 3D Y-revolution (`90°` quarter-turn per `3.00s`, `6:1` integer harmonic) produces an exact seamless loop (`loop_seam_mae = 0.0` at `t = 12.0s`) and exposes the OpenFilm-compatible `window.film = { frame(t), duration: 12.0, width: 420, height: 420 }` + `window.seek(t)` interface.

## Files & Verification

- [trace.json](trace.json) — 89-frame native 30 fps geometry, palette, and harmonic measurement
- [sheet.jpg](sheet.jpg) — 12-tile annotated reference frame strip (`f001`–`f089`) extracted from the `r-uKhp1a9II` Mobius screen-share (trace/renderer fit remains the Dg2k native stage)
- [mobius.js](mobius.js) — procedural 3D Canvas 2D Mobius renderer (v4: true half-twist ribbon with flat faces + thickness walls, uv-space longitudinal line strokes depth-tested against a per-pixel quad depth buffer so overlaps occlude cleanly, fresnel/specular silver zones, fitted yaw/roll motion, cached deterministic paper grain, `setParams` geometry/material/line overrides)
- [mobius.html](mobius.html) — interactive + Playwright-capturable player (`Space` play/pause, `ArrowLeft`/`ArrowRight` step ±1 frame)

```bash
motion-forge verify . --html mobius.html --check-loop --period-sec 12.0 --json
motion-forge verify . --html mobius.html --check-loop --period-sec 12.0 --mutate phase
motion-forge verify . --html mobius.html --check-loop --period-sec 12.0 --mutate palette
motion-forge verify . --html mobius.html --check-loop --period-sec 12.0 --mutate seam
design-pack check mobius.html
```

Current (v3 ribbon renderer) `verify` readings:

- Shipped stage (trace-synthetic; no raw `frames/` shipped, so `pixel_mae=null` and `--require-pixels` fails loud on exactly that): `pass=true`, `score=0.8898`, `aspect_mae=0.0300`, `silhouette_iou=0.7956`, `palette_err=9`, `velocity_mae=0.1060`, `loop_seam_mae=0.0`, `determinism_mae=0.0`.
- Local fit stage with the 89 native 840px frames registered as `frames/` (recovered from the reel at 1:50–1:55, not shipped in git): `pass=true` under `--require-pixels --check-loop`, `score=0.9120`, `silhouette_iou=0.8824`, `pixel_mae=0.0848`, `aspect_mae=0.0300`, `center_err=0.0127`, `velocity_mae=0.1060`, `loop_seam_mae=0.0`, `determinism_mae=0.0`. Held-out frames (17/41/65/83) mean `pixel_mae=0.0838`, IoU 0.857–0.900 vs overall `0.0848` — no measurable overfit. Progression on the same raw stage: v2 tube `0.7929` / `0.1159` → v3 ribbon `0.8008` / `0.1035` → +registration fix `0.8478` / `0.0934` → +fitted pose (below) `0.8824` / `0.0848`.

Registration note: mask-to-mask shift measurement against the native frames found a time-varying centroid error (up to 22px at 420px wide in late frames) in the inherited hardcoded bob; a loop-safe Fourier correction (`bobCx*`/`bobCy*` params, harmonics 1 and 6 of the 12s period) fitted to that shift field brings residual misregistration to ≤3px on hero frames — this was the single largest fidelity win (raw IoU 0.8008 → 0.8478).

Pose note: per-frame yaw/pitch/roll were then fitted to the native silhouettes (Python port of the geometry, mask-mismatch objective on 12 sampled frames) and distilled into a global loop-safe analytic motion: yaw rate −2π/12 rad/s (opposite sign to the v2 inference), roll rate 3π/12 rad/s, pitch ≈0.04, near-orthographic camera (`camDist≈10.2`), thick strip (`halfD≈0.088`). Quantizing the rates to loop-closed values cost <1% silhouette mismatch vs the unconstrained fit. The bob correction was re-registered against the new pose (raw IoU 0.8478 → 0.8824).

Known remaining gaps (v4 is close in silhouette and motion, not pixel-identical): silver zones are dimmer than the reference's bright crescents and the `t=0` top crescent sits right-of-center vs the reference's top-left (brighter/mirrored-light variants measured worse on pixel_mae and were rejected); edge-on caps at `t≈2.93s` lack the reference's bright hatched caps; fine line spacing/moiré at native resolution differs in phase. The original's exact environment lighting was not recovered.
