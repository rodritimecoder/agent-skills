# parallel-test-lane — a regression suite is too slow to run sequentially

A regression suite is too slow to run sequentially — partition tests into isolated sequential vs independent parallel worker lanes, buffer output cleanly, and aggregate pass/fail reporting. AI blast radius containment and parallel test runner.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/mutate.py`
- `scripts/test_lane.py`
- `parallel_test_lane.py`

## Layout

```
parallel-test-lane/
├── README.md
├── scripts/
│   ├── mutate.py
│   └── test_lane.py
├── tests/
│   └── test_mutate.py
├── SKILL.md
└── parallel_test_lane.py
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
