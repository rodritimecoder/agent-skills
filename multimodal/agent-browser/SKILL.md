---
name: agent-browser
description: "Browser automation via the upstream Vercel Rust CLI: accessibility-tree snapshots with @ref handles, one-command actions, CDP attach, sessions, auth vault, and policy gates. Use for web content; use agent-desktop for native apps."
compatibility: "External upstream binary `agent-browser` v0.45.0 (Vercel Labs, Rust, Apache-2.0) on PATH; on this host launch Chrome with `--args \"--no-sandbox\"` (unprivileged userns blocked). CDP endpoints :9222 (headless, launched by `scripts/cdp_browser.py`) and :9224 (headed agent profile, launched by `scripts/desktop_cdp.py`) come from CONTEXT.md."
allowed-tools: "Bash(agent-browser:*) Bash(python3:*) Read Write"
---

# Agent Browser Protocol (`agent-browser`)

> Upstream Vercel `agent-browser` — a native Rust CLI that gives an agent a
> browser one command at a time. This skill is the thin house contract; upstream
> ships version-matched guides via `agent-browser skills get core`.

**Status: active.** External binary pinned at v0.45.0 (`npm i -g agent-browser`,
then `agent-browser install` for Chrome for Testing). Upstream:
https://github.com/vercel-labs/agent-browser. Not vendored: do not fork or copy
source into this repo; pin a release or a separate fork only for a proven gap.

## Step map (D/P/H)

- [D] Check CLI + browser — `scripts/agent_browser.py doctor`
- [D] Open or attach a page — `scripts/agent_browser.py --args "--no-sandbox" open <url>` or `scripts/cdp_browser.py start` then `--cdp 9222`
- [P] Read the tree; pick one ref — `agent-browser snapshot -i`
- [D] Act on the ref — `scripts/agent_browser.py click @e1`
- [D] Verify with a fresh snapshot/get — `scripts/agent_browser.py snapshot -i` / `get text`
- [H] Escalate on auth/payment/destructive step or any `--headed` need

## Available scripts

- `scripts/agent_browser.py` — transparent wrapper over the upstream binary (step-tag anchor; no extra behaviour).
- `scripts/cdp_browser.py` — thin headless Chrome CDP launcher for `verify-app` on `:9222` (start/stop/status; Chrome for Testing + `--no-sandbox`).
- `scripts/desktop_cdp.py` — headed Chromium on `:9224` with the isolated agent profile (`doctor`, `clone-profile`, `launch`, `stop`).
- `scripts/smoke.py` — live control probe: opens a data URL, clicks `Go` via `@ref`, checks `#out` becomes `clicked`, then reloads and requires `idle` (live-state negative control).

## CLI quickstart

```bash
agent-browser skills get core        # upstream loop + refs + waiting rules (read once per version)
agent-browser skills get core --ref commands

# This host: launch upstream Chrome with --no-sandbox
agent-browser --args "--no-sandbox" open http://localhost:3000
agent-browser snapshot -i            # @e1 [button] "Submit"
agent-browser click @e1
agent-browser get text body          # verify the effect

# Or attach to a CDP endpoint from CONTEXT.md
agent-browser --cdp 9222 snapshot -i # headless automation shell
agent-browser --cdp 9224 snapshot -i # headed agent profile (person can see it)
agent-browser close
```

Every command prints JSON with `--json`. Branch on `success`/error, and follow
upstream's ref lifecycle: re-snapshot after navigation or DOM changes.

## 1. Loop rules

1. **One intention per action.** Click/fill, then observe; never chain actions on a stale snapshot.
2. **Refs follow the document.** Surviving nodes keep refs; navigation replaces them. Stale refs fail; re-snapshot instead of retrying blind.
3. **Headless is the default.** `--headed` (or a daily profile) is operator-approved only.
4. **Secrets stay out of argv.** Use the auth vault (`--password-stdin`) or `--stdin`-style flows; never echo secrets in replies or traces.
5. **Stop conditions.** Auth/payment/password UI, destructive/irreversible actions, blocked combos, or repeated stale refs ⇒ stop and ask the operator with the failing command/envelope.
6. **Cite observed facts.** A claim about page state needs a post-action `get`/`snapshot`; intentions and pre-action snapshots are not evidence.

## 2. House policy

- Upstream security is opt-in; turn it on for untrusted or long runs: `--allowed-domains`, `--action-policy`, `--confirm-actions`, `--content-boundaries`, `--max-output`. Confirmations auto-deny after 60s; non-TTY interactive prompts auto-deny.
- Never operate password managers, banking/payment/auth flows, or credential stores; hand login to the operator in a visible window.
- Do not pass `--profile` pointing at the daily browser profile; use `scripts/desktop_cdp.py clone-profile` + `launch` for the headed `:9224` agent profile, and stop it when done.
- Never expose CDP ports (`:9222`, `:9224`) off-host; they are full control of the browser, cookies included.
- Snapshots, screenshots, recordings, and state files are sensitive: keep them local and out of public logs/commits.

## 3. Routing: browser vs desktop

| Surface | Tool | Rule |
| :--- | :--- | :--- |
| Web content (local dev, docs, forms) | `agent-browser` | CDP or its own Chrome; refs + semantic commands |
| Native app (GTK, Qt, Electron shell, GNOME) | `agent-desktop` | AT-SPI2 accessibility tree; native chrome is not web content |
| Web content inside Chromium/Electron | `agent-browser` over CDP | Launch app with `--remote-debugging-port` / `--cdp`; do not drive page pixels through desktop refs |
| Verification gate with evidence | `verification` (`verify-app`) | CDP `:9222` via `scripts/cdp_browser.py start`; never claim UI works without eyes |

## 4. Machine CDP notes

- `:9222` headless: `python3 scripts/cdp_browser.py start` launches Chrome for Testing with `--no-sandbox`; `status`/`stop` manage it. `verify-app` uses this endpoint directly.
- `:9224` headed: `python3 scripts/desktop_cdp.py doctor` first; `launch` starts the isolated `~/.local/share/chromium-agent` profile; `clone-profile` copies the Flatpak profile only while Chromium is closed; `stop` stops only the agent instance.
- Upstream `agent-browser` can also launch its own Chrome for Testing; on this host pass `--args "--no-sandbox"`.
- Platform detail lives upstream: `agent-browser skills get core --full`, `agent-browser --help`.

## 5. Upstream vs fork

- Pin upstream release (currently 0.45.0). Upgrade deliberately; re-run `scripts/smoke.py` and re-read `skills get core` after version changes.
- Fork only for a proven gap in a separate repo, Apache-2.0 notices intact; never vendor source into `my-agent-skills`.

## 6. Verification

`python3 scripts/smoke.py` is the live control probe:

- Clean pass: open data URL, snapshot `-i`, click the `Go` button ref, `get text #out` == `clicked`.
- Mutated control: `reload` and require `#out` == `idle` (proves the observation tracks live state, not a cached value).

principle: give-it-hands-and-eyes — changed: browser control frozen into the upstream snapshot -> ref action -> fresh observation loop with a command probe.
principle: rules-in-code-not-context — changed: upstream host enforces action policy/confirmation/domain gates; this skill adds only house policy and routing.
principle: contain-the-swarm — changed: headless default; headed/profile/auth/destructive surfaces require operator approval and isolated profiles.
