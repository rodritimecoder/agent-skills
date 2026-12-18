# T3 Preview Mode (extra)

The T3 Code surface for `agent-browser`: drive the visible preview pane with
the `preview_*` tools so the user watches actions happen in their logged-in
profile. Read the parent [`SKILL.md`](../SKILL.md) first — this file only
covers what differs on this surface.

## Guarantee downgrade (read first)

In CDP mode the host bin enforces stale/policy/facts in code. In T3 mode
the actuator is the `preview_*` MCP toolset, which only exists inside a T3
agent session — no host process sits in front of it. So:

- **No HOST_FACTS sidecar.** Nothing host-written backs claims here; cite
  the `preview_*` tool outputs themselves (snapshot step, screenshot path),
  and label anything else unverified.
- **Stale discipline is manual.** Refs belong to the latest snapshot only —
  re-snapshot after any page change before acting again, same rule as the
  protocol's `PAGE_CHANGED`.
- **Policy gates are the boundary rules below**, applied by the agent, not
  by code. Irreversible actions still need the operator in the loop.

Do not present T3-mode results with CDP-mode certainty.

## When to use this surface

Use when `preview_*` tools are available **and** the request is browser
work in T3 Code: logged-in web apps, live Google Docs, canvas UIs, forms,
or screenshots of a page the user is watching. In Pi (no `preview_*`), this
extra is inert — use CDP mode.

Fallback to CDP mode (`agent-browser-step` bin over the playwright transport,
headed `:9224` when a person must see the window) only when `preview_*`
tools are absent, `preview_open` reports unsupported, the user asks, or two
`preview_*` calls fail on the same step (quote the error when switching).

## Boundary rules

- **Only act when asked:** never invoke `preview_*` unasked to verify your
  own code edits. Use it only when the request asks for browser work, names
  a page/tab, or asks to watch/record in the browser.
- **Tab ownership:** run `preview_status` first. Reuse your own tab or open
  one with `preview_open(profileId=...)` (default: the user's profile).
  Never hijack a tab currently driven by the user. Close tabs you opened
  before replying unless the user asked to keep them or actively uses them.

## Loop mapping (protocol concept → T3 tool)

| Protocol | CDP mode | T3 mode |
| :--- | :--- | :--- |
| Session open | `session open` (step-0 bundle) | `preview_status`, then `preview_open` if no usable tab |
| Observation bundle | step result: screenshot + HUD + digest | `preview_snapshot()` (add `includeImage=true, save=true` for vision) |
| Act on a uid | `clickUid('e12')` | `preview_act(action="click", locator="aria-ref=e12")` |
| Fill / type / press | `fillUid` / `typeUid` / `press` | `preview_act(action="type", locator="aria-ref=e15", text="…", clear=true)` / `action="press"` |
| Coordinate act | `clickAt(x, y)` from HUD `@` | `preview_act(action="click", x=…, y=…)` from `t3-locate` |
| Settle / verify | `expectText` / `waitForText` | `preview_wait_for(text=…, urlIncludes=…, locator=…)` + confirmation snapshot |
| Recording | — | `preview_recording_start` → actions → `preview_recording_stop` |

Prefer `aria-ref` over coordinates whenever the control appears in the
snapshot's accessibility tree — refs are faster and immune to scroll/DPR
drift. One intention per act; re-snapshot after each effect before the next.

## Vision fallback (`<canvas>`, SVG, custom widgets)

When the accessibility tree cannot see inside the surface (Google Docs
`<canvas>` body, Figma, Canva, custom canvas buttons):

1. `preview_snapshot(includeImage=true, save=true)` → `screenshotPath` plus
   the reported CSS `viewport` size (`WxH`).
2. Ground the target with `t3-locate`:

   ```bash
   t3-locate --image <screenshotPath> --target "the blue Share button" --viewport 1280x720 --json
   ```

   Flags: `--anchor center|top|bottom|left|right|top-left|…` (default
   `center`), `--offset dx,dy`, `--min-present 0.5 --min-confidence 0.3`
   (exit `2` rejects low-confidence or out-of-bounds hits — never click
   blind on a rejected grounding).
3. Act with the returned CSS viewport `(x, y)`:
   `preview_act(action="click", x=842, y=114)`.
4. Dense text with low `jev box` confidence: scroll and re-snapshot, or
   inspect text via `ocr-cli` (`:8082`) before retrying with a clearer cue.

`t3-locate` exit codes: `0` accepted in bounds, `2` rejected by
confidence/presence/bounds gate, `1` input or backend (`:8083`) error. The
vision backend is `jev box` (delegating to `decision-model box`); override
with `CLIP_BOX_BIN`.

## Google Docs / Office Docs hybrid rule

Do not type or format whole documents through browser clicks/keystrokes:

1. Use `gws-cli` for deterministic API writes and honest PDF export.
2. Keep the document open in `preview_open` so the user watches API edits
   sync live in their logged-in tab.
3. Reserve this surface for UI-only controls the API lacks (toggles,
   print/preview dialogs, quick canvas selection).
