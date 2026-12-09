# design-pack — Turn a look into a reusable pack an agent can read before it designs anything

Turn a look into a reusable pack an agent can read before it designs anything: references, a style sheet split into idea/look/feel, components drawn in every state, blocks, and one page with the code. Ships two isolated looks configured via look.json: `glitch-console` (dark terminal, 16x10 pixel sprites, Fantasque Mono, 30 fps stepped motion) and `material3-expressive` (Baseline Violet #6750a4, Light + Dark tonal surface elevation, 15-step type scale, 6 spring curves, zero-dependency `motion.js` engine for shape-morphing loaders, wavy progress, and pointer ripples).

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/check_components.py`
- `scripts/check_runner.mjs`
- `scripts/design_pack.py`
- `scripts/sprite_forge.py`

## Layout

```
design-pack/
├── README.md
├── looks/
│   ├── glitch-console/
│   ├── material3-expressive/
│   └── pi-console/
├── references/
│   ├── handoff-glitch-console.md
│   └── method.md
├── scripts/
│   ├── check_components.py
│   ├── check_runner.mjs
│   ├── design_pack.py
│   └── sprite_forge.py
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
