---
name: agent-desktop
description: "Desktop app control via the OS accessibility tree (AT-SPI2 on Linux): snapshot JSON with @ref handles, semantic click/type, fresh-snapshot verification, headless by default. Use for native Ubuntu/GNOME apps; use agent-browser for web content."
compatibility: "External upstream binary `agent-desktop` v1.4.1 (Vercel Labs, Rust, Apache-2.0) on PATH; needs a graphical session with `at-spi2-core` (Ubuntu 24.04+). GNOME Wayland supports semantic ref actions headless; physical gestures, window control, GTK4 bounds and overlays are limited. Full platform detail: `agent-desktop skills get platform`."
allowed-tools: "Bash(agent-desktop:*) Bash(python3:*) Read Write"
---

# Agent Desktop Protocol (`agent-desktop`)

> Desktop hands and eyes through the accessibility tree — not screenshots or pixels.
> Thin house contract over the upstream Rust binary; platform detail is version-matched upstream.

**Status: active.** External binary pinned at v1.4.1 (`npm i -g agent-desktop@1.4.1` or the
release archive). Upstream: https://github.com/vercel-labs/agent-desktop. Not vendored: do not
fork or copy source into this repo; pin a release or a separate fork only when an upstream gap is
proven (see §5).

## Step map (D/P/H)

- [D] Check session + accessibility bus — `scripts/agent_desktop.py status`
- [D] Pick app/window — `scripts/agent_desktop.py list-apps`, `scripts/agent_desktop.py list-windows --app <name>`
- [P] Read tree; pick one ref — `agent-desktop snapshot --app <name> -i --compact`
- [D] Act on the ref — `scripts/agent_desktop.py click @ref` / `type` / `set-value` / `press` …
- [D] Verify with a fresh snapshot/get — `scripts/agent_desktop.py snapshot` / `get`
- [H] Escalate on auth/modal/irreversible step or any `--headed` need

## Available scripts

- `scripts/agent_desktop.py` — transparent wrapper over the upstream binary (step-tag anchor; no extra behaviour).
- `scripts/smoke.py` — live control probe: launches gnome-calculator, computes 7+5 via refs,
  asserts value 12, then runs a mutated input (7+6) that must not read 12. Needs a graphical
  session; not part of the CI gate.

## CLI quickstart

```bash
agent-desktop status
agent-desktop skills get desktop     # upstream loop + error rules (read once per version)
agent-desktop skills get platform    # upstream Linux/Wayland limits (read once per version)

agent-desktop launch gnome-calculator
agent-desktop snapshot --app gnome-calculator -i --compact
# -> {"snapshot_id":"s...","tree":{... "ref_id":"@s...:e7","role":"button","name":"7"}}
agent-desktop click @s...:e7
agent-desktop snapshot --app gnome-calculator -i --compact   # fresh refs, verify
```

Every command prints one JSON envelope. Exit codes and error codes come from upstream; branch on
`ok` / `error.code`, and retry only when `error.disposition.retry == "safe"`.

## 1. Loop rules

1. **One intention per action.** Click, then observe; do not chain actions on one stale snapshot.
2. **Refs are snapshot-scoped.** `@<snapshot_id>:eN` is valid only for that snapshot.
   `STALE_REF` / `AMBIGUOUS_TARGET` / `INVALID_ARGS` ⇒ re-snapshot and re-derive; never blind-retry.
3. **Headless is the default.** Ref actions use the accessibility API without moving the pointer
   or taking focus. `--headed` is operator-approved only.
4. **No coordinate fallback on Wayland.** GTK4 bounds are null and physical pointer gestures are
   unsupported; if a ref has no semantic route, report the gap instead of guessing pixels.
5. **Secrets stay out of argv.** Use `--stdin` for `type` / `set-value` / `clipboard-set`; never
   echo secret values in replies or traces.
6. **Stop conditions.** Auth/payment/password-manager UI, system security dialogs,
   destructive/irreversible confirmations, or two consecutive stale refusals ⇒ stop and ask the
   operator with the snapshot/error path.
7. **Cite observed facts.** A claim about desktop state needs a post-action snapshot/get value
   (e.g. `get @ref --property value`); intentions and pre-action snapshots are not evidence.

## 2. House policy (agent-enforced; upstream host enforces its own gates)

- Default to observation (`snapshot`, `find`, `get`, `is`) and read-only MCP
  (`agent-desktop mcp --read-only`) when only inspecting.
- No `--headed` physical input, no `press` on blocked combos, no `launch --activate`, no
  `close-app --force` without explicit operator approval.
- Do not operate: password managers, banking/payment/auth flows, OS security/privacy settings,
  credential stores, or terminal/chat windows containing secrets.
- Sensitive desktop content (snapshots, screenshots, clipboard, traces) stays local: keep it out
  of public logs/commits; state root `~/.agent-desktop` must stay `0700`.
- Use `--session` for parallel work; use `--trace <path>` when debugging a failed loop.

## 3. Routing: desktop vs browser

| Surface | Tool | Rule |
| :--- | :--- | :--- |
| Native app (GTK, Qt, Electron shell, GNOME) | `agent-desktop` | AT-SPI2 refs; app must be on the accessibility bus |
| Web content in Chromium/Electron | `agent-browser` over CDP | Launch with `--cdp` / `--force-renderer-accessibility`; do not drive page pixels through desktop refs |
| Canvas/game/custom-drawn UI | Screenshot + vision (operator-approved) | No semantic tree; no reliable Wayland coordinate aim |

Toolkit flags upstream documents: Qt needs `QT_ACCESSIBILITY=1`; Chromium needs
`--force-renderer-accessibility` (and `ACCESSIBILITY_ENABLED=1` in bare sessions); Electron needs
none. Apps started before the bus may not register — restart them.

## 4. Linux / GNOME Wayland notes (this host: GNOME Shell 51, Wayland)

- Works headless: `status`, `list-apps`, `list-windows`, `snapshot`, `find`, `get`, `is`, semantic
  ref actions (`click`, `type`, `set-value`, `focus` sometimes), wait, screenshot via portal consent.
- Limited/unsupported on native Wayland: physical pointer gestures (`mouse-click --xy`, `hover`,
  `drag`, `wheel`), window control (`focus-window`, `move/resize/minimize/maximize`), GTK4 bounds
  (null), cursor overlay, true overlay (no `wlr-layer-shell` on Mutter).
- The upstream GNOME Shell extension declares GNOME 46–50 and currently only reports state; this
  host is GNOME 51, so do not assume window-position commands exist.
- Portal screenshot/consent: expect a consent prompt on first use; do not loop screenshots.
- Full, version-matched detail lives upstream: `agent-desktop skills get platform` and
  `agent-desktop skills get linux`.

## 5. Upstream vs fork

- Pin the upstream release (currently 1.4.1). Upgrade deliberately; re-run `scripts/smoke.py` and
  re-read `skills get desktop|platform` after version changes.
- Fork only for a proven gap (e.g. GNOME 51 extension/window geometry) in a **separate** repo,
  Apache-2.0 notices intact; never vendor source into `my-agent-skills`.
- If a gap blocks a real task, record the exact failing command + envelope in the task/plan and
  raise it before patching.

## 6. Verification

`scripts/smoke.py` is the live control probe (run from a graphical session):

- Clean pass: launch `gnome-calculator`, click `C`, `7`, `+`, `5`, `=`, read textfield `value` == `12`.
- Mutated control: click `C`, `7`, `+`, `6`, `=` and require the `value == 12` predicate to fail
  (observed `13`), proving the probe reads live UI state rather than a cached value.

principle: give-it-hands-and-eyes — changed: desktop control is frozen into the snapshot → ref
action → fresh-snapshot loop, with a command probe.
principle: rules-in-code-not-context — changed: upstream host enforces headless/stale/policy; this
skill adds only house policy and routing, not a copy of platform docs.
principle: contain-the-swarm — changed: semantic headless default; `--headed` and destructive/auth
surfaces require operator approval.
