# output-meter (local reference)

Advisory output-quality meter. Catalogued skill doc: `SKILL.md`. Provenance:
`SOURCES.md`.

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

```
output-meter/
├── output_meter.py              # scoring + loop state (stdlib only)
├── SKILL.md
├── SOURCES.md
├── README.md
├── opencode-plugin/
│   └── output-meter.js          # OpenCode V2: session.idle + context hook
└── tests/
    └── test_meter.py            # done gate (13 tests)
```

## Contract

- Scores **specific filler invariants**, never raw length. Each pattern in
  `INVARIANTS` is a named regex; `score = sum(hits)`. `words` and `sentences`
  are metadata only.
- `session.idle` writes a per-session score; the next `context` hook injects
  the previous reply's violations.
- **Marker file required, default off**: `.output-meter-enabled` in the project
  root. `OUTPUT_METER=0` is a hard kill switch; `OUTPUT_METER_MARKER` renames
  the marker.
- **Creative writing excluded**: path segments (novel, story, draft, marketing,
  ...) or a `.output-meter-creative` marker in the root.
- **Control probe**: seeded slop scores > 0, clean reply scores 0. A probe that
  cannot fail is not a gate, so `output_meter.py probe` exits 1 when it does.

## Quick check

```bash
python3 glitch-cat/output-meter/tests/test_meter.py   # exit 0 = done gate
python3 glitch-cat/output-meter/output_meter.py probe # {"pass": true, ...}
```

## Integration note

The plugin file is the source of truth; enable it in the OpenCode config to
activate the loop.
