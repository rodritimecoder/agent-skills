---
name: openrouter-free

description: >
  Use when a task needs hosted inference without spending paid quota — free-tier
  coding loops, batching several shell commands into one cloud request,
  embeddings, speech synthesis and bulk typed yes/no/score decisions — or when the
  local GPU is busy. Delegates autonomous coding subagent loops, compound bash
  batching, text embeddings and TTS to verified free OpenRouter endpoints (NVIDIA
  Nemotron Ultra/Lightning, Inception Mercury Decide, Fish Audio, LFM Embed) with
  Homelab priority and Gemini failover. Typed yes/no/score decisions only — NOT
  request routing or model selection (model choice is set per session by the harness). Needs
  OPENROUTER_API_KEY; not a paid-quota substitute.

compatibility: "Requires network access to openrouter.ai and an API key (OPENROUTER_API_KEY). The optional Gemini tier needs GEMINI_API_KEY."
allowed-tools: "Bash(openrouter-free:*) Bash(python3:*) Read Write"
---

# OpenRouter Free Multimodal & Subagent Skill (`openrouter-free`)

Use this skill to delegate self-contained coding loops, multi-command bash workflows, calibrated decisions, vector embeddings, and speech synthesis to verified zero-cost endpoints without exhausting primary frontier token quotas.

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Run `<command> --help`
for flags and exit codes; structured data goes to stdout, diagnostics to stderr.

- `scripts/or_agent.py` — OpenRouter Free Multimodal & Subagent CLI (Uber Protocol).

## Verified Free Endpoint Catalog (last-verified snapshot — 2026-11-23)

> **Snapshot only — not the live source of truth.** Free ids churn without notice; reconcile
> with `catalog --check` before relying on this list (see Catalog reconciliation below).
> Capabilities marked **[RETIRED]** were delisted upstream and are preserved with reasons in
> `catalog.json`'s `retired` array — never assume they are available. This snapshot was taken
> from the **full catalog** (`output_modalities=all`): 739 models / 110 zero-cost — 12 chat,
> 5 decide, 3 embed, 12 rerank, 4 TTS, plus 74 unclassified free candidates.

- **Reasoning (with reasoning_details)**: `recursive/flint-v1.0:free` (Recursive Flint) — still live
- **Reasoning & Code (Heavy)**: `nvidia/nemotron-3-ultra-550b-a55b:free` — still live
- **Fast Subagent Coding**: `nvidia/nemotron-3.5-lightning:free` — still live
- **General Free Router**: `openrouter/free` — still live
- **Calibrated Decisions (JEV)** — live: `respan/span-01-lite:free` (lite, noul-only), `respan/span-01-lite`, `perplexity/pplx-decider-flash-v1.3:free`, `perplexity/pplx-decider-v1.3:free`, `parallel/decisions-fast`. **[RETIRED — delisted 2026-11-23]**: `baseten/mammoth-1:free`, `baseten/elephant-1:free`, `inception/mercury-decide:free`.
- **Vector Embeddings** — live: `nvidia/nemotron-3.5-embed-1b:free`, `nvidia/nemotron-3.5-embed-8b:free`, `nvidia/nemotron-3-embed-1b:free`. **[RETIRED — delisted 2026-11-23]**: `liquid/lfm-2.5-embedding-350m:free`, `nvidia/llama-nemotron-embed-vl-1b-v2:free`.
- **Neural Reranking** — live: `cohere/rerank-5-fast`, `cohere/rerank-5-pro`, `nvidia/nemotron-3.5-rerank-8b:free`, `mongodb/rerank-3-lite`, `mongodb/rerank-3`, `qwen/qwen3-reranker-0.6b`, `qwen/qwen3-reranker-8b`, `mongodb/rerank-2.5-lite`, `mongodb/rerank-2.5`, `cohere/rerank-4-pro`, `cohere/rerank-4-fast`, `cohere/rerank-v3.5`. **[RETIRED — delisted 2026-11-23]**: `nvidia/llama-nemotron-rerank-vl-1b-v2:free`.
- **TTS Speech Audio** — live: `fish-audio/s2.1-pro-free:free`, `heygen/heygen-voice-1-turbo:free`, `google/lyria-3-pro-preview`, `google/lyria-3-clip-preview`. (The Lyria previews carry audio output in the full-catalog view; treat as live but verify.)
- **Retired note-taking / agentic chat**: `dots-studio/dots-3-note-preview:free`, `thinkingmachines/inkling:free` — **[RETIRED — delisted 2026-11-23]**.
- **Automatic Fallback**: Local Homelab -> Free High-Reasoning -> Dynamic Free -> Google AI Studio (`gemini-3.5-flash-lite` / `gemini-2.0-flash`)

## Catalog reconciliation

OpenRouter's free tier changes without notice, so the catalog is a living manifest
(`catalog.json`, alongside `scripts/`). The list above is only the last-verified snapshot; the
manifest is authoritative for the dynamic OpenRouter cascade: homelab (fixed) → manifest roles
(chat / decide / embed / rerank / tts) → Gemini (fixed).

**On every use of this skill, reconcile first** (read-only, spends no quota):

```bash
python3 scripts/or_agent.py catalog --check
```

- `--check` is read-only and exits non-zero on drift (new free models, delisted ids, or role
  changes). If it reports drift, **show the full report to the user** and do not mutate the
  manifest silently.
- Run `python3 scripts/or_agent.py catalog --apply` **only after the user approves** that
  report. `--apply` writes the manifest only: it adds healthy free models into their roles and
  moves dead ids to `retired` with a reason (`delisted` | `priced` | `probe_failed`), never
  hard-deleting history.
- `python3 scripts/or_agent.py catalog --probe` is **opt-in and spends inference quota** (it
  makes live calls to probe endpoint health). Run it only with explicit approval and
  `OPENROUTER_API_KEY` set; the catalog fetch itself is public.
- `CATALOG_PATH` overrides the manifest location for every `catalog` subcommand.
- `--json` emits the report as structured data; `--fixture <path>` forces offline catalog data
  for tests.

## Prerequisites
- `OPENROUTER_API_KEY`: Required (`sk-or-v1-...`).
- `GEMINI_API_KEY`: Optional fallback if OpenRouter free tiers hit rate limits.
- `HOMELAB_LITELLM_URL`: Optional local proxy to prioritize local hardware first.

---

## The Uber Protocol: Micro-Batching & Response Projection

1. **Compound Script Batching (`run_bash_batch`)**: Subagents execute ordered arrays of shell commands inside a single compound bash environment (`set -eo pipefail`). Commands share working directory context (`cd` sticks) and halt on fatal errors.
2. **Response Projection & Disk Buffering**: Never blast large embedding vectors or verbose subagent traces into primary LLM context. Use `--out`, `--project <fields>`, or `--jq <expr>` to buffer results to disk (e.g. `/tmp/`), keeping the main conversation lean.
3. **Canonical Executable**: `openrouter-free` in `~/.local/bin/openrouter-free`, symlinked from this skill's `scripts/or_agent.py`.

---

## CLI Usage Patterns

### 1. Diagnostic Health Check & Free Tier Telemetry (`doctor`)
Inspects live API key validity, daily free quota remaining (out of 1,000 requests), and local homelab fallback readiness:
```bash
# Pretty-printed health report
openrouter-free doctor

# Machine-readable JSON telemetry for automated agents
openrouter-free doctor --json

# Run live sub-second inference probe to verified free endpoints
openrouter-free doctor --live
```

### 2. Autonomous Coding Subagent (`agent`)
Runs a multi-turn subagent with compound command batching:
```bash
openrouter-free agent \
  --prompt "Inspect src/parser.ts, fix handling of empty arrays, run tests, and summarize." \
  --model "nvidia/nemotron-3.5-lightning:free" \
  --out /tmp/subagent_report.md
```

### 3. Single-Turn Code Review or Architecture Query (`chat`)
Fast, tool-free completion for diffs or second opinions:
```bash
openrouter-free chat \
  --prompt "Audit this git diff for memory leaks: $(git diff)" \
  --model "nvidia/nemotron-3-ultra-550b-a55b:free" \
  --project content
```

### 4. Typed Decisions (`decide`)
Typed, non-generative decisions via the JEV models (`baseten/mammoth-1:free` 27B, `baseten/elephant-1:free` 9B) and Mercury Decide, with optional field projection. Model choice is internal: the fast 9B handles simple/binary decisions, the 27B handles richer multi-option decisions. Full multi-question payloads are supported via `--questions-json`:
```bash
# Full response
openrouter-free decide \
  --query "Is this pull request safe to deploy immediately?" \
  --options "deploy_now" "needs_human_review" "block_build"

# Projected verdict and confidence only
openrouter-free decide \
  --query "Is 100 greater than 10?" \
  --options "yes" "no" \
  --project verdict,confidence

# Force a specific JEV model
openrouter-free decide --query "Is this urgent?" --model baseten/mammoth-1:free

# Multi-question typed decision (noul/choice/score) in one call
openrouter-free decide --query "Triage this ticket" --state "Help! My payouts have been failing for 3 days." \
  --questions-json '{"is_urgent":{"type":"noul","instructions":"Does this message convey urgency?","criteria":{"true":"Explicitly time-sensitive","false":"No urgency expressed"}},"department":{"type":"choice","instructions":"Which team should handle this?","criteria":{"billing":"Payments, invoicing, refunds","technical":"Bugs, outages, integrations","sales":"Pricing, upgrades, new accounts"}}}'
```

### 5. Batched Vector Embeddings (`embed`)
Embeds an array of strings or file contents in 1 single HTTP request with disk buffering:
```bash
openrouter-free embed \
  --inputs "First text chunk" "Second chunk" "README.md" \
  --out-json /tmp/embeddings.json
```

### 6. Text-to-Speech Generation (`tts`)
Generates speech audio from text using Fish Audio Free:
```bash
openrouter-free tts \
  --text "Subagent verification completed successfully. All tests passing." \
  --out /tmp/status.mp3
```
