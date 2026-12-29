# design-pack — Turn a look into a reusable pack an agent can read before it designs anything

Turn a look into a reusable pack an agent can read before it designs anything: references, a style sheet split into idea/look/feel, components drawn in every state, blocks, and one page with the code. Ships three isolated looks configured via look.json: `glitch-console` (dark terminal, 16x10 pixel sprites, Fantasque Mono, 30 fps stepped motion), `material3-expressive` (Baseline Violet #6750a4, Light + Dark tonal surface elevation, 15-step type scale, 6 spring curves, zero-dependency `motion.js` engine for shape-morphing loaders, wavy progress, and pointer ripples), and `pi-console` (dark, mono, TUI-first Pi console: 86% ink, exact character grid, functional ANSI colour, stepped motion).

`references/taste-extraction.md` is the extraction and refinement contract: measure one real source, admit a token or rule only on observation + basis + consequence, write a 3–6 numeric one-line `Feels / Rules / Swaps / Avoid` header, and refine by versioned comparison with a binding `decisions.md`. `SKILL.md` adds a smallest-useful-context read ladder and states the report contract.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/check_components.py`
- `scripts/check_runner.mjs`
- `scripts/design_pack.py`
- `scripts/motion_capture.mjs`
- `scripts/motion_forge.py`

> Full pre-Cut-C tooling (`motion_loop.py`, `fit3d.py`, `sprite_forge.py`, and extended `motion_forge.py`) is archived at git tag `archive/design-pack-full-2026-12-29`.

## Layout

```
design-pack/
├── README.md
├── examples/
│   └── mobius_dg2k/
├── looks/
│   ├── glitch-console/
│   ├── material3-expressive/
│   └── pi-console/
├── references/
│   ├── handoff-glitch-console.md
│   ├── method.md
│   ├── taste-extraction.md
│   └── video-to-js.md
├── scripts/
│   ├── browser_launch.mjs
│   ├── check_components.py
│   ├── check_runner.mjs
│   ├── design_pack.py
│   ├── motion_capture.mjs
│   └── motion_forge.py
├── tests/
│   ├── fail_control.html
│   ├── fail_control_m3.html
│   ├── fail_control_pi.html
│   └── test_gates.py
└── SKILL.md
```

## Related

- Domain: [multimodal](../../README.md)
- Repo root: [README.md](../../README.md)
