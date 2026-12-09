# tailscale-ops — checking whether a remote tailnet node is online, inspecting or applying this workstation's tailnet surface

Checking whether a remote tailnet node is online, inspecting or applying this workstation's tailnet surface, or copying artifacts between devices over Tailscale. Runtime Tailscale network operations for discovering online homelab/desktop nodes, reconciling the declared tailnet surface (root page plus explicitly served UIs), and transferring artifacts across devices (tailscale file cp).

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/ts_ops.sh`

## Layout

```
tailscale-ops/
├── README.md
├── scripts/
│   └── ts_ops.sh
└── SKILL.md
```

## Related

- Domain: [hardware](../../README.md)
- Repo root: [README.md](../../README.md)
