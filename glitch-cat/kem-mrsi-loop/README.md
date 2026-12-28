# Kem MRSI Loop (`kem-mrsi-loop`)

Skill contract: [SKILL.md](./SKILL.md).

Performance sibling to [`kem-apiv-loop`](../kem-apiv-loop/README.md): **Measure → Rank → Split → Improve** using one Python 3.10+ stdlib CLI (`scripts/mrsi.py`) with zero external dependencies, no daemon, and no custom viewer.

## Layout

```text
kem-mrsi-loop/
├── SKILL.md           # MRSI procedure, D/P/H step map, CLI contract, recovery table
├── README.md          # this front door
├── SOURCES.md         # reel DhdMSgPtvgn + stitched vault provenance
├── scripts/
│   └── mrsi.py        # stdlib CLI: measure, ingest, rank, gate (LOCK_EX, JSONL ledger)
└── tests/
    └── test_mrsi.py   # unit + real-command timing, lock, wobble, ingest, and gate tests
```

## Quick start

```bash
python3 glitch-cat/kem-mrsi-loop/scripts/mrsi.py measure \
  --ledger .mrsi/repo.jsonl --step context-check --repeat 3 \
  --target-factor 10 \
  --check "python3 context_check.py --json" \
  -- python3 context_check.py --json

python3 glitch-cat/kem-mrsi-loop/scripts/mrsi.py rank --ledger .mrsi/repo.jsonl

kem-observe --json sessions | python3 glitch-cat/kem-mrsi-loop/scripts/mrsi.py ingest \
  --ledger .mrsi/agent.jsonl --from -

python3 glitch-cat/kem-mrsi-loop/scripts/mrsi.py gate \
  --ledger .mrsi/repo.jsonl --step context-check --min-gain-pct 5 --repeat 3 \
  --check "python3 context_check.py --json" \
  -- python3 context_check.py --json
```

Run tests:

```bash
python3 -m unittest glitch-cat/kem-mrsi-loop/tests/test_mrsi.py
```
