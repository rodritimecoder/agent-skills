---
name: local-llm

description: "Query the local LLM: Inkling-2-Mini-GSQ-RCO IQ3_S on port 8080, a zero-cost, offline coder and writer served by the maya-ik2 engine on one RX 9060 XT. Use when the user says \"the local llm\", \"use the local model\", or \"write a python script\" with it, or wants drafting, refactors, long-form text, or any prompt that should not leave the machine — even when they never name the model. Also starts and health-checks the server when it is down. The full endpoint roster is model-layer; this skill is the :8080 coder itself."

compatibility: "Requires an AMD Radeon RX 9060 XT (gfx1200) with ROCm 10 and the maya-ik2 v1.1.84 HIP build in /home/rodri/build/maya-ik2, driven by serve/server.py. The server is NOT started by default: port 8080 is offline until launched with the skill's start command or /run/media/rodri/AI/sh/inkling-2-mini-gsq-iq3s.sh. Takes a few seconds to open the model; every expert stays resident in VRAM, so no host pool is pinned and the box's 30 GB of RAM is not the limit."
allowed-tools: "Bash(python3:*) Bash(local-llm:*) Bash(curl:*) Read"
---

> **Model layer:** the server behind this skill is registered in the `model-layer` skill (slot `:8080`) — launcher, weights files, health and quirks. Read it before starting, swapping or debugging the model. If it is down, the client starts it via `llama-rig up 8080` (`--no-autostart` skips).

# Local LLM — Inkling-2-Mini-GSQ-RCO IQ3_S (`local-llm`)

An OpenAI- and Anthropic-compatible `/home/rodri/build/maya-ik2/serve/server.py` on `:8080`, serving
**Inkling-2-Mini-GSQ-RCO IQ3_S (Uncensored)** — Thinking Machines' 26B looped MoE
through maya-ik2 **v1.1.84**: one RX 9060 XT, every expert **resident in VRAM**
(no pinned host pool), 131,072-token context, FP8 KV, the DSpark drafter, and
runtime refusal ablation from the quant's own direction bank (`--ablate`, weights
untouched). 39-46 tok/s plain, 42-55 tok/s with DSpark, ~0.8-1.2K tok/s prefill.
Images work: `maya-vision` reads them with the BF16 mmproj **on the CPU**, so the
encoder and its weights stay in RAM and cost no VRAM.

Use it when a task should cost nothing and stay offline. Pass `--fallback` to
route to OpenRouter Free or Gemini when the local server is down.

## Step map (D/P/H)

- [D] Doctor; start if down — `scripts/llm_client.py`
- [P] Draft prompt; pick profile, --out, --fallback routing
- [D] Chat on :8080 — `scripts/llm_client.py`
- [H] Confirm cloud fallback when reply must stay local

```
agent ──▶ scripts/llm_client.py ──▶ http://127.0.0.1:8080/v1/chat/completions
                                        └── serve/server.py ──▶ maya-ik2 (HIP, GPU 0, resident)
```

---

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Run `<command> --help`
for flags and exit codes; structured data goes to stdout, diagnostics to stderr.

- `scripts/llm_client.py` — local-llm — local LLM client (:8080).

## Discovery & workflow (omnicli codemode)

Drive this skill via omnicli Code Mode: one `codemode{code}` plan (QuickJS-WASM) calling known tools as `await tools.*`.
Discover in-plan with `searchTools(q)` / `api(...)` and read contracts with `describeTool(name)` / `describeNamespace(name)`.
See `orchestration/omnicli/SKILL.md`.

## Quickstart

```bash
# Is it up?
python3 scripts/llm_client.py doctor

# Ask something
python3 scripts/llm_client.py "write a bash function that retries a command"

# Bring it up first (opens the engine in ~10-25s)
python3 scripts/llm_client.py start

# Offline? Borrow a cloud model for this call only
python3 scripts/llm_client.py "refactor this" --fallback
```

`chat` is the default subcommand — the bare form above is equivalent to
`python3 scripts/llm_client.py chat "…"`.

---

## Keeping output out of the context window

Long generations are where a context window goes to die. Every call can be
buffered and projected:

| Flag | Effect |
| :--- | :--- |
| `--out FILE` | write the full reply to disk; stdout gets a one-line confirmation |
| `--json` | wrap the reply as `{"content": …, "model": …}` |
| `--project content` | emit only the listed JSON fields (implies `--json`) |
| `--stream` | stream tokens to stdout as they arrive |

```bash
# full essay on disk, nothing in context
python3 scripts/llm_client.py "explain ROCm FP4 quantization" --out /tmp/essay.md

# machine-readable, one field
python3 scripts/llm_client.py "return a JSON list of 5 test names" --json --project content
```

Prefer `--out` for anything longer than a paragraph: you can `grep` the file
afterwards and read only the lines that matter.

---

## Quick reference

| Subcommand | Purpose |
| :--- | :--- |
| `chat PROMPT` | send a prompt (default when the first arg is not a subcommand) |
| `doctor` | report endpoint, process state, and how to start the server |
| `start` | launch the server in the background via the configured launcher |

| `chat` flag | Default | Meaning |
| :--- | :--- | :--- |
| `--system TEXT` | — | system instruction prepended to the prompt |
| `--temp FLOAT` | `0.7` | sampling temperature |
| `--stream` | off | stream tokens |
| `--out FILE` | — | buffer the reply to disk |
| `--json` / `--project` | off | structured output, selective fields |
| `--fallback` | off | use a cloud model if `:8080` is offline |

---

## Files

| Path | Purpose |
| :--- | :--- |
| `scripts/llm_client.py` | the client — chat, doctor, start |
| `config.json` | endpoint, model name, launcher path, sampling defaults |

`config.json` is read from the skill root (`SKILL_DIR/config.json`), so the
server can be moved to another port by editing one file.

---

## Gotchas

- **`:8080` is not running by default.** `doctor` is the cheap way to find out;
  a failed call costs nothing but a wasted process spawn.
- **`:8080` is loopback-only.** `ports.json` defaults to `expose: loopback`
  and the `:8080` slot carries no `serve`/`funnel` exposure (no tailnet
  surface in `CONTEXT.md`); call it on `127.0.0.1` only. Check `doctor`
  before assuming the local server is healthy.
- **The `start` command detaches.** It returns before the model is loaded;
  poll `doctor` rather than the first request.
- **`--fallback` is per call.** It does not start the local server, and the
  reply comes from a remote model — say so if the caller needs provenance.
- **VRAM is the limit now, not RAM.** Every expert is resident on one card, so
  the 30 GB of host memory is no longer needed for a 14.7 GiB pool — that was
  the UD-Q4_K_XL candidate's problem. At 131072 context with DSpark the card is
  ~16.9 of 17.1 GB used; `DRAFT=off` frees ~0.9 GB and loses only the drafter's
  code gain. GPU 1 stays free for the aux slots, and `llm-aux` on `:8091` can now
  co-run. Vision headroom: 131072 + DSpark leaves ~0.1 GB (no room for a GPU
  projector), 65536 + DSpark leaves 1.22 GB (mmproj BF16 is 0.64), and the
  two-card layout leaves several GB on GPU 0. Sizing the expert cache
  (`CACHE_GB`/`--cache-gb`) does NOT reserve VRAM: at 131072 a 9 GiB cache still
  filled the card (16.96 GB), dropped the drafter, and ran 36.9 / 39.0 / 37.4
  tok/s — worse than resident on both counts.
- **Thinking follows the model's own default.** With no level named the server
  reports `auto` (the template's 0.9, "high"); send
  `chat_template_kwargs: {"enable_thinking": false}` or `reasoning_effort:
  "none"` when you want the answer with no reasoning segment.
- **Stopping is fast.** With no host pool to release the engine exits in a few
  seconds (`llama-rig down llm` is fine).
- **Context ceiling.** KV is FP8 or FP16 only (`IK2_KV=fp8|f16`) — there is no
  q4_0 KV here. 131072 is the largest context that stays resident on ONE card at
  IQ3_S. **262144 works over two cards**: the `262k` candidate launcher
  (`inkling-2-mini-gsq-iq3s-262k.sh`) runs `--gpus 2` with `IK2_TWO=1`, putting
  all experts on GPU 1 and dense + KV on GPU 0 — 34.8 / 35.8 / 31.1 tok/s
  (prose / code-new / code-edit), 10.8 + 9.9 GB, drafter not loaded at that size.
  Upstream calls the AMD two-GPU split untested (`IK2_UNSUPPORTED=1`); greedy
  ids matched the single-card run here. Two cards at 131072 are *slower* than one
  (36.7 / 47.2 / 38.4 vs 41.8 / 55.5 / 48.2) because every expert fetch crosses
  the cards, so use the 262k candidate only when you need the context.
- **LoRA adapters are not supported here.** maya-ik2 has no `--lora` path (engine and server alike), so an
  adapter GGUF cannot be attached to the :8080 model. The current Pi workaround is the
  `inkling-pi-iq3s-vulkan.sh` candidate (`Inkling-2-Mini IQ3_S + Pi adapter`, alias `inkling-pi`, per
  `ports.json`): llama.cpp Vulkan with the harness-hub pi-adapted LoRA, measured 2026-12-08 on one card —
  llama-bench pp512 898.3 / tg128 45.6 without the adapter; 64k ctx live 42.0 t/s bare, 39.1 t/s with the
  adapter at 11.9 GiB; 131k ctx with adapter 13.2 GiB / 39.2 t/s. It supersedes the old kaisers s034 adapter
  (rank 16, 12.3 t/s). Sampling follows the adapter card: temp 1.0, top_p 1.0, top_k 0, reasoning effort
  `minimal`.
- **Pi / agent sampling.** `PROFILE=pi` gives temperature 1.0, top_p 1.0, no top_k and thinking at
  `minimal` (the template's 0.1). `min_p` and the repetition penalties in the Pi recipe still do not exist
  in this engine, so `min_p 0` / `repeat 1` are implied.
- **Sampling profiles (launcher default).** The launcher picks a set with `PROFILE` (verified in
  `launchers/inkling-2-mini-gsq-iq3s.sh`). `agent` (the default) and `pi` are the
  model's own recipe — temperature 1.0, top_p 1.0, no top_k, thinking at `minimal` (the template's 0.1);
  `rp` is 1.05 / 0.98 with thinking off; `raw` is 1.0 / 1.0 with thinking off. `TEMP`, `TOP_P`, `TOP_K`
  and `EFFORT` override any profile. The engine implements only temperature, top_p and top_k: `min_p`
  and the repetition penalties in that recipe cannot be expressed, so `min_p 0` / `repeat 1` are implied.
  The server's `/health` prints `reasoning_effort: none` while `minimal` is in force — its display map has
  no name for Inkling's 0.1 (the log says "none (the config says minimal)"); the template still receives
  `minimal`, which is why a plain request thinks briefly instead of fully.
- **Client sampling defaults (not launcher `PROFILE`).** The client defaults are temperature 0.7
  (`--temp` in `scripts/llm_client.py`, `config.json`) and top_p 0.95 (`config.json`); the client has no
  `--top-k` flag and `config.json` sets no `top_k`, so the former top_k 20 claim is stale and removed.
  For the launcher's `rp` (1.05 / 0.98, no top_k, thinking **off**) and `raw` (1.0 / 1.0, thinking off)
  profiles: RP and raw think off because this model spends its whole budget in
  the reasoning segment at any effort level (effort `low`, 700 tokens → 2 364 chars of reasoning, 0 of
  answer). `TEMP`, `TOP_P` and
  `TOP_K` override any profile. Only those three reach maya-ik2: `min_p` and the repetition /
  frequency / presence penalties are forwarded by the server and dropped by the engine, so setting
  them here changes nothing (use `:8091`, a llama.cpp server, when penalties matter).
- **Images run on the CPU.** `maya-vision` (built at
  `<maya>/build-vision-inkling2loop`, b12590-style source `212c547fe` with
  `MAYA_VISION_FULL=ON`) holds the mmproj in host RAM (`"vision": {"gpu": false,
  "resident": true}`). Encoder time follows the image's token count, ~9-10 ms a
  token: 800x600 = 327 tok = 3.6 s, 1280x800 = 667 tok = 6.0 s; the same picture
  again is served from the embedding cache in ~0.9 s. `VISION_GPU=true` needs a
  Vulkan-enabled `maya-vision` build (this one has no GPU backend, and with it
  set the encoder measured slower, 10.3 s).
  Decode is unchanged (~42 tok/s). The encoder needs the text GGUF for its vocab
  and IQ3_S is `inkling2_loop`, so the pinned llama.cpp and tag `b12590` both
  refuse it — that is why the build points at the `212c547fe` checkout, which
  also carries `tools/mtmd/models/inkling2v.cpp`.
