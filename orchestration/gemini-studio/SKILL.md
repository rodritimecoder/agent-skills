---
name: gemini-studio
description: >
  Use when a task needs Google AI Studio / Gemini free-tier hosted inference on
  its own terms — typed calibrated decisions (JEV-style noul/choice/score via
  structured JSON output), batched vector embeddings with Gemini Embedding 2,
  a fast gemini-3.5-flash-lite subagent with bash tool use (500 RPD free), or
  a hosted Antigravity managed agent that runs bash/python, manages files
  and searches the web in a Google sandbox. This is the dedicated Gemini path,
  branched out of openrouter-free's failover tier. Needs GEMINI_API_KEY.
compatibility: "Requires network access to generativelanguage.googleapis.com and GEMINI_API_KEY (already in ~/.agent_keys.env). Antigravity managed agents are preview; the Interactions API is /v1beta."
allowed-tools: "Bash(gemini-studio:*) Bash(python3:*) Read Write"
---

# Google AI Studio (`gemini-studio`)

The dedicated Gemini free-tier harness. It branches the `GEMINI_API_KEY` path out of `openrouter-free` (where Gemini was only a rate-limit failover) and exposes four capabilities directly: typed decisions, a fast `gemini-3.5-flash-lite` subagent/chat, Gemini Embedding 2, and Antigravity hosted agents.

The retired `openrouter-free` skill kept Gemini only as a last-resort fallback; this skill is the canonical entry point when you want Gemini specifically.

## Step map (D/P/H)

- [D] Probe quota/health — `scripts/gemini_studio.py`
- [H] Confirm no secrets/private code for free tier
- [P] Pick capability/model; frame decide/embed/subagent prompt
- [D] Run CLI, buffer/project output — `scripts/gemini_studio.py`

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Run `<command> --help`
for flags and exit codes; structured data goes to stdout, diagnostics to stderr.

- `scripts/gemini_studio.py` — Google AI Studio / Gemini free-tier harness: typed decisions, embeddings, Antigravity agents.
- `scripts/install_t3.py` — Register gemini-3.5-flash-lite as a native T3 Code / OpenCode subagent.

## Prerequisites

- `GEMINI_API_KEY` — already configured in `~/.agent_keys.env`; the CLI loads it from that env file directly.
- No billing account needed for the free tier, but free-tier prompts may be used to improve Google's products (don't send private code or customer data).
- Rate limits are per project and shown in Google AI Studio. Observed free values: `gemini-3.5-flash-lite` ~15 RPM / 500 RPD, `gemini-3.8-flash` ~5 RPM / 20 RPD, Gemini Embedding 2 ~100 RPM / 30K TPM, Antigravity ~60 RPM (preview, tighter than text models).

## Model Catalog

| Capability | Default | Alternates |
| :--- | :--- | :--- |
| Decide | `gemini-3.5-flash-lite` | `gemini-3.8-flash`, `gemini-3.6-flash` |
| Subagent / Chat | `gemini-3.5-flash-lite` (500 RPD) | `gemini-3.8-flash`, `gemini-3.6-flash` |
| Embed | `gemini-embedding-2` | `gemini-embedding-001` (text-only) |
| Agent | `antigravity-preview-09-2026` | any managed agent ID you create; model via `agent_config`: `gemini-4-hydrogen` (default), `gemini-4-carbon`, `gemini-4-argon`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite` |

`text-embedding-004` is retired (shut down Jan 2026) — do not use it.

## Quick Blurb: `decide` and `embed`

**Decide** — a typed verdict, no free-form generation. Gemini has no native `/decisions` endpoint, so this uses structured JSON output at temperature 0. Pick boolean `--query` alone, single-choice with `--options`, or multi-question with `--questions-json`:

```bash
# yes/no
gemini-studio decide --query "Is this deploy safe?" --project verdict,confidence
# pick one of several
gemini-studio decide --query "Which queue owns this?" --options billing technical sales --project verdict
# several typed questions in one call (noul / choice / score)
gemini-studio decide --query "Triage" --state "<ticket text>" --questions-json '{"is_urgent":{"type":"noul","instructions":"Urgent?","criteria":{"true":"Time-sensitive","false":"Not"}},"team":{"type":"choice","instructions":"Which team?","criteria":{"billing":"Payments","tech":"Bugs"}}}'
```

**Embed** — one batched HTTP request for all inputs. `gemini-embedding-2` is multimodal with flexible dimensions 128–3072 (768 recommended); `gemini-embedding-001` is text-only. Buffer vectors to disk with `--out-json` and project the reply so raw floats never enter your context:

```bash
gemini-studio embed --inputs "chunk one" "chunk two" README.md \
  --out-json /tmp/emb.json --project status,model,count,dimensions
gemini-studio embed --inputs "search query" --task-type RETRIEVAL_QUERY --dimensions 1536
```

Both default to free-tier models (`gemini-3.5-flash-lite` for decide, `gemini-embedding-2` for embed) — no billing needed.

## Guardrails & rate limits

Full table of observed RPM / TPM / RPD per model, sources, and caveats: [RATE_LIMITS.md](RATE_LIMITS.md).

`gemini-studio` enforces local RPM/RPD ceilings before every model call (state in `~/.local/state/gemini-studio/quota.json`); a would-be violation exits non-zero without calling the API. Check with `gemini-studio quota` / `--json`, clear with `--reset`, or deliberately bypass with `GEMINI_STUDIO_NO_GUARD=1`. Free-tier prompts may be used for training — never send secrets or private code.

## The Uber Protocol: Buffer, Don't Dump

Embeddings and Antigravity traces are large. Use `--out-json` / `--out` to buffer to disk and `--project field1,field2` or `--jq '<expr>'` to project the reply. Results then stay out of the primary model's context.

Canonical executable: `gemini-studio` in `~/.local/bin`, symlinked from this skill's `scripts/gemini_studio.py`.

## CLI Usage

### 1. Typed decisions (`decide`)

Gemini has **no native `/decisions` endpoint** like OpenRouter's JEV models, so this reproduces the JEV contract (`verdict` + `confidence` + `probabilities`) over `generateContent` with `responseMimeType: application/json` and a response schema at temperature 0.

```bash
# Boolean (noul)
gemini-studio decide --query "Is this deploy safe right now?" --project verdict,confidence

# Single choice with options
gemini-studio decide --query "Which queue should own this ticket?" \
  --options billing technical sales --project verdict,confidence

# Multi-question typed schema in one call
gemini-studio decide --query "Triage this ticket" \
  --state "Payouts failing for 3 days, finance is escalating" \
  --questions-json '{"is_urgent":{"type":"noul","instructions":"Does this convey urgency?","criteria":{"true":"Explicitly time-sensitive","false":"No urgency"}},"department":{"type":"choice","instructions":"Which team?","criteria":{"billing":"Payments, refunds","technical":"Bugs, outages","sales":"Pricing, upgrades"}}}'

# Score
gemini-studio decide --query "Rate release risk" --questions-json '{"risk":{"type":"score","instructions":"Risk 0-1","criteria":{}}}'
```

### 2. Fast Gemini subagent (`subagent`) / chat (`chat`)

This is the high-quota subagent path: `gemini-3.5-flash-lite` (~15 RPM / **500 RPD** free) with native Gemini function calling. `subagent` runs a multi-turn loop with `run_bash_batch` (compound bash, shared cwd, stops on fatal errors) and returns a final report. It is the fast counterpart to the hosted Antigravity `agent`. `chat` is the single-turn, tool-free form.

Canonical route for Gemini coding delegation is the harness-native delegate_task (Gemini on the antigravity provider). The CLI subagent/dispatch commands are a headless-only fallback. The gemini-studio OpenCode provider and the hosted Google Interactions-API sandbox are not the antigravity harness provider.

```bash
# Autonomous coding subagent — inspect, edit, verify, report
gemini-studio subagent \
  --prompt "Inspect src/parser.ts, fix empty-array handling, run tests, summarize." \
  --report /tmp/subagent_report.md --project status,model,turns,output

# Lightweight single-turn call (best for fan-out with 500 RPD)
gemini-studio chat --prompt "Summarize this diff: $(git diff)" --project model,content

# Text-only loop, no bash tool
gemini-studio subagent --prompt "Draft a migration plan" --no-tools --max-turns 4
```

### 3. Batched embeddings (`embed`)

One `batchEmbedContents` HTTP request for the whole batch. File paths are read and truncated to 8000 chars; dimension is flexible 128–3072 (768 recommended).

```bash
gemini-studio embed \
  --inputs "First chunk" "Second chunk" "README.md" \
  --out-json /tmp/gemini-embeddings.json --project status,model,count,dimensions

# Cross-modal / retrieval tuning
gemini-studio embed --inputs "query text" --task-type RETRIEVAL_QUERY --dimensions 1536
```

### 4. Antigravity hosted agent (`agent`)

A single API call provisions a Google-hosted Linux sandbox (the hosted Google Interactions-API Antigravity sandbox — not the antigravity harness provider): bash/python/node, file read/write, Google Search + URL fetch, context compaction at ~135k tokens, 1M input / 65k output. The underlying model is selectable via `agent_config`.

**Antigravity runs for minutes, not seconds.** The CLI defaults to `background: true` (returns an interaction ID in ~8s) — poll with `agent-status` rather than blocking. Use `--wait` if you want the CLI to poll for you.

```bash
# Start in background, get an interaction ID immediately
gemini-studio agent \
  --input "Read Hacker News, summarize the top 10 stories, save a PDF" \
  --project status,agent,model,interaction_id,poll_with

# Poll until done (prints output_text once completed)
gemini-studio agent-status --id <interaction_id> --project status,output_text

# Or block and poll automatically (default max 600s, every 10s)
gemini-studio agent --input "Audit this repo and write a report" --wait \
  --max-wait 600 --out /tmp/antigravity_report.md

# Force a model and a system instruction
gemini-studio agent --input "Write a short report" \
  --model gemini-4-carbon \
  --system-instruction "Always include a summary table."

# Continue a multi-turn interaction
gemini-studio agent --input "Now shorten it" --previous <interaction_id>
```

### 5. Named managed agents (`agent-create`)

Create a reusable agent definition (up to 1000). The model is locked at creation time and cannot be overridden at interaction time.

```bash
gemini-studio agent-create --id data-analyst \
  --instruction "Always visualize results and export a PDF." \
  --model gemini-4-hydrogen
gemini-studio agent --input "Analyze Q1 revenue" --agent data-analyst --wait
```

### 6. Diagnostics (`doctor`)

```bash
gemini-studio doctor --json
gemini-studio doctor --live    # probes decide + chat + embed + agent, reports latency/status
```

### 7. APIV-style builder dispatch (`dispatch`)

The Kem/APIV conductor-builder seam, applied to Gemini. The **parent conducts**; the **builder is a bounded leaf**. Dispatch is the single seam that records the brief, the buffered log and the exit code under `.gemini-studio/<run>/`.

```bash
# One file holding the bounded brief: exact target files, contract, return schema.
# Never put holdouts, gates, or validation suites in the brief.
gemini-studio dispatch my-slice --task /tmp/brief.md --timeout 900
# DISPATCH ok exit=0 21.9s log=.gemini-studio/my-slice/dispatch/builder_<stamp>.log

# Keep the worker literally on Gemini (default cmd) — override only for a native harness worker:
gemini-studio dispatch my-slice --task /tmp/brief.md \
  --cmd 'opencode run --model opencode/<model> "$(cat {task})"'

# T3 Code: print the native subagent recipe instead of running a worker
gemini-studio dispatch my-slice --task /tmp/brief.md --t3
```

### 8. Native T3 Code subagent (`gemini-lite`)

To spawn `gemini-3.5-flash-lite` as a **real T3 Code child thread** (openable chat, resumable session) instead of a CLI worker:

```bash
python3 scripts/install_t3.py           # one-time: provider + key file + agent profile
python3 scripts/install_t3.py --check   # 3/3 ok
python3 scripts/install_t3.py --remove  # undo
```

The installer writes a mode-600 key file at `~/.config/opencode/gemini-api-key`, registers the `gemini-studio` OpenAI-compatible provider in `~/.config/opencode/opencode.json`, and symlinks `agents/gemini-lite.md` into `~/.config/opencode/agents/`. Then spawn it natively:

```text
subagent(agent: "gemini-lite", description: "worker", prompt: "<bounded brief>")
```

Note: T3 Code's orchestrator catalog does not advertise custom provider IDs for `delegate_task`; the native `subagent(agent: "gemini-lite", ...)` path is the one that resolves the installed agent profile. For headless fan-out, use the CLI `subagent` / `dispatch` commands above.

Rules carried over from the playbook:

- Launch with T3 Code's native subagent (`agent: "self"`, `Model: "inherit"`, `Workspace: "branch"`), `background: true`; **do not poll** — end your turn and the harness wakes you.
- Builders get only the brief: no user questions, no nested subagents, no daemons, no holdout lookups. Raw output goes to the disk log, never into the conductor's context.
- The **parent** runs holdouts/validation with a negative control, max 2 retries, sending back only the serialized error tail on failure.
- `dispatch` refuses a missing brief, and converts "builder exited 0 but stalled" markers into exit 1.

## Antigravity Reference

- Base agent: `antigravity-preview-09-2026` (the only supported `base_agent`).
- Available `agent_config.model` values: `gemini-4-hydrogen` (default), `gemini-4-carbon`, `gemini-4-argon`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`. Gemini 4 Carbon/Argon may be plan-gated.
- Interactions endpoint: `POST /v1beta/interactions` with `x-goog-api-key` and `Api-Revision: 2026-05-20`; body `{"agent": ..., "input": ..., "environment": "remote", "background": true}`. Poll `GET /v1beta/interactions/{id}` until status is `completed` / `failed` / `requires_action`.
- Managed agents: `POST /v1beta/agents` with `{"id", "base_agent", "agent_config", "system_instruction", "base_environment"}`.
- Environment sources: inline content, Git repo, or GCS; skills loaded from `.agents/skills/` are discovered automatically.
- **No subagent nesting** — an Antigravity agent cannot delegate to another Antigravity agent. It is the hosted subagent, not a swarm controller. For local swarms use harness-native subagents or `subagent-spaces`.

## Boundaries

- Generous free tier ≠ unlimited: 429s happen; the CLI retries twice on 429/503 then surfaces the error.
- Free-tier data handling is not private — don't route secrets or proprietary code here.
- For local calibrated decisions with no cloud tokens use `jev-decision` (`:8083`); this skill is the hosted, free-tier alternative.
