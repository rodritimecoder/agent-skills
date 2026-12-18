# apiv-loop — a multi-step feature, port, or refactor needs the Align -> Plan -> Implement -> Verify loop

A multi-step feature, port, or refactor needs the Align -> Plan -> Implement -> Verify loop: one loop, one gitignored plan file, run in one session by default and escalated only when a limit is hit (fresh lead after Clear, parallel isolated slices, enumeration). It clarifies intent and runtime contracts until restated in the model's own words, validates early against the real entry point, and proves critical invariants with risk-weighted mutations. Trivial one-file edits and quick questions skip the loop (Direct path).

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Start by copying [`assets/plan-template.md`](./assets/plan-template.md) to `.apiv/<slug>.md` (gitignored) and running Align in that file. The optional accelerator is validation-only (`dag`/`chunk`/`pack`/`verify`/`run --dry-run`); dispatch is the host primitive:

```bash
python3 scripts/apiv_engine.py dag .apiv/<slug>.md
python3 scripts/apiv_engine.py run .apiv/<slug>.md --dry-run --json
```

Entry points:
- `scripts/apiv_engine.py` (symlinked as `apiv-engine`)
- `scripts/apiv_plan.py`
- `scripts/apiv_verify.py`

## Layout

```
apiv-loop/
├── README.md
├── assets/
│   └── plan-template.md
├── references/
│   ├── align-and-plan.md
│   ├── ambition.md
│   ├── chunking.md
│   └── run-and-verify.md
├── scripts/
│   ├── apiv_engine.py
│   ├── apiv_plan.py
│   └── apiv_verify.py
├── tests/
│   ├── test_apiv_engine.py
│   ├── test_fastpath_controls.py
│   └── test_speed_contract.py
├── SKILL.md
└── SOURCES.md
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
