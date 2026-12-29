# REVIEW — design-pack Cut C simplification (6-step loop only)

**Verdict: pass (all static + Chromium gates green)** — archived the pre-Cut-C tooling at git tag `archive/design-pack-full-2026-12-29` (`c4ea56d4`, pushed to `origin`), dropped `sprite_forge.py` (1,009L), `fit3d.py` (337L), and `motion_loop.py` (937L), and replaced `motion_forge.py` (`2,944L → 707L`) + `motion_capture.mjs` (`398L → 195L`) with the minimal 3-command loop (`extract`, `capture`, `verify`). Total scripts dropped **7,393L → 2,670L (−4,723L, −63.9%)**; original baseline was **8,262L (−67.7% overall)**. Static look packs (`design_pack.py`, `check_components.py`, `check_runner.mjs`, `browser_launch.mjs`) are untouched.

## Evidence run (command — outcome)

- `git tag -a archive/design-pack-full-2026-12-29 c4ea56d4 && git push origin archive/design-pack-full-2026-12-29` — exit 0 (remote archive verified).
- `python3 -m py_compile multimodal/design-pack/scripts/*.py && node --check multimodal/design-pack/scripts/*.mjs` — exit 0.
- `python3 -m unittest discover -s multimodal/design-pack/tests -v` — exit 0, **25 pass / 0 fail / 0 skip** in `72.886s` (down from `264.24s`). Covers all static/look/M3/pi-console gates, `extract`→`capture --mp4`→`verify --check-loop --require-pixels --sheet --video`, shipped Mobius example (`trace-synthetic` pass, `--require-pixels` exit 1), all 4 `--mutate` controls (`phase`, `palette`, `seam`, `determinism`), and stateful JS failing `determinism_mae`.
- `python3 glitch-cat/kem-mode/scripts/tag_steps.py check multimodal/design-pack/SKILL.md` — exit 0 (`10` steps tagged).
- `python3 orchestration/readme-check/readme_check.py --config readme-check.json` — exit 0 (`69 readmes, 42 skills, 6 domains`).
- `python3 context_check.py --json` — exit 0 (`PASS=5 FAIL=0 INFO=2`).
- `python3 glitch-cat/kem-no-comments/scripts/comment_census.py gate . --baseline .kem-no-comments-baseline.json` — exit 0 (`2246 <= 2347`).

## Findings

Blocking findings: none. Fixed during test run: `motion_forge.py` now reads `trace.get("series") or trace.get("frames") or []` so shipped `examples/mobius_dg2k/trace.json` verifies cleanly in `trace-synthetic` mode. Removed `sprite-forge` from `cli-manifest.json` and unlinked `~/.local/bin/sprite-forge`.

principle: measure-then-claim — changed: measured exact before/after script counts (`7,393L → 2,670L`) and re-ran all 25 unit tests + repo gates after Cut C
principle: gates-can-fail — changed: `--require-pixels`, stateful JS determinism probe, and all 4 `--mutate` controls (`phase`, `palette`, `seam`, `determinism`) verified to exit 1

---

# Prior review — design-pack Chrome wiring & Tier A slimming

**Verdict: pass (all static + Chromium gates green)** — wired `agent-browser`'s Chrome for Testing 159 portably via `scripts/browser_launch.mjs` (no hardcoded nvm path), returned HTTP `204` for `/favicon.ico` in `_QuietHandler`, fixed the missing `import tempfile` bug in `motion_loop.py`, and slimmed `scripts/` from **8,262L → 7,393L (−869L, −10.5%)** with zero behavior changes.

## Evidence run (command — outcome)

- `python3 -m py_compile multimodal/design-pack/scripts/*.py && node --check multimodal/design-pack/scripts/*.mjs` — exit 0.
- `python3 -m unittest discover -s multimodal/design-pack/tests -v` — exit 0, **37 pass / 0 fail / 0 skip** in `264.24s` (baseline #8: `24/13/0` in `81.86s`, all 13 failures were `/favicon.ico` 404).
- `python3 multimodal/design-pack/scripts/design_pack.py verify multimodal/design-pack/looks/{glitch-console,material3-expressive,pi-console} --json` — exit 0 ×3 (`exact_match=True` vs baseline); 3 `fail_control*.html` controls — exit 1 ×3 (`fail=10, 11, 1`).
- `python3 multimodal/design-pack/scripts/design_pack.py check multimodal/design-pack/looks/{glitch-console,material3-expressive,pi-console} --json` — exit 0 ×3 (`0` issues across all 7/4/6 targets; `8.13s`/`7.88s`/`6.83s`); 3 `fail_control*.html` controls — exit 1 ×3 (`62`, `93`, `14` issues).
- `python3 orchestration/readme-check/readme_check.py --config readme-check.json` — exit 0 (`69 readmes, 42 skills, 6 domains`).
- `python3 context_check.py --json` — exit 0 (`PASS=5 FAIL=0 INFO=2`).
- `python3 glitch-cat/kem-no-comments/scripts/comment_census.py census multimodal/design-pack/scripts` — `12` comment lines (down from `23`).

## Findings

Blocking findings: none. Fixed: latent `NameError` in `motion_loop.py` (`import tempfile`), `/favicon.ico` HTTP 404 in `_QuietHandler` (`check_components.py`, `motion_forge.py`), hardcoded `/home/rodri/.nvm/.../playwright` path in `motion_capture.mjs`/`check_runner.mjs`, duplicate `NEUTRAL_CHECK_CONFIG` in `check_components.py`, dead locals `tops`/`total` in `sprite_forge.py`, 32× `chr(35)` escape artifacts, and internal duplication across `motion_forge.py` (`-318L`), `motion_loop.py` (`-279L`), `check_runner.mjs` (`-167L`), `motion_capture.mjs` (`-73L`), `sprite_forge.py` (`-66L`), `check_components.py` (`-55L`). `SKILL.md` and `README.md` updated for `browser_launch.mjs` (`fit3d.py` added to `README.md` Layout, `fail_control_pi.html` added to `SKILL.md` Layout).

principle: measure-then-claim — changed: captured full frozen baseline before slimming and re-verified all 37 tests, 3 looks, and 3 negative controls after merging
principle: gates-can-fail — changed: all 3 `verify` and all 3 `check` negative controls still exit 1 with real issue counts unchanged

---

# Prior review — design-pack drift & nits cleanup

**Verdict: pass (static gates); browser gates not run** — removed the scrubbed `apiv-engine persist` composition (`01073315`, root `REVIEW.md:84`), closed all 7 recorded nits, and repaired 2 broken relative links to `kem-apiv-loop` in `references/video-to-js.md`.

## Evidence run (command — outcome)

- `python3 glitch-cat/kem-mode/scripts/tag_steps.py check multimodal/design-pack/SKILL.md` — exit 0, 10 steps tagged; mutated copy with one `[D]` tag stripped — exit 1 (`in-scope step has no [D]/[P]/[H] tag`).
- `python3 scripts/design_pack.py verify looks/{glitch-console,material3-expressive,pi-console} --json` — exit 0 for all 3 looks; `verify --look {glitch-console,material3-expressive,pi-console} tests/fail_control{,_m3,_pi}.html --json` — exit 1 for all 3 negative controls.
- Relative-link sweep over all 51 markdown links in `multimodal/design-pack` — `BROKEN=0` (pre-fix: 2 broken `../../glitch-cat/kem-apiv-loop/SKILL.md` links, now `../../../glitch-cat/...`).
- `python3 orchestration/readme-check/readme_check.py` — exit 0 (`69 readmes, 42 skills, 6 domains`).
- `python3 context_check.py --json` — exit 0 (`PASS=5 FAIL=0 INFO=2`).
- `python3 glitch-cat/kem-no-comments/scripts/comment_census.py gate . --baseline .kem-no-comments-baseline.json` — exit 0 (`2259 <= 2347`).
- `grep -r "apiv-engine" multimodal/design-pack` — 0 matches.
- `python3 -m unittest discover -s tests -q` — 22 pass, 5 skip, **10 fail** on missing Playwright browser (`chromium_headless_shell-1248` not installed); `python3 scripts/design_pack.py check looks/glitch-console --json` — exit 3 (missing runtime). Pre-existing environment gap, unchanged by this edit.

## Findings

Blocking findings: none. Closed: the compatibility line now states the Node + Playwright requirement and exit 3; the Layout tree lists `check_runner.mjs`, `fit3d.py`, `handoff-glitch-console.md`, and places `ghostty.md` under `pi-console/profiles/`; `--font-mono` is described as a `font-family` name list with no `local()`/`@font-face`; the cost claim quotes the measured 0.02s vs 18s per eval (2923s vs 40s total); `idleProgram(seed)` is described accurately against `sprites.js`; the step map no longer cites the non-executable `motion_loop.py` library as a standalone gate; the `~/.local/bin` wrapper install note is explicit.

Not tested: `design-pack check`, `motion-forge verify`/`capture`/`inspect`, and the 10 Playwright-dependent unit tests — no Chromium binary under `~/.cache/ms-playwright`; run `npx playwright install` to close that gap.

principle: cite-what-you-claim — changed: fixed compatibility, cost, font-resolution, hold-sequence, and layout-tree claims against the actual code
principle: gates-can-fail — changed: kept the 3 look verifiers and 3 negative controls passing/failing as designed, plus a mutated tag_steps control

---

Verdict: pass

Line numbers in the evidence below refer to the tree state at that review.

## Evidence run (command — outcome)

- `python3 /home/rodri/src/my-agent-skills/glitch-cat/kem-mode/scripts/tag_steps.py check .../design-pack/SKILL.md` — exit 0, "tag_steps: OK — 8 step(s) tagged".
- `python3 scripts/fit3d.py --help` (from design-pack dir) — exit 0; subcommands `shifts`, `pose`.
- `python3 scripts/design_pack.py --help` — exit 0; subcommands `verify, check, look, tokens, sprite`; exit codes 0/1/2/3 documented.
- `python3 scripts/motion_forge.py --help` — exit 0; subcommands `extract, scaffold, capture, inspect, feedback, verify, loop`.
- `python3 scripts/motion_forge.py {verify,extract,scaffold,inspect,feedback,capture,loop} --help` — all exit 0; every flag named at SKILL.md:446-455 present (`--check-loop`, `--period-sec`, `--check-audio-sync`, `--scroll`, `--sheet`, `--mutate {…,velocity,…}`, `--require-pixels`, `--add`, `--worker`, `--step-up-worker`, `--inspect-3d`, `--deadline`, `--resume`, `--max-iters`, `--wobble-runs`, `--holdout-stride`, `--allow-tradeoffs`, `--views`, `--mode`, `--max-triangles`, `--renderer {canvas2d,webgl}`, `--mode {keyframe,parametric,scroll}`).
- `python3 scripts/sprite_forge.py {crop,grid,map,verify,motion,motion-verify,particles,particles-verify} --help` — all exit 0; flags named at SKILL.md:384-388,409-410 present (`--at`, `--rect`, `--map`, `--name`, `--mutate`, `--from`, `--to`).
- `python3 scripts/design_pack.py {verify,check,look,tokens,sprite} --help`, `python3 scripts/fit3d.py {pose,shifts} --help`, `python3 scripts/check_components.py --help` — all exit 0; flags named in SKILL.md present (`--look`, `--json`, `--viewports`, `--allow-controls`).
- `node scripts/motion_capture.mjs --help` / `node scripts/check_runner.mjs --help` — exit 0; `window.film.frame(t)` / `window.seek(t)` / `--scroll` as claimed at SKILL.md:42,82.
- Path-existence sweep (python) over every path cited in SKILL.md Layout/links — all OK, incl. all 8 bundled scripts (SKILL.md:39-46), 3 looks with `look.json`/`tokens.css`/`pack.html`, `references/method.md`, `references/video-to-js.md`, `examples/mobius_dg2k/`, `tests/fail_control*.html`, `looks/pi-console/profiles/ghostty.md`, `../../glitch-cat/apiv-loop/SKILL.md`.
- `python3 scripts/design_pack.py verify looks/{glitch-console,material3-expressive,pi-console}` — PASS exit 0 for each shipped look.
- `python3 scripts/design_pack.py verify tests/fail_control{,_m3,_pi}.html` (with `--look` where required) — FAIL exit 1 for each negative control.
- `python3 scripts/design_pack.py verify looks/glitch-console/pack.html looks/material3-expressive/pack.html` — exit 2 "paths span multiple looks" (SKILL.md:113).
- `design-pack look`, `design-pack tokens glitch-console|material3-expressive|pi-console`, `design-pack sprite conductor` — exit 0; `design-pack sprite conductor --look material3-expressive|pi-console` — exit 2 (SKILL.md:102,333).
- `which design-pack sprite-forge motion-forge` + bare `design-pack look`, `motion-forge --help`, `sprite-forge --help` — wrappers resolve on this host, exit 0, output matches `python3 scripts/…` runs.
- `node -e` probe of `looks/material3-expressive/motion.js` — SPRINGS=6, SHAPE_NAMES=7, `sampleLinearCss` stops=17 (SKILL.md:234-236).
- `python3 scripts/motion_loop.py --help` — exit 0, no output (library, no CLI); `./scripts/motion_loop.py --help` — exit 126 permission denied (file mode 0644, all other scripts executable).

## Findings

Blocking findings: none.

- SKILL.md:25-32 — [D]/[P]/[H] assignments are substantively correct, not merely present: [P] collect/annotate (l.25), fill sheet (l.27), write `frame(t)` JS (l.31) are judgment/authoring steps with no script; [H] choose candidate + tag rejects (l.26) is a human taste gate (cf. l.327 human sign-off after gates); [D] verify/check/extract/gate (ll.28-30,32) name resolving scripts whose deterministic PASS/FAIL behaviour was reproduced above. Checker also passes (8 steps).
- SKILL.md:45,460 — load-bearing fit3d claim holds: `scripts/fit3d.py` exists with `pose`/`shifts` subcommands; SKILL keeps Chromium `verify` as the gate, consistent with `scripts/motion_forge.py` (headless-Chromium/Playwright capture). No invented CLI flags or files found in SKILL.md:384-410,446-458.
- SKILL.md:97-108 — look-policy table matches all three `look.json` files exactly (viewports, floors 10/11/12px, contrasts 3.0/4.5/4.5, `fallback_bg`, forbidden/clip/group/shortcut selectors, motion modes and token prefixes, `sprites.enabled`).
- SKILL.md:32 [nit] — gate step cites `scripts/motion_loop.py`, which is a non-executable library module (see evidence: direct execution exit 126, `--help` silent); SKILL.md:44 correctly calls it a library imported by `motion_forge.py`, so a reader who runs it standalone gets nothing. Mitigated by l.44; entry point `motion-forge verify`/`loop` works.
- SKILL.md:119-133,384-388,446-455 [nit] — examples use bare `design-pack`/`sprite-forge`/`motion-forge` with no PATH/install note or `python3 scripts/…` fallback stated (SKILL.md:36 only says run `<command> --help`). On this host the wrappers exist and match the scripts, so execution as written works here; the assumption is unstated for a fresh checkout.
- SKILL.md:80-85 [nit] — Layout tree omits `scripts/check_runner.mjs` and `scripts/fit3d.py` (both listed at SKILL.md:40,45 and present on disk); SKILL.md:87-88 likewise omits `references/handoff-glitch-console.md` and SKILL.md:77 places the Ghostty profile under pi-console `references/` whereas it lives at `looks/pi-console/profiles/ghostty.md` (correctly cited at SKILL.md:268).
- SKILL.md:469-470 [nit] — "`--font-mono` resolves through `local()`" misdescribes the mechanism: `looks/glitch-console/tokens.css:46` is a font-family name list with no `local()`/`@font-face` anywhere in the look. The load-bearing point (no webfonts shipped, system-font fallback) holds.
- SKILL.md:460 [nit] — "~50× per-eval cost difference" does not match the cited evidence at `references/video-to-js.md:102` (~0.02s vs ~18s per eval; 2923s vs 40s totals ≈73×). Direction and advice (fast port first, Chromium gate) are correct; only the multiplier is off.
- SKILL.md:362-363 [nit] — "`PROGRAMS.idle` picks from [HOLDS] with a seeded hash" is loose: the numbers match `HOLDS` at `looks/glitch-console/sprites.js:112`, but `idleProgram` (sprites.js:114-139) uses fixed seed-derived holds including a 1320ms rest not in `HOLDS`.
- SKILL.md:4 [nit] — compatibility line understates the Chromium/Playwright dependency ("only if you want runtime checks"): `design-pack check` and `motion-forge verify` (SKILL.md:18-21,45,449) require it and exit 3 without it.
