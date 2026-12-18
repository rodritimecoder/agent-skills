# academic-pipeline-v2 — building or debugging the text-first university notes pipeline end to end

Building or debugging the text-first university notes pipeline end to end: ingest Canvas + Zoom (canvas-cli, zoom-recorder, markitdown-cli), sift with parallel classifiers (subagent-spaces fan-out), structure into OKF v0.2 / ICM folders, then render three HTML targets — graph.html constellation, anki.html review hub, cornell.html print-ready sheet — with a micro-gate and a step_NN.json ledger at each of the 5 stages. Runner `python3 scripts/run_pipeline.py`; gates in scripts/gates.py.

> **Status: DRAFT — implemented, not yet proven on a real course.** Do not route live work here until one real course passes all five gates and `status` flips to `live` in `SKILL.md`; v1 `academic-icm` retired 2026-12-10.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/gates.py`
- `scripts/render_anki.py`
- `scripts/render_cornell.py`
- `scripts/render_graph.py`
- `scripts/run_pipeline.py`
- `scripts/stage1_canvas.py`
- `scripts/stage1_zoom.py`
- `scripts/stage2_sift.py`
- `scripts/stage3_structure.py`
- `scripts/write_context.py`

## Layout

```
academic-pipeline-v2/
├── README.md
├── _templates/
│   ├── AGENTS.md
│   ├── CONTEXT.md
│   └── stage-CONTEXT.md
├── assets/
│   └── v1/
├── contracts/
│   ├── meta.schema.json
│   ├── sift_report.schema.json
│   └── step.schema.json
├── modules/
│   ├── adapters.py
│   ├── anki_cards.py
│   └── stage_contracts.py
├── references/
│   └── architecture.md
├── scripts/ (10 entries)
├── tests/ (11 entries)
├── AUDIT-2026-10-25.md
├── DE-RISK.md
└── SKILL.md
```

## Related

- Domain: [academic](../../README.md)
- Repo root: [README.md](../../README.md)
