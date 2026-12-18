---
name: agent-browser
description: >
  Use when an agent must drive a browser through an atomic step loop
  (observation + intention + script -> perception bundle) instead of one-shot
  CLI verbs, with stale detection, tab ownership, a host-enforced URL/consent
  policy, and a host-owned HOST_FACTS sidecar the agent's claims are checked
  against. This skill owns the protocol and policy contract; browser surfaces
  (the playwright driver over CDP, the T3 preview pane) are actuators behind it.
compatibility: "CDP mode needs the playwright transport running (headless :9222 via `playwright-rs daemon start`, or headed :9224); this host attaches over CDP and never spawns a browser itself. The transport's behaviour is unchanged by this skill. T3 preview mode uses the harness's `preview_*` tools instead (see references/t3-preview.md)."
allowed-tools: "Bash(agent-browser-step:*) Bash(playwright-rs:*) Bash(fast-cdp:*) Bash(t3-locate:*) Bash(jev:*) Bash(decision-model:*) Bash(python3:*) Read Write"
---

# Agent Browser Protocol (`agent-browser`)

> An Antigravity-shaped browser protocol for agents: one atomic step at a
> time, a perception bundle back every step, and facts owned by the host —
> not by the agent that acted.

**Status: implemented (slice b).** The `agent-browser` host below is the
reference implementation of this contract, over the unchanged `playwright`
CDP transport (see [Confirmed decisions](#confirmed-decisions)).

## Step map (D/P/H)

- [D] Open session, get step-0 bundle — `bin/agent-browser-step`
- [P] Draft one-intention step from current HUD/bundle
- [D] Run step; branch on status/exit + HOST_FACTS — `bin/agent-browser-step`
- [H] Grant consent on exit 4; never re-claim blocked target (exit 3)
- [D] Close session (own tabs only) — `bin/agent-browser-step`

---

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Structured JSON
goes to stdout on every command; exit codes are the frozen table in §7.

- `bin/agent-browser-step` — the step host (CDP mode): `session open` (initial
  bundle, step 0), `step` (one atomic step in, one perception bundle out),
  `session close` (closes only this session's agent-owned tabs).
- `scripts/t3_locate.py` — `t3-locate`: vision-grounded CSS (x, y) for the
  T3 preview extra when canvas/custom UI hides elements from the ARIA tree.

## CLI quickstart

```bash
playwright-rs daemon start            # transport, owned by the playwright skill

agent-browser-step session open --session shop --url http://localhost:3000/cart
# -> step-0 bundle: observation_ref digest, HUD, screenshot, session_dir

agent-browser-step step --session shop --input step.json
# step.json is the §3.1 envelope; stdout is the §3.2 result envelope.
# Exit codes mirror `status` (§7): retry stale (2) from the returned HUD,
# never re-claim a blocked target (3), ask the operator for consent (4).

agent-browser-step step --session shop --input step.json --consent download:4
agent-browser-step step --session shop --input step.json --allow-eval   # privileged, recorded

agent-browser-step session close --session shop
```

Session state (facts, screenshots, downloads) lives under
`~/.local/state/agent-browser/<session_id>/` unless `--state-dir` or
`$AGENT_BROWSER_STATE_DIR` says otherwise.

principle: give-it-hands-and-eyes — changed: the loop is frozen into one
named step verb with exit codes and a mandatory perception bundle, not prose
the agent re-improvises per run.
principle: pass-state-not-summary — changed: durable truth lives in the
host-owned HOST_FACTS sidecar, rewritten by the host only, never summarised
by the agent into existence.
principle: contain-the-swarm — changed: policy (URL, consent, protected
hosts) is enforced in the host/proxy code, not trusted to the agent script.
principle: gates-can-fail / mutate-the-test — changed: every policy and
stale gate ships with a mutation-proved test (break the gate, watch the step
go red) before it counts as a gate.

---

## 1. Why a separate skill

`playwright` is already three things (CDP driver, Rust-crate guide, E2E
runner) and stays the transport layer underneath. This skill is the one
browser contract for agents — Pi's main browser skill, and T3 Code's when
its preview surface is the actuator. Surfaces are modes of this skill, not
sibling skills:

| Layer / mode | Owns | Does not own |
| :--- | :--- | :--- |
| **`agent-browser` (this skill)** | Step schema, script API, loop rules, HOST_FACTS format, policy codes, modes | Transport, rendering |
| **CDP mode** (default; Pi, headless, CI) | Host bin over the `playwright` transport: code-enforced stale/policy/facts | Watching (headed `:9224`/`screenshot` files cover visibility) |
| **T3 preview mode** ([extra](references/t3-preview.md)) | The pane the user watches, logged-in profile, vision grounding via `t3-locate` | Code-enforced facts/policy — discipline is agent-applied, guarantees downgraded |
| **`playwright` driver** | CDP attach (`:9222` headless / `:9224` headed), locators, snapshots, screenshots | Step semantics, stale policy, facts |

Deliberately **not** copied from Antigravity: the WebRTC viewer service (the
T3 preview already covers watching), the Electron `<webview>` host, forced
Flash browser subagents, and the protobuf wire. The wire here is JSON in /
JSON out over a CLI verb, because that is what the local driver can serve.

---

## 2. Actors

- **Agent** — the model. Supplies observation, intention, and script per
  step. Its claims are untrusted until checked against HOST_FACTS.
- **Host** — the step runner (`agent-browser-step` bin). Owns the browser
  session, executes the script in an isolated worker, enforces policy,
  computes the HUD and digest, writes HOST_FACTS. The agent never writes
  HOST_FACTS.
- **Actuator** — the playwright driver over CDP, behind the host. The host
  speaks to it; the agent script never speaks to CDP directly.
- **Viewer** — the human watching (T3 preview, headed `:9224` window,
  screenshot files). Watching is not controlling: viewer actions, if any,
  are recorded as events, never silently merged into agent state.

---

## Surface modes

| | CDP mode (default) | T3 preview mode (extra) |
| :--- | :--- | :--- |
| Actuator | `agent-browser-step` host → playwright transport over CDP | `preview_*` tools in the T3 agent harness |
| Where it runs | Pi, headless/CI, any shell with the bins | T3 Code sessions only |
| Stale/policy/facts | Enforced by host code | Agent-applied discipline; **no HOST_FACTS** — cite tool outputs directly |
| Sight | Step screenshots + HUD coords | Live pane + snapshot screenshots; `t3-locate` for canvas |
| Choose when | Everything by default | User is watching in T3, logged-in profile, or canvas UI |

In T3 mode, read [`references/t3-preview.md`](references/t3-preview.md)
before acting. Never report T3-mode outcomes with CDP-mode certainty.

**Pi (dev and normal): the skill is disabled; its Pi extension is the
surface.** Pi does not native-load skills from this repo (gateway pattern:
only the `omnicli` stub), so the extension under `extensions/pi/` registers
`agent_browser_session` / `agent_browser_step` tools wrapping the same host
bin and injects the routing guidance per turn. No double-up: Pi agents see
native tools, other harnesses see this skill + Bash. The bin is named
`agent-browser-step` — not `agent-browser`, which belongs to the upstream
Vercel CLI that Pi's `pi-agent-browser-native` extension drives for
interactive logged-in browsing (persistent shared profile). Keep that
name free; shadowing it breaks that extension on this machine.

---

## 3. The atomic step

One step = one intention. The agent sends the input envelope; the host
either executes the whole script or refuses it whole (stale, policy,
consent). There is no partial execution and no mid-step chat.

### 3.1 Input envelope (`agent-browser/step@1`)

```json
{
  "schema": "agent-browser/step@1",
  "step_id": 7,
  "session_id": "s-shop-1",
  "tab_id": "tab-3",
  "observation_ref": "d41f…",
  "observation": "Cart page, 2 items, total $48.10. Checkout button is e14.",
  "intention": "Apply the coupon and verify the total drops.",
  "irreversible": false,
  "carry_forward": ["Order will use coupon SAVE10", "Shipping address already entered"],
  "script": "await fillUid('e9', 'SAVE10'); await clickUid('e11'); await expectText('Total $43.29');",
  "timeout_ms": 10000
}
```

| Field | Rule |
| :--- | :--- |
| `schema` | Exactly `agent-browser/step@1`; anything else is a usage error (exit 1). |
| `step_id` | Monotonic per session, assigned by the agent, checked by the host; going backwards is a host error. The same id may be retried immediately only after a pre-execution refusal (`stale_uid`/`page_changed`/`consent_required`) — that is how a consent grant or a fresh bundle lands on the step that was refused. Gaps are recorded, not renumbered. |
| `session_id` / `tab_id` | Must name an existing host-owned session/tab. A tab the host did not create for this session is refused. |
| `observation_ref` | Digest of the perception bundle this step claims to act on. Required on every step after the first; `null` only on the opening (observation-only or first-navigation) step. Mismatch ⇒ `PAGE_CHANGED`, nothing executes. |
| `observation` | The agent's restatement of what it believes is on screen. Free text, but any `uid` it names must exist in the HUD of `observation_ref` or the step is refused as stale. |
| `intention` | One sentence, one effect. "Click save and check the toast" is one step; "fill the form, submit, and pay" is not. |
| `irreversible` | Agent-declared. `true` requires a consent token (section 6) before execution. Declaration is a floor, not a ceiling: host heuristics can also demand consent. |
| `carry_forward` | Durable facts the agent needs next step (ids, codes, error text). Only the latest HUD is retained by the host, so anything not carried forward — here or in HOST_FACTS — is gone. The host stores these verbatim in HOST_FACTS; it does not invent or edit them. |
| `script` | Constrained script (section 4). Empty/`null` = observation-only step: no actuation, perception bundle returned. |
| `timeout_ms` | Host-clamped (default 10000, max 60000). Expiry ⇒ `TIMEOUT`, partial effects are reported, never hidden. |

### 3.2 Output envelope (`agent-browser/result@1`)

Returned **every** step, on success and on refusal alike:

```json
{
  "schema": "agent-browser/result@1",
  "step_id": 7,
  "status": "ok",
  "url": "http://localhost:3000/cart",
  "title": "Cart",
  "observation_ref": "a9c2…",
  "screenshot": "steps/step-0007.png",
  "hud": [
    {"uid": "e14", "role": "button", "name": "Checkout", "at": [712, 486], "enabled": true}
  ],
  "viewport": [1280, 720],
  "console_errors": [],
  "facts": "host-facts.json",
  "effects": ["filled e9", "clicked e11", "expectText passed: Total $43.29"]
}
```

| Field | Rule |
| :--- | :--- |
| `status` | One of the closed set in section 7. The exit code mirrors it; the agent branches on `status`, not on prose. |
| `screenshot` | **Mandatory on every executed step** (success or script error), path relative to the session dir plus host-recorded sha256. A step that acted without eyes did not happen observably. |
| `hud` | Interactive HUD (section 3.3). Replaces the previous HUD in full — only the latest step's HUD is retained. |
| `observation_ref` | Digest of the **returned** bundle. The next step must present it. |
| `effects` | Host-observed effects only (what the host executed/verified), never an echo of the agent's intention. |
| `facts` | Path of the HOST_FACTS sidecar (section 5), rewritten by the host this step. |

### 3.3 Perception bundle and HUD

Each return carries: screenshot, HUD, `viewport`, `url`, `title`,
`console_errors` (page errors since last step), and the new digest.

A HUD entry is one interactable element:

```json
{"uid": "e14", "role": "button", "name": "Checkout", "at": [712, 486],
 "enabled": true, "visible": true, "input_type": null}
```

- `uid` — stable **within one digest only**. New page/digest ⇒ uids are
  meaningless across the boundary. (Today's driver gives `e1…` refs from the
  ARIA snapshot with no coordinates; the host adds `@(x,y)` from the
  locator's bounding box normalised to **0..1000** against the viewport, so
  vision-capable agents and `t3-locate`-style grounding consume the same
  numbers.)
- `role` / `name` — accessible role and name, truncated (name ≤ 80 chars).
- `input_type` — for inputs, so the host can redact secrets in facts
  (section 5) and the agent knows `fill` vs `type` semantics.
- The HUD is interactive-only: structural generics/headings from the ARIA
  snapshot are dropped (custom `cursor=pointer` generics are kept), so
  focus/annotation jitter never enters the bundle.
- The digest is a host-computed hash over
  `url + title + (uid, role, name, at, enabled, visible, input_type)`, with
  `at` quantised to 5/1000 buckets for the digest only (the returned HUD
  always carries exact coordinates). Any DOM change that alters the HUD
  alters the digest; a 1px layout jitter does not. Digests are **per tab**:
  `observation_ref` must match the target tab's current page.

### 3.4 Stale semantics (closed set)

| Status | Trigger | Host behaviour |
| :--- | :--- | :--- |
| `STALE_UID` | Script or observation names a `uid` not in the current HUD | Refuse whole step, execute nothing, return fresh bundle |
| `PAGE_CHANGED` | `observation_ref` ≠ current digest before execution | Refuse whole step, execute nothing, return fresh bundle |
| `SCRIPT_ERROR` | Script threw (locator timeout, assertion in script, …) | Stop at the failing call, report effects completed so far, return bundle |
| `TIMEOUT` | `timeout_ms` expired | As `SCRIPT_ERROR` with `status: timeout` |

Recovery rule: on `STALE_UID`/`PAGE_CHANGED` the agent's next step is
observation-only (or re-derived from the returned HUD), never a blind retry
of the same script. Two stale refusals in a row on the same intention ⇒ stop
and escalate; a third identical script is a loop, not persistence.

---

## 4. Script API (two modes)

The script runs **host-side in an isolated worker** (no page JS, no Node, no
fs/network/`process`/`require`), against a proxied `page`. It is a
Playwright-*style* script, not page JavaScript — the opposite of today's
`playwright-rs eval`, which stays a driver-level debugging verb and is not
part of this protocol in scripted mode.

### 4.1 Scripted mode (default)

Helpers injected by the host (the whole API surface):

```js
await goto(url);                 // policy-checked, every redirect hop
await clickUid(uid);             // uid must be in current HUD
await fillUid(uid, text);        // inputs only
await typeUid(uid, text);        // append-style typing
await press(key);                // e.g. "Enter", "Tab"
await selectUid(uid, value);
await checkUid(uid);  await uncheckUid(uid);
await hoverUid(uid);
await clickAt(x, y);             // normalised 0..1000, from HUD `@` coords
await scroll({dy});  await scrollUid(uid);
await waitForText(text);  await waitForUrl(substr);  await waitTextGone(text);
await expectText(text);          // fails the step if absent after settle
await expectUrl(substr);         // fails the step if URL does not match
await newTab(url);               // → tab_id, agent_owned (section 6.3)
await switchTab(tab_id);
const popup = await waitForPopup();   // resolves to a new agent_owned tab
const dl = await waitForDownload();   // metadata only; consent gate applies
```

Proxied `page` — allowed subset only:

- `page.locator(css)`, `page.getByRole/getByText/getByLabel/getByPlaceholder`
  then `.click()/.fill()/.type()/.press()/.check()/.uncheck()/.selectOption()/.hover()/.waitFor()/.isVisible()/.innerText()/.textContent()/.getAttribute()`
- `page.waitForLoadState()`, `page.waitForURL(fnOrString)`, `page.title()`, `page.url()`
- `page.context().newPage()` ≡ `newTab()` above (same ownership/policy path)

**Forbidden in scripted mode** (host refuses the step before execution, and
the runtime proxy denies them if reached — both layers, either is fatal):

- `page.evaluate`, `locator.evaluate`, `$`, `$$`, `$x`, XPath selectors
- `page.route` / request interception, cookie/storage access
  (`context().cookies()`, `clearCookies`, `storageState`), `addInitScript`,
  `exposeFunction`, `addScriptTag`
- Any host capability: `require`, `import`, `process`, `fs`, `fetch` to
  non-page origins, timers beyond the step timeout

Rationale: scripted mode is the auditable path. If a step needs to see or
change page internals, that is exactly the privileged mode's job — loudly.

### 4.2 Privileged mode (`--allow-eval`)

Local debugging only, requested on the **runner invocation**, never from
inside the script:

- Enables `page.evaluate` / `locator.evaluate` and the `eval` helper.
- Every privileged step is recorded in HOST_FACTS (`mode: "privileged"`,
  step id). A session's facts therefore always show whether eval was used.
- Policy gates (section 6) still apply in full. Privileged ≠ unpoliced.
- Default off. An agent script cannot turn it on for itself.

### 4.3 Mode summary

| | Scripted (default) | Privileged (`--allow-eval`) |
| :--- | :--- | :--- |
| `evaluate` / `$` / XPath | Forbidden (refused pre-exec) | Allowed |
| Host policy gates | Enforced | Enforced |
| Recorded in HOST_FACTS | `mode: "scripted"` per step | `mode: "privileged"` per step |
| Intended use | All agent browsing | Local debugging of the page itself |

---

## 5. HOST_FACTS sidecar

<step> returns a path; the file is the durable, host-owned record. The agent
reads it; the agent never writes it. The parent (orchestrating agent) may
cite a browser fact in its reply **only if it appears here** (or in the
latest step's perception bundle). Agent narration, script return values,
and intentions are claims, not facts.

```json
{
  "schema": "agent-browser/host-facts@1",
  "session_id": "s-shop-1",
  "created_at": "2026-12-09T…Z",
  "tab_ownership": {"tab-3": "agent_owned"},
  "origins_visited": [
    {"origin": "http://localhost:3000", "first_step": 1, "steps": [1, 2, 3]}
  ],
  "blocked": [
    {"step_id": 9, "url": "https://accounts.google.com/…",
     "code": "PROTECTED_HOST", "masked": true}
  ],
  "downloads": [
    {"step_id": 12, "filename": "invoice.pdf", "consent": "granted", "path": "downloads/invoice.pdf"}
  ],
  "uploads": [],
  "consent_events": [
    {"step_id": 12, "kind": "download", "decision": "granted", "by": "operator"}
  ],
  "steps": [
    {"step_id": 7, "mode": "scripted", "digest_in": "d41f…", "digest_out": "a9c2…",
     "screenshot": "steps/step-0007.png", "screenshot_sha256": "…",
     "status": "ok", "duration_ms": 812, "carry_forward": ["…"]}
  ],
  "privileged_steps": []
}
```

Rules:

- **Host-only writes, atomic rewrite per step** (write temp + rename). A
  crash mid-step leaves the previous facts intact, never a torn file.
- `origins_visited` records **final** origins after redirects, per step.
- `blocked` records every policy refusal with its code. Blocked protected
  URLs are **masked**: origin + path shape only, no query/fragment (tokens
  live there).
- Secrets are never recorded: fills into `input_type: "password"` (or
  autocomplete `current-password`/`one-time-code`) are logged as
  `{"redacted": true, "length": n}`, value discarded.
- Downloads record filename/size/path only when consent was granted;
  a denied download records the attempt and `consent: "denied"`, no path.
- `steps[]` is append-only within a session; `privileged_steps` is derived
  from it, kept as a top-level index for quick auditing.

### Grounding rule (for the replying agent)

A browser claim in a final reply ("the total was $43.29", "the file
downloaded", "checkout succeeded") must cite a step id whose HOST_FACTS
entry and/or perception bundle shows it. Claims with no backing entry are
dropped or explicitly labelled unverified. This is the host-facts contract
Antigravity applies to its browser subagent, applied to any agent here.

---

## 6. Policy gates (host-enforced, P1)

Policy lives in the host/proxy, checked before execution and on every
navigation hop. A gate that cannot fail is not a gate: each gate below
ships with a mutation-proved test in the implementation slice
(break the gate ⇒ the test goes red ⇒ the gate is real).

### 6.1 URL policy

| Gate | Rule | Code |
| :--- | :--- | :--- |
| Localhost per-port isolation | A `localhost`/`127.0.0.1` origin is allowed only on the port(s) declared when the session was opened (`execute_url` ports). Cross-port localhost ⇒ blocked, even though it is "local". | `LOCALHOST_PORT` |
| Protected hosts | Auth/payment/identity hosts blocked and masked: e.g. `accounts.google.com`, `*.okta.com`, `checkout.stripe.com`, payment-element hosts, `paypal.com` sign-in, bank logins (denylist is host config, versioned with this skill). Applies to navigations, form submits landing there, and **every redirect hop**. | `PROTECTED_HOST` |
| Scheme | `https` everywhere; `http` only for the declared localhost ports. Plain-http public origins ⇒ blocked. | `SCHEME` |
| Redirect hops | Policy re-evaluated per hop; a redirect into a blocked origin kills the step at that hop, effects before it are reported. | (hop's code) |

### 6.2 Consent gates

Status `CONSENT_REQUIRED`, nothing executes, exit 4. Consent is granted by
the **operator** (a runner flag on the retry, e.g.
`--consent download:12`), recorded in `consent_events`. The agent cannot
self-grant, and a grant is single-use for that `step_id` + kind.

| Kind | Triggers |
| :--- | :--- |
| `download` | A download starts (or `waitForDownload` resolves) without prior grant |
| `upload` | Filling a file input / setting files |
| `irreversible` | Step declares `irreversible: true`, **or** host heuristics fire: submit/pay/delete/send controls (accessible name match) acting on a non-localhost origin, or any submit whose target origin is protected (that one stays blocked, consent cannot override `PROTECTED_HOST`) |

Declaration is a floor: an agent that sets `irreversible: false` on a
heuristic-matching control still hits the gate. That is the point of
host-side enforcement.

### 6.3 Tab ownership

- Every tab the host creates for an agent is `agent_owned`, tagged with
  `session_id`, `created_by_step`, and the creating intention.
- The host never targets a tab it cannot prove is agent-owned for this
  session (no hijacking the user's tabs; parallel browser agents get
  disjoint tabs by construction).
- Popups captured via `waitForPopup` become agent-owned tabs and are
  recorded; an unclaimed popup is closed by the host, not adopted silently.
- Session close closes only that session's agent-owned tabs.

---

## 7. Statuses and exit codes (frozen)

| Status | Exit | Meaning |
| :--- | :--- | :--- |
| `ok` | 0 | Script ran (or observation-only), bundle returned |
| (usage/host error) | 1 | Bad envelope, unknown session/tab, host IO — no step attempted |
| `stale_uid` / `page_changed` | 2 | Refused pre-exec; retry only from the returned bundle |
| `policy_blocked` | 3 | URL/protected-host gate; do not retry the same target |
| `consent_required` | 4 | Awaiting operator grant for that step+kind |
| `script_error` | 5 | Script threw; effects-so-far reported |
| `timeout` | 6 | Step timeout; effects-so-far reported |

Exit 2 is a control signal, not a failure verdict: the loop-back edge is
"re-observe, then re-derive". Exit 3 is terminal for that target. Exit 4
pauses for a human. Red is red: none of 2–6 may be reported as success.

---

## 8. Loop rules (agent conduct)

1. **One intention per step.** If the intention needs "and then", split it.
2. **Act only on the current HUD.** Uids from older digests do not exist.
3. **Carry facts forward explicitly.** Anything durable that is not in
   `carry_forward` or HOST_FACTS will not survive the next step; the host
   retains only the latest HUD.
4. **Observation-only steps are cheap and legal.** When unsure what is on
   screen, spend a step looking instead of guessing with an `eval`.
5. **No eval-creep.** Needing `evaluate` twice in a session is a signal to
   surface it (privileged mode, recorded), not to smuggle it into scripted
   steps.
6. **Stop conditions:** policy block on the target, consent denied,
   protected host reached, 3 `SCRIPT_ERROR`s on the same intention, or 2
   consecutive stale refusals. Escalate with the facts path and last bundle;
   do not narrate past the evidence.
7. **Cite facts, not vibes** (section 5 grounding rule) in any reply that
   reports browser outcomes to a parent/human.

---

## 9. Mapping onto the current driver (transport unchanged)

The host is built **on top of** the existing playwright transport; its
behaviour does not change. The host attaches over CDP per invocation (it
never spawns a browser — start the transport with `playwright-rs daemon
start` for `:9222` or the headed desktop browser for `:9224`):

| This protocol | Current driver equivalent | Host-side addition |
| :--- | :--- | :--- |
| `goto(url)` | `playwright-rs goto/open` | Per-hop policy (route guard) + redirect record |
| HUD uids | `snapshot` ARIA refs (`e1…`, text only) | `@(x,y)` 0..1000 + `input_type` per ref, interactive-only filter |
| `clickUid/fillUid/…` | `click/fill` by ref (already `getByRef`-backed) | Refuse uids outside the current digest/tab |
| Screenshot per step | `screenshot` verb (separate there) | Automatic, hashed, every step |
| Script worker | — (driver is one-shot verbs) | Host-side isolated `vm` worker (no host globals, code-generation disabled); per-invocation CDP connect re-attaches per step |
| HOST_FACTS | — | Host-owned sidecar (section 5) |
| Policy/consent | — | Host gates (section 6) |
| Privileged `evaluate` | `playwright-rs eval` (first-class there) | Demoted to recorded debug mode inside the protocol |

Ports (`:9222` headless, `:9224` headed desktop, loopback only) are inherited
as-is. The T3 preview is a mode of this skill (extra above), not a separate
control plane. Known v1 limits: console errors are collected during
the step invocation that caused them; tab identity across invocations is a
per-tab `window.name` marker the host stamps (CDP page ordering is not
stable across connections); the scripted-mode `vm` is a
local-agent boundary (static scan + proxy + disabled code generation),
not a hardened sandbox against adversarial code.

---

## 10. Verification (implemented, real-runtime)

`tests/test_agent_browser.py` drives the real host over CDP against local
fixture pages (10 tests). Each gate gets a clean pass **and** a refusal
case (principle: gates-can-fail — a check that cannot fail is not a check):

1. `STALE_UID`/`PAGE_CHANGED`: wrong digest and unknown uids ⇒ refusal, no execution; same-id retry from the returned bundle succeeds.
2. Scripted-mode eval: `page.evaluate` ⇒ refused (`script_error`, forbidden); under `--allow-eval` ⇒ runs **and** appears in `privileged_steps`. (Mutation-proved: disabling both the static scan and the proxy deny makes this go red; either layer alone keeps it green.)
3. Localhost cross-port: session on port A, `goto` port B ⇒ `LOCALHOST_PORT`; a redirect A→B ⇒ blocked at the hop.
4. Protected host: `accounts.google.com` with a secret query ⇒ blocked, query masked out of facts.
5. Consent: download and upload without grant ⇒ `consent_required`, no file/effect; same-id retry with `--consent <kind>:<step>` ⇒ completes, recorded.
6. Popup/multi-tab: popup captured as `agent_owned` `tab-2`; per-tab digests let the next step target `tab-1` with its own ref.
7. Bundle/facts integrity: every executed step has screenshot + HUD + digest; facts `screenshot_sha256` matches the file; password fills are redacted and never appear in facts.

---

## Confirmed decisions

Confirmed with the operator (2026-12-09) before slice (b); changing any of
these reopens Align rather than patching the implementation:

1. **Script surface:** host helpers (`clickUid`, …) are the primary API; the
   proxied-`page` subset (§4.1) is secondary.
2. **External origins:** public `https` allowed by default, recorded in
   HOST_FACTS, protected hosts blocked; localhost stays per-port isolated
   (§6.1). Not allowlist-only.
3. **Irreversible detection:** agent declaration **plus** host heuristics —
   declaration is a floor, never the sole trigger (§6.2).
4. **HOST_FACTS storage:** single JSON file atomically rewritten per step
   (temp + rename), not an append-only JSONL ledger (§5).
5. **CLI home:** a new `agent-browser` bin owns the step verb and wraps the
   playwright transport unchanged; no `step` verb is added to
   `playwright-rs` (§9).
6. **T3 fold (2026-12-09):** the former `t3-browser-hands` skill is folded
   into this one as the T3 preview extra (`references/t3-preview.md` +
   `scripts/t3_locate.py`). One browser skill; CDP mode is the default,
   T3 mode's guarantees are downgraded as documented under Surface modes.
7. **Rename + Pi extension (2026-12-09):** the host bin is
   `agent-browser-step`, freeing the `agent-browser` name for the upstream
   Vercel CLI (Pi's `pi-agent-browser-native` extension depends on it). In
   Pi the skill is disabled and `extensions/pi/` is the surface
   (`agent_browser_session`/`agent_browser_step` tools, both Pi profiles);
   the upstream extension stays for interactive logged-in browsing.
