# Reference Video to JS (`motion-forge`)

Use `motion-forge` when a visual reference is **continuous motion** (procedural 3D graphics, shaders, creative code, scroll choreography) rather than stepped pixel-art sprites (`sprite-forge`).

## Why direct Video -> JS beats Video -> SVG -> JS

In Kem's *Astra 6.3* reel (`Dg2kHl_Ntic`), he isolates two failure modes:

- `[00:19]` *"Models generally reach for SVG, which is basically drawing by typing in coordinates, and it often just looks awful because it doesn't really understand visual semantics."*
- `[01:05]` *"Temporality, it's the pacing and how something feels when it moves."*

Per-frame raster tracing (`MP4 -> potrace/vtracer -> per-frame SVG paths -> JS`) breaks down in four ways:
1. **Lost correspondence:** frame `N` has 43 contour points; frame `N+1` splits or shifts topology, so point morphing tears and jitters.
2. **Flattened lighting & form:** 3D bevels, shading gradients, and woodcut hatching become flat vector blobs.
3. **Code bloat:** 30 fps x 4 s = 120 huge `<path d="...">` dumps instead of ~150 lines of parametric JS.
4. **Zero editability:** tuning thickness, camera angle, or easing requires re-tracing every frame.

`motion-forge` extracts **all native 30 fps frames** in code (plus optional audio beats/RMS and 8-bin velocity pacing), measures continuous geometry/palette/periodicity tracks into `trace.json` alongside a two-stage inspection pair (`sheet.jpg` motion overview + full-resolution `heroes/` stills), scaffolds deterministic Canvas 2D or 3D perspective WebGL2 JS (timed or scroll-driven), and closes the loop via headless Chromium (`window.film.frame(t)` / `window.seek(t)` or `--scroll`) — or iterates autonomously with `motion-forge loop` on any model CLI.

## Open-source landscape & design lineage

| Project | What it does | Gap filled by `motion-forge` |
|---|---|---|
| [`openfilm/openfilm`](https://github.com/openfilm/openfilm) | Code-to-video framework & browser Studio (`film.html` timeline + WebGL/WebGPU/Canvas shot pages exposing deterministic `window.film.frame(t)`) rendered via Playwright Chromium + FFmpeg. | Outputs video from HTML/JS, so it has no 30 fps reference-video analyzer or closed-loop verification gate. `motion-forge` adopts `window.film.frame(t)` (+ `willReadFrequently: true`) so any scaffolded shot drops directly into an OpenFilm `film.html` track. |
| [`prometheion/skap`](https://github.com/prometheion/skap) | Apache-2.0 Three.js asset CLI & viewer with orthographic/normals/UV diagnostic renders, AST/budget/NaN checks, `<stem>.params.json` overrides, and `<stem>.feedback.md` notes. | Game-asset/CAD builder (Three.js + `manifold-3d`), no reference-video tracer. `motion-forge` borrows its multi-view/mode `inspect`, NaN/budget checks, and `.params.json` / `.feedback.md` sidecars without adding Three.js/Manifold deps; compose standalone `skap` (`skap export --format module`) for complex rigged or CSG 3D props. |
| [`cpppppp7/video2threejs`](https://github.com/cpppppp7/video2threejs) | Agent skill for procedural 1:1 Three.js scene reconstruction-by-code without GLB/raster asset dumps. | Agent methodology only; no deterministic 30 fps CLI extractor or automated silhouette/seam gate. |
| [`woodlats/animation-video-to-code`](https://github.com/woodlats/animation-video-to-code) | Next.js Web Worker + optical flow + Gemini/Claude tool analyzing UI screen recordings (~10 fps) into `MeasuredMotion` and Framer Motion / React Native code. | 10 fps cloud-API web app focused on UI transitions rather than native-framerate offline CLI + Canvas/3D loop gating. |
| [`vawe-hq/vawe`](https://github.com/vawe-hq/vawe) (`code-loop`) | Deterministic `window.seek(t)` headless Chromium renderer + loop-seam differ (`frame[0]` vs `frame[N]`). | No reference-video track extraction; `motion-forge` combines its deterministic capture & seam check with native extraction. |
| [`fraigo/python-video-to-canvas`](https://github.com/fraigo/python-video-to-canvas) | Dumps video frames into a large JS pixel array player. | Raster playback rather than editable parametric JS code. |

## CLI workflow (`motion-forge`)

Requires Python 3.8+ + Pillow + `ffmpeg`/`ffprobe` (and Node + Playwright for `capture` / `verify --html`). Zero `numpy`/`cv2`. Exit codes: `0` pass, `1` gate fail, `2` usage error, `3` missing runtime.

```bash
# 1. Extract EVERY native frame + audio beat/RMS envelope + sheet.jpg + full-res heroes/
motion-forge extract reel.mp4 --from 111.97 --to 114.97 --rect 144,278,840,840 -o stage/
motion-forge extract clip.mp4 --from 0 --to 2.0 --audio source.opus -o stage_av/

# 2. Scaffold Canvas 2D or WebGL2 3D procedural JS (timed or browser-scroll driven)
motion-forge scaffold stage/ --name mobius --mode parametric --period-sec 12.0 -o out/
motion-forge scaffold stage/ --name mobius3d --mode keyframe --renderer webgl --period-sec 12.0 -o out/
motion-forge scaffold stage/ --name scroller --mode scroll -o out_scroll/

# 3. Capture rendered frames deterministically (timed or real browser scroll + determinism probe)
motion-forge capture out/mobius.html --fps 30 --frames 89 --loop-end-sec 12.0 --check-determinism -o cap/
motion-forge capture out_scroll/scroller.html --scroll --fps 30 --frames 89 --check-determinism -o cap_scroll/

# 4. Closed-loop gate: aspect MAE, center, palette, IoU, pixel/velocity MAE, audio sync, seam, determinism
motion-forge verify stage/ --html out/mobius.html --check-loop --period-sec 12.0 --sheet diff.jpg
motion-forge verify stage/ --html out/mobius.html --check-audio-sync --min-audio-onset-lift 1.15 --json
motion-forge verify stage/ --html out_scroll/scroller.html --scroll --sheet diff_scroll.jpg

# 5. Model-agnostic deadline-bounded visual loop (Pareto, wobble gate, holdouts, step-up, resume)
motion-forge loop stage/ --html out/mobius.html --worker "cheap-cli --brief {brief}" --step-up-worker "frontier-cli --brief {brief}" --deadline 30m --max-iters 8 --check-loop --design-pack-check --json
motion-forge loop stage/ --html out/mobius3d.html --worker "agent-cli --brief {brief}" --inspect-3d --max-triangles 2000 --deadline 30m --json
motion-forge loop stage/ --html out/mobius.html --worker "cheap-cli --brief {brief}" -o run/ --resume --max-iters 12

# 6. Multi-view / normals / wireframe 3D inspection & human feedback sidecars
motion-forge inspect out/mobius3d.html --views front,right,top,iso --mode shaded,normals,wire --max-triangles 2000 -o insp/
motion-forge feedback out/mobius3d.html --add "tighten twist bevel"
motion-forge feedback out/mobius3d.html --done 1

# 7. Negative controls (all must exit 1; pass --no-check-determinism only if pre-rendered without probe)
#    `--require-pixels` on a trace-only stage (no frames/) must also exit 1: pixel_mae unavailable, never a silent null pass.
motion-forge verify stage/ --html out/mobius.html --check-loop --mutate phase
motion-forge verify stage/ --html out/mobius.html --check-loop --mutate palette
motion-forge verify stage/ --html out/mobius.html --check-loop --mutate seam
motion-forge verify stage/ --html out/mobius.html --check-loop --mutate determinism
motion-forge verify stage/ --html out/mobius.html --check-loop --mutate velocity
motion-forge verify stage/ --html out/mobius.html --check-audio-sync --mutate audio-sync
```

### Temporality: velocity gating, audio onset sync, scroll choreography & 3D WebGL2
- **Velocity pacing & audio onset gates (`verify`):** Every `verify` run now compares the rendered 8-bin `velocity_profile` against the extracted reference pacing (`velocity_mae <= 0.35`, with `--mutate velocity` failing by collapsing motion into a static midpoint jump). Static clips with sub-`0.001` codec jitter normalize to zero instead of amplifying noise. Passing `--check-audio-sync` gates `audio_onset_lift >= 1.15` (motion energy peak near extracted audio onset frames over baseline mean delta, with `--mutate audio-sync` shifting frames off-beat). Scaffolds also expose `state.audioRms` and `state.audioOnset` inside `sampleState(tSec)`.
- **Scroll choreography (`--mode scroll`, `--scroll`):** `motion_capture.mjs --scroll` drives real `window.scrollTo` events across `[0, scrollMaxPx]` (capturing `page` viewport frames and triggering `window.onScrollProgress(p)` if present). Its default out-of-order determinism probe scrolls back mid-page after reaching bottom, catching broken one-shot (`maxProgress = Math.max(...)`) animations automatically.
- **3D Perspective WebGL2 scaffold (`scaffold --renderer webgl`):** Generates a zero-dependency WebGL2 perspective MVP pipeline (`mat4Perspective`, `mat4RotateY`, `uMvp`, `uNormalMat`, `gl_FrontFacing` two-sided lighting, `preserveDrawingBuffer: true`, depth test enabled) implementing the same `MotionSketch` / `window.film.frame(t)` contract, plus `mat4Ortho`, `mat4RotateX`, `setView(view, mode)`, `setParams`/`getParams`, and `inspect(t)` telemetry.

### 3D Diagnostic Inspection & Steering Sidecars (borrowed from `skap`)
- **Multi-view & shading-mode inspection (`motion-forge inspect`):** Renders orthographic `front`/`right`/`top` plus perspective `iso` views across `shaded`, `normals` (backface tinting), and `wire` modes into `inspect_sheet.jpg` + `inspect.json`, and deterministically fails on `nanVertices > 0`, zero/non-finite bounds, `pageerror`/`console.error`, or `--max-triangles` / `--max-draw-calls` budget breaches. Canvas 2D pages fail loud (exit `1`) when 3D views (`front`, `right`, `top`, `iso`) or modes (`normals`, `wire`) are requested.
- **Non-destructive `<stem>.params.json` & `<stem>.feedback.md` sidecars:** Placing `<stem>.params.json` beside `<stem>.html` (or passing `--params`) auto-applies `window.film.setParams()` overrides during `capture`, `verify`, `inspect`, and `loop`. Human notes pinned via `motion-forge feedback --add "..."` (closed with `--done <id>`) are injected into `brief.md` and exported via `MOTION_FORGE_FEEDBACK`, `MOTION_FORGE_PARAMS`, and `MOTION_FORGE_INSPECT_SHEET`, while `discover_editable_files` excludes `.params.json` and `.feedback.md` so workers cannot overwrite human steering files.
- **Loop 3D gate (`loop --inspect-3d`):** Enables multi-view `shaded,normals` capture (`--inspect-views`, `--inspect-mode`, `--inspect-t`) and mesh budget enforcement (`--max-triangles`, `--max-draw-calls`) on every iteration, saving `latest_inspect.jpg` alongside `latest_diff.jpg`.

### Closed-Loop Visual Refinement (`motion-forge loop`)
Model-agnostic deadline-bounded keep/revert loop via [`scripts/motion_loop.py`](../scripts/motion_loop.py):
- **Baseline wobble gate (`--wobble-runs`, `--wobble-tol`):** Evaluates the starting page multiple times before dispatching any worker and fails closed with `status="wobble_exceeded"` if non-determinism exceeds tolerance.
- **Private holdout frames (`--holdout-stride`):** Withholds every Kth interior frame from `worker_stage/trace.json`, `worker_stage/sheet.jpg`, `heroes/`, and `diff` images (while storing the real evaluation config in `.private_eval.json` `0600`), gating candidates on both visible and hidden frames so memorization on visible timestamps cannot clear PASS.
- **Copy-isolated staging & Pareto non-regression:** Each turn runs `--worker` (or `--step-up-worker` after `--step-up-after` consecutive rejects) in a copy-isolated `.motion-loop/candidate/` sandbox with `MOTION_FORGE_*` env vars (including `{tier}`) and `state.json` / `brief.md` / `ledger.jsonl` / dead-end `forbidden` history. Accepts edits only on FAIL->PASS transitions or strict score improvements with **zero Pareto metric regressions** past noise tolerance (`--allow-tradeoffs` disables Pareto rejection).
- **Resumable state (`--resume`) & `apiv-engine persist` composition:** Pass `--resume` with `-o <run_dir>` to continue from `best_snapshot/` and preserved `history`/`forbidden` across deadlines or budget extensions. When a visual build also needs isolated git branches/worktrees, `--control-mutation`, `--wait-cmd` rest/wake polling, or clean-room `--salvage-patch`, compose [`apiv-engine persist`](../../glitch-cat/kem-apiv-loop/SKILL.md):

```bash
apiv-engine persist \
  --verify "motion-forge verify stage/ --html out/mobius.html --check-loop --period-sec 12.0 --json" \
  --bench "python3 -c 'import json,sys; print(json.load(sys.stdin)[\"score\"])'" \
  --goal higher --worker "agent-cli --brief {brief}" --deadline 2h
```

### Fitting discipline for 3D references: APIV routing, fast-port-first, registration
Hard 3D fits (pose/geometry/shading against native frames) are multi-slice engineering jobs, not longer `loop` runs. `motion-forge loop` and `apiv-engine persist` iterate one worker on one page; when the job decomposes, route it through [`kem-apiv-loop`](../../glitch-cat/kem-apiv-loop/SKILL.md) instead of serial sweeps in the lead session.
- **Route gate:** APIV Lite (one session, serial, no subagents) only for a single-slice tweak. **Standard APIV** when ≥2 substantial parallel slices exist or search needs >~50 evaluations: `.apiv/<slug>.md` plan with `## Run shape` (Builder/Reviewer/Grader/Concurrency/Stop budget incl. per-seat token ceilings), Part 7 fresh-context plan review, `Clear`, fresh no-code lead, DAG ready-queue (`depends_on: []` default, refill on single-task completion), ordered merge train with `Verified-by:` commits. Never spawn slice workers for <50-line glue — re-slice via pinned interfaces or stay Lite.
- **Slice template (file-disjoint, pinned interfaces):** (1) *Pose/geometry fitter* — owns only `/tmp` fit scripts + emits a params JSON; reads `stage/frames/` + `stage/trace.json` read-only. (2) *Renderer features* — owns the page JS/HTML (e.g. depth-tested lines, new surfaces); consumes the `setParams` schema, never the fitter's files. (3) *Shading/light fit* — params-JSON overrides only, no code edits. Pinned interface = the `setParams` key set + stage layout, written into `## 2. Read first`; integration checkpoint = lead merges slices serially and runs the pre-written proof fan-out. `motion-forge loop --worker` remains the single-page refinement tool *inside* a slice, not a substitute for routing.
- **Fast-port-first (measured):** fit pose/geometry with the shipped fast port (`scripts/fit3d.py pose <stage>` — pure-Python/PIL silhouette renderer + mask-mismatch objective over sampled frames, loop-safe rate quantization built in, ~0.02s/eval measured) and reserve Chromium `verify` (~18s/eval, 89-frame capture + measure) as the gate. Session evidence (kem-observe read-back): the Mobius v3 turn burned 2923s of shell on ~100 Chromium sweep evals (~30 min in sweep batches of 242–455s); the v4 pose fit in a Python/PIL port took 40s total for the same job class and produced a better optimum (raw IoU 0.8478 → 0.8824). State the expected eval count × per-eval cost in Align's stop budget; if the math says Chromium search, the route is wrong.
- **Registration before sweeping:** measure the mask misregistration field (best translation per sampled frame, render vs reference; shipped as `scripts/fit3d.py shifts <stage> --rendered <cap>/rendered`) *before* parameter sweeps — a time-varying centroid error masquerades as pose error and poisons every downstream fit. Encode the correction in the renderer as loop-safe Fourier bob (period harmonics 1 and 6 of `periodSec` in `sampleState`), and **re-register after any pose change** (the correction is pose-relative). Measured on Mobius: residual shift 22px → ≤3px, raw IoU 0.8008 → 0.8478, before any pose work.
- **Loop-safe rate quantization:** unconstrained fitted yaw/roll rates almost never close the loop. Quantize to commensurate harmonics of `periodSec` (yaw Δ = 2πk, roll Δ = mπ — π because a rectangular section is invariant under half-turn) *before* baking defaults, and refit the remaining params under the constraint. Measured cost on Mobius: <1% silhouette mismatch vs the unconstrained fit, with `loop_seam_mae = 0.0` preserved. A fitted rate that resists quantization is telling you the assumed `periodSec` is wrong — reopen Align instead of shipping a seam break.
- **Overlap rule for self-overlapping forms:** painter's-algorithm fills + lines-after-fills bleed far-surface lines through front faces at overlaps. Lines on self-overlapping 3D forms (ribbons, tori, knots) must be depth-tested against a per-pixel quad depth buffer (rasterize quad vertex depth barycentrically; draw each line segment only where its interpolated depth passes within tolerance). Rejected on measurement: interleaving fills+lines in one depth-sorted pass (lines go dashed — quad-average vs segment depth disagree on the same surface) and coarse depth-grid culling (false-culls legit segments into a wireframe look, palette_err 10 → 22).
- **Fix-pipeline audit (`skill_fix.py`, `kem-skill-fix` skill):** this SKILL.md audits 5/6 tiers green (1B tags, 1A kem-observe trace, 2B own-gates, 3B prune, 3A hooks); 2A fresh-judge remains an honest gap — no `verify-app` stage ledger is wired for design-pack, so no stage is marked fresh-checked. Re-run: `python3 glitch-cat/kem-skill-fix/scripts/skill_fix.py audit multimodal/design-pack/SKILL.md --strict-tiers` (exits 1 while 2A gaps).
- **Holdouts & cost accounting:** fitting objectives (fast-port mismatch, sweep pixel_mae) must exclude the held-out frames named in the plan; the integration checkpoint reports held-out IoU/pixel separately. Log per-seat cost (lead/builder/reviewer tokens + wall-clock) per checkpoint by reading back recorded session ids via `kem-observe last --since <dispatched-timestamp> --json` (never query-anchored; `trace: unconfigured` falls back to reported counts) — a breached stop budget is a red checkpoint, not a footnote.

```bash
# Integration proof (pre-write verbatim in plan ## 6. Proof; lead runs on the merged tree)
motion-forge verify stage/ --html out/scene.html --require-pixels --check-loop --period-sec 12.0 --sheet diff.jpg --json
motion-forge capture out/scene.html --fps 30 --frames 89 --width 420 --height 420 --selector '#stage' -o cap/ --json
kem-observe last --since <dispatch-timestamp-iso> --json   # per-seat cost read-back, matched by sessionId
```

### Multi-stage inspection, determinism & silhouette diff
- **Inspection triad (`extract`):** `sheet.jpg` gives the whole motion arc in one compact grid; `heroes/` (`01_start_...` through `end` covering start, min/max aspect, peak `delta_mae` motion, and end) preserves full native resolution for bevels, shading, and line-weight detail without token blur; `zooms/` crops each hero to its measured bbox (+15% margin, enlarged to at least 480px wide, collected in `zoom_sheet.jpg`) so subject detail stays legible when the subject is small in frame; and `bbox_sheet.jpg` draws the measured boxes on the contact tiles (`red=bbox`, `cyan=hole_bbox`, `yellow=centre cross`) so measurement errors are visible at a glance instead of hidden in `trace.json` numbers. Caveat the overlay exposes: `hole_bbox` is the enclosed-background extent and can overreach where shaded inner walls classify as background — trust the red bbox first.
- **Holdout discipline for the triad (`loop`):** in a redacted worker stage, zooms and both sheets are rebuilt from visible frames only (same helper functions on the visible subset); when no raw frames exist they are omitted rather than copied, so held-out frames cannot leak through a zoom or an overlay.
- **Out-of-order determinism (`verify` / `capture --check-determinism`):** Re-seeks a mid-clip frame (`f_det_probe.png`) after sequential playback and fails if `determinism_mae > 0.005`, catching hidden stateful bugs (`angle += dt`, unseeded PRNG) that sequential forward rendering hides.
- **Red/cyan silhouette sheet (`--sheet`):** Compares clean binary silhouette masks rather than noisy compressed RGB pixels — **Gray** (`#60626c`) marks overlapping shape even when surface shading differs, **Red** (`#eb4040`) shows reference geometry your JS missed, and **Cyan** (`#38d2eb`) shows extra JS geometry.

## Worked example: Mobius disk (`examples/mobius_dg2k/`)

See [`examples/mobius_dg2k/README.md`](../examples/mobius_dg2k/README.md):
- Input window: native 30 fps `111.97s–114.97s` (`89` frames, cropped `840x840`) from Kem's `Dg2kHl_Ntic` reel (`THIRD GO` steady disk only).
- Measured harmonics & fitted pose: `trace.json` autocorrelation isolates an exact **60-frame (`2.00s`, `r = 0.999`)** centroid period; per-frame silhouette fitting (see Fitting discipline above) distilled the motion to yaw **−2π/12 rad/s** + roll **3π/12 rad/s** + pitch ≈0.04 over a near-orthographic thick strip (`camDist ≈ 10.2`, `halfD ≈ 0.088`), quantized loop-safe at the **`12.00s`** period.
- Output: zero-dependency procedural 3D Canvas 2D renderer ([`mobius.js`](../examples/mobius_dg2k/mobius.js), [`mobius.html`](../examples/mobius_dg2k/mobius.html)) passing `verify` (`aspect_mae = 0.0300`, `silhouette_iou = 0.7956` trace-only, `palette_err = 9`, `velocity_mae = 0.1060`, `loop_seam_mae = 0.0`, `determinism_mae = 0.0`). The shipped stage has no raw `frames/`, so `pixel_mae` is `null` in trace-synthetic mode; `verify --require-pixels` fails loud in exactly that case instead of letting a silhouette-only pass stand in for visual fidelity. The same renderer fitted against a local stage with the 89 native frames registered scores `silhouette_iou = 0.8824`, `pixel_mae = 0.0848`, `center_err = 0.0127` in raw-frames mode (v4 ribbon + depth-tested uv line field + fitted yaw/roll pose + Fourier centroid-bob correction from mask registration; see the example README for both readings and remaining gaps).
