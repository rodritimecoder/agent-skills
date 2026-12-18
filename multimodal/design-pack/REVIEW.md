Verdict: pass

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
- `apiv-engine persist --help` — exit 0; `--verify`, `--wait-cmd`, `--salvage-patch` present (SKILL.md:458 not invented).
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
