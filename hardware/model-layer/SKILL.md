---
name: model-layer
description: "The model layer of this machine: every local model server — llm (:8080), audio (:8081), ocr (:8082), decision (:8083/:8089), embed (:8084), raon (:8085), rerank (:8086), audio-cpu (:8087), llm-aux (:8091) — with its launcher script, weights files, health check, quirks and the skills that consume it, plus the llama-swap rig (:8000) via llama-rig. Use this skill when you need to start, stop, swap, debug or health-check a local model server, or before writing code that calls one — MUST READ first. Also the place for capacity questions — whether a candidate or a context size (262k, 16GB card) fits the VRAM budget, what is resident, or what to evict. The roster is generated from ports.json; a model swap edits the manifest and re-renders — never this file."
metadata:
  bins: llama-rig
allowed-tools: "Bash(llama-rig:*) Bash(python3:*) Bash(ports.py:*) Read"
---

# model-layer — the machine's model roster

One fact, one owner. This file is a **view**, not a source: everything between
the markers is generated from `ports.json` and the in-repo launcher copies by
`python3 ports.py render --write`. **Never hand-edit the roster below.** If it
disagrees with the machine, the manifest or a launcher is wrong — fix that and
re-render. `ports.py check` (run by `sync-skills`) fails on roster drift from
the manifest; missing candidate weights are warnings (`check` exits 0 with
warnings — 14 warnings at last verify, 2026-12-10).

Candidate structured fields (`id`, `kind`, `ctx`, `gpu`, plus optional
`aliases`, `swap`, `pi`) live in `ports.json` next to each candidate. After
editing candidate fields on slots 8080/8091, also run
`hardware/model-layer/scripts/render_local_models.py`, which renders pi's
local providers (orchid-pi `agent/models.json`, from candidates carrying a
`pi` block) and the GENERATED `:8080` llm block in
`hardware/model-layer/config/llama-swap.yaml` (launcher-delegated entries;
everything outside the markers is hand-kept). `--check` exits 1 on drift.
Validate swap edits with `llama-swap -validate -config <yaml>`; that proves
syntax only — `ports.py check` proves the swap matrix still resolves.

## Step map (D/P/H)

- [D] Health/ensure slot — `scripts/llama_rig.py`
- [D] Start/swap/evict via rig — `scripts/llama_rig.py`
- [P] Swap model via manifest ports.py; review stale mentions
- [H] Approve model swap and VRAM evictions

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Run `<command> --help`
for flags and exit codes; structured data goes to stdout, diagnostics to stderr.

- `scripts/llama_rig.py` — llama_rig.py — Smart GPU VRAM, Port Switcher & llama-swap Controller.

## Discovery & workflow (omnicli codemode)

Drive this skill via omnicli Code Mode: one `codemode{code}` plan (QuickJS-WASM) calling known tools as `await tools.*`.
Discover in-plan with `searchTools(q)` / `api(...)` and read contracts with `describeTool(name)` / `describeNamespace(name)`.
See `orchestration/omnicli/SKILL.md`.

## How to use this skill

- **Find your server** in the roster table, then read its per-slot section:
  launcher, weights files, API, health check, quirks, and which skills use it.
- **Start it** with the launcher shown (volume `sh/`, in-repo copy
  `launchers/`), or prefer the owning skill's CLI where one exists
  (`ocr server start --engine lighton`, `audiocpp-asr`, …).
- **Health:** trust `omnicli status` over an open port — `tailscale serve`
  holds a listener even when the backend is dead.
- **Read the quirks line before integrating.** Some models answer in
  `reasoning_content` instead of `content`; the embed slot's dimension must
  match the index; decision models are not chat models.
- **Swap a model** — one command, downstream everywhere:
  1. `python3 ports.py swap <slot> --model "NAME" --quant "..." --chat <path.gguf> --mmproj <path.gguf> [--note "quirks"]`
     — supersedes the old record (single-candidate slots rename in place, history
     in the notes; multi-candidate slots retire the old candidate), repoints the
     launcher's weights in `launchers/` and volume `sh/`, re-renders every
     generated surface (this roster, both AGENTS.md, docs tables, the port
     registry), and runs `ports.py check`.
  2. Review the stale-mentions report it prints — prose still naming the old
     model across skills and docs — then re-run with
     `--rename "OLD=NEW"` to rewrite those, or fix them by hand where the old
     name is a historical benchmark attribution.
  3. `sync-skills --push` (refuses to ship if the check failed).

  `--dry-run` prints the whole plan and writes nothing.

## The rig — llama-swap (:8000)

Beyond the slots sits the swapping rig, operated by `llama-rig`
([scripts/llama_rig.py](scripts/llama_rig.py), config in [config/](config/)):

- **`:8000` llama-swap** — a Go model-swapping proxy. One model is pinned (the
  llm slot's king holds the VRAM); auxiliary models are evicted and restored on
  demand. Start/inspect/stop with `llama-rig llama-swap-up | llama-swap-status
  | llama-swap-down`; it watches [config/llama-swap.yaml](config/llama-swap.yaml).
  It fronts **chat-completions models only** — `/v1/embeddings`, `/v1/rerank`,
  `/v1/audio/*`, `/ocr/pipeline` and `/v1/systemone` stay direct slots, because a
  router fits a uniform contract with many candidates, not a "type".
  `llama-swap -validate` only proves the file parses; `ports.py check` proves every
  model's weights exist and the swap matrix resolves.
- **Headroom & Dynamic Swapping:** `llama-rig status` (VRAM + every slot's state),
  `llama-rig up <slot|port> [candidate]` (or `swap`), `llama-rig down <slot|port>` (or `kill`),
  and `llama-rig evict-all` (free every non-pinned port to reclaim headroom). Target
  can be a slot id (`ocr`, `asr`, `decision`, `llm`), an alias, a numeric port, or any
  registered candidate by model or launcher name (`up valen`,
  `up embed embeddinggemma-2`). `--dry-run` prints the resolved launch plan and
  starts nothing. Caveat: rig down escalates SIGTERM→SIGKILL after 3 s (`scripts/llama_rig.py`) — never `kill -9` manually; the fallback can hard-kill the :8080 maya-ik2 backend (see ports.json candidate note).
- **Idempotent bring-up — `llama-rig ensure`:**
  `llama-rig ensure <slot|port|alias> [--timeout N] [--json]` resolves the target
  with the same `_find_slot` / `resolve_launch` helpers, then probes **HTTP health
  on loopback** (`http://127.0.0.1:<port>/health` — not just an open TCP port,
  because `tailscale serve` holds a listener for a dead backend). If already
  ready it does nothing (`started: false`). If down it runs the normal `up`/`swap`
  start path, polls health until `--timeout` (default **30 s**), then leaves the
  slot **warm** — it never auto-stops. `--json` emits exactly one line:
  `{"slot": "<id>", "port": "<port>", "status": "ready"|"unavailable", "started": <bool>, "waited_ms": <int>}`.
  Exit code is **0** when `status` is `ready`, **1** when `unavailable` (an
  unresolvable target also exits 1 and still emits the JSON shape, with
  `port: null`). Without `--json`, output is one short human line. `ensure` is
  registered in `llama-rig --omni-schema`.
  **omnicli and the vault's `vault_mine.py` now call `llama-rig ensure`** as their bring-up
  primitive, so consumers stop duplicating probe/start/wait logic — point new
  callers here instead of reimplementing it.
- **Manifest first:** the tool reads `ports.json` (every candidate) and treats
  `port_registry.json` as a rendered cache. Starting a non-default candidate never
  rewrites the manifest: it prints the divergence and the `ports.py swap` command
  that would persist it.

The rig is `infra` in `ports.json` (owned by this skill); the slots above are
the models it swaps. Note: `qwen3.6-35b` is backed by the Hermes MTP MXFP4 weights on the AI volume.

- **The `llama-server` binaries behind the rig** (`server_upstream_vulkan` in
  [config/llama-swap.yaml](config/llama-swap.yaml)) are tracked by the separate
  [llama-build](../llama-build/SKILL.md) skill — see it before updating or
  rebuilding llama.cpp or checking whether a build is stale. This skill still
  owns the slot roster; llama-build only reads the config path.

## Rules

- The roster is generated; the manifest is the truth and the disk is the floor.
- A skill that uses a model points here via a `Model layer:` line in its
  SKILL.md, and names the slot in its `compatibility` string.
- Adding a consumer or a slot is a `ports.json` edit (`consumers` map), not a
  prose edit.

<!-- ports:begin -->
| Slot | Port | Alias | Default launcher | Model | Weights | Used by |
|---|---|---|---|---|---|---|
| `llm` | `:8080` | `inkling-unbound` | `inkling-2-mini-gsq-iq3s.sh` | Inkling-2-Mini-GSQ-RCO-IQ3_S (Uncensored) (IQ3_S, GSQ-RCO experts + runtime refusal ablation (--ablate)) | `/home/rodri/models/alesha-pro/Inkling-2-Mini-GSQ-RCO/Inkling-2-Mini-GSQ-RCO-IQ3_S.gguf`<br>`/home/rodri/models/alesha-pro/Inkling-2-Mini-GSQ-RCO/refusal-directions/Inkling-2-Mini-GSQ-RCO-IQ3_S-refusal-direction.gguf`<br>`/home/rodri/models/alesha-pro/Inkling-2-Mini-GSQ-RCO/dspark-Inkling-2-Mini-Q8_0.gguf`<br>`/home/rodri/models/alesha-pro/Inkling-2-Mini-GSQ-RCO/mmproj-Inkling-2-Mini-BF16.gguf` | local-llm, omnicli |
| `audio` | `:8081` | `local-audio-audiocpp` | `run-audiocpp.sh` | nemotron-asr | — | audiocpp |
| `audio-cpu` | `:8087` | `local-audio-kitten2` | `run-audiocpp-kitten2-cpu.sh` | cohere-asr (Q8_0 (Nano 450M)) | — | — |
| `decision` | `:8083` | `local-decide` | `h2o.sh` | h2o-lightning-4b (Q5_K_M (stock) + mmproj F16) | — | jev-decision, decision-model, frontend-uat, omnicli |
| `decision-aux` | `:8089` | `local-decide-aux` | `imajev-decider.sh` | Imajev-4B (Q4_K_M + mmproj f16) | `models/mindchain/imajev-4b-GGUF/imajev-4b-Q4_K_M.gguf`<br>`models/mindchain/imajev-4b-GGUF/imajev-4b-mmproj-f16.gguf` | jev-decision |
| `ocr` | `:8082` | `local-ocr` | `lighton-ocr.sh` | LightOnOCR-3-0.8B (Q4_K_M + mmproj q8_0) | `models/prithivMLmods/LightOnOCR-3-0.8B-GGUF/LightOnOCR-3-0.8B.Q4_K_M.gguf`<br>`models/prithivMLmods/LightOnOCR-3-0.8B-GGUF/LightOnOCR-3-0.8B.mmproj-q8_0.gguf` | ocr-cli, doc-layout, canvas-cli |
| `embed` | `:8084` | `local-embed-bge` | `bge-small.sh` | bge-small-en-v1.5 (f16) | `models/unsloth/bge-small-en-v1.5-GGUF/bge-small-en-v1.5-f16.gguf` | kem-graph-memory, semantic-cache |
| `rerank` | `:8086` | `local-rerank-bge` | `bge-reranker-v2-m3.sh` | bge-reranker-v2-m3 (Q4_K_M) | `models/sabafallah/bge-reranker-v2-m3-Q4_K_M-GGUF/bge-reranker-v2-m3-q4_k_m.gguf` | — |
| `llm-aux` | `:8091` | `local-llm-aux` | `lfm3-1.7b-uncensored.sh` | LFM3-1.7B-Uncensored-AD (Q4_K_M) | `models/AtomicChat/LFM3-1.7B-Uncensored-GGUF/LFM3-1.7B-Uncensored-AD-Q4_K_M.gguf`<br>`models/harness-hub/LFM3-1.7B-pi-GGUF/LFM3-1.7B-harbor-pi-lora-F16.gguf` | — |
| `raon` | `:8085` | `local-raon-nano` | `raon-nano-official-mtp.sh` | Raon-1 nano (official) (Q8_0_MTP) | `models/KRAFTON/Raon-1-nano-gguf/raon-1-nano-Q8_0_MTP.gguf` | — |
| `avalon` | `:8090` | `avalon` | `sh/avalon-server.sh` | Qwen4-35B-A3B-Avalon (IQ4K hybrid + MTP Q8_0) | `/home/rodri/Avalon-models/Qwen3.8-Flash-Next-Avalon-GGUF/Qwen4-35B-A3B-Avalon-IQ4K-00001-of-00003.gguf`<br>`/home/rodri/Avalon-models/Qwen3.8-Flash-Next-Avalon-GGUF/mtp-Qwen4-35B-A3B-shared-Q8_0.gguf`<br>`/home/rodri/Avalon-models/Qwen3.8-Flash-Next-Avalon-GGUF/Qwen3.8-Flash-Next-Avalon-IQ3KS-00001-of-00033.gguf`<br>`/home/rodri/Avalon-models/Qwen3.8-Flash-Next-Avalon-GGUF/MTP/mtp-Qwen3.8-Flash-Next-shared-IQ3K-IQ4NL-FR65k.gguf` | — |

### `:8080` llm — `inkling-unbound`

- **Role:** Primary generative LLM — chat, code, long-form writing, agent calls
- **Service:** maya-ik2 (ROCm/HIP, resident) + serve/server.py
- **Start:** `inkling-2-mini-gsq-iq3s.sh` (volume `sh/`; in-repo copy `launchers/inkling-2-mini-gsq-iq3s.sh`)
- **Health:** `curl -s http://127.0.0.1:8080/health`
- **API:** `/v1/chat/completions`
- **Owner:** `local-llm` · **Used by:** local-llm, omnicli
- **Weights:** `/home/rodri/models/alesha-pro/Inkling-2-Mini-GSQ-RCO/Inkling-2-Mini-GSQ-RCO-IQ3_S.gguf` · `/home/rodri/models/alesha-pro/Inkling-2-Mini-GSQ-RCO/refusal-directions/Inkling-2-Mini-GSQ-RCO-IQ3_S-refusal-direction.gguf` · `/home/rodri/models/alesha-pro/Inkling-2-Mini-GSQ-RCO/dspark-Inkling-2-Mini-Q8_0.gguf` · `/home/rodri/models/alesha-pro/Inkling-2-Mini-GSQ-RCO/mmproj-Inkling-2-Mini-BF16.gguf`
- **Quirks:** maya-ik2 v1.1.84 on ONE RX 9060 XT: experts stay RESIDENT in VRAM (path=resident, no pinned host pool), so the box's 30 GB RAM is no longer the limit and the DSpark drafter can run.
- **Candidates:** `Qwen3.6-35B-A3B-Uncensored-Genesis-Hermes-MTP` (MXFP4 experts (FFN 1-38) + Q8_0, MTP draft, retired) · `Clover-35B-A3B-Preview` (Q4_K_M, retired) · `SenseNova-Loop-9B-abliterated` (Q4_K_M + DFlash drafter-2 Q4_K_M, retired) · `Qwen3.8-27B-GSQ-RCO + DFlash2 draft` (IQ3_XXS target, Q4_K_M draft, candidate) · `Swift-1.5-Qwen3.8-27B-heretic` (IQ3_XXS + MTP draft, retired) · `Qwen3.8-27B-Uncensored-HauhauCS-Aggressive` (Q4_K_P, candidate) · `Qwen3.8-27B-Aggressive + Pi LoRA` (Q4_K_P + F16 adapter (alpha 64), candidate) · `Gemma4-26B-A4B-QAT-Uncensored-HauhauCS-Balanced [gemma4-26b-a4b-qat-uncensored-hauhaucs-balanced]` (Q4_K_M, legacy) · `Gemma4-26B-A4B-QAT-Uncensored-HauhauCS-Balanced [gemma-nothink-official]` (Q4_K_M, legacy) · `Gemma4-26B-A4B-QAT-Uncensored-HauhauCS-Balanced [gemma-rocm-split]` (Q4_K_M, legacy) · `Gemma4-26B-A4B-QAT-Uncensored-HauhauCS-Balanced [gemma-vulkan-layer]` (Q4_K_M, legacy) · `Vesper-26B-A4B-Nocturne` (i1-Q4_K_M_hb16, candidate) · `Qwen3.6-35B-A3B-MTP` (UD-Q3_K_M, retired) · `ThinkingCap-Qwen3.6-27B` (Q4_K_M + f16 mmproj, retired) · `Inkling-2-Mini` (UD-Q3_K_XL (no draft, no mmproj), candidate) · `llama-router (multi-model multiplexer)` (n/a — presets live in hardware/model-layer/config/llama-router.ini, candidate) · `Inkling-2-Mini-Unbound-v2` (UD-Q4_K_XL (NVFP4 experts, Unbound v2 finetune), current) · `Inkling-2-Mini-GSQ-RCO-IQ3_S (Uncensored)` (IQ3_S, GSQ-RCO experts + runtime refusal ablation (--ablate), current) · `Inkling-2-Mini-GSQ-RCO-IQ3_S 262K (two-GPU split)` (IQ3_S, experts on GPU 1, dense + FP8 KV on GPU 0, candidate) · `Inkling-2-Mini IQ3_S + Pi adapter` (GSQ-RCO IQ3_S (3.50 bpw, 11.43 GB) + harness-hub pi-adapted LoRA (rank 32, 26.8 MB), candidate) · `Qwen4-35B-A3B-UD-Q4_K_XL` (UD-Q4_K_XL, split 1/2 weights 24.7 GB + engram 11.5 GB, candidate) · `Qwen4-35B-A3B + Pi-Agent LoRA` (GSQ-RCO IQ3_XXS (3.25 bpw, 15.54 GB) + F16 GGUF adapter (r=32, alpha=64, 108 MB), candidate) · `clairic-flash` (Q4_K_M + BF16 mmproj, candidate) · `qwen4-35b-a3b-gsq-rco-iq3_xxs (Strata)` (IQ3_XXS + MTP draft (Strata HIP engine), candidate) · `Strata Compact Qwen4-35B-A3B (packaged Strata, pi local-rp-big)` (Strata packaged engine + MTP spec, 131k ctx, candidate) · `Qwen4-35B-A3B QUASAR Q4_K_M (Strata)` (QUASAR-QAT Q4_K_M GGUF + Q8_0 patch for 3 mixed gate/up layers + in-file MTP blk.40, candidate)

### `:8081` audio — `local-audio-audiocpp`

- **Role:** Speech-to-text, text-to-speech, forced alignment, voice cloning
- **Service:** audio.cpp 0.9.8 (Vulkan)
- **Start:** `run-audiocpp.sh` (volume `sh/`; in-repo copy `launchers/run-audiocpp.sh`)
- **Health:** `curl -s http://127.0.0.1:8081/health`
- **API:** `/v1/audio/*`
- **Owner:** `audiocpp` · **Used by:** audiocpp
- **Quirks:** server.json registers 14 GGUFs; models load lazily, max_loaded_models keeps 3 warm 40 locales; streaming live transcription endpoint.
- **Candidates:** `nemotron-asr` (, current) · `kokoro-v1.0` (, current) · `qwen3-forced-aligner` (, current)

### `:8087` audio-cpu — `local-audio-kitten2`

- **Role:** CPU audio server: Cohere Transcribe 2 Nano streaming ASR + Kokoro/Supertonic/Kitten TTS (0 VRAM)
- **Service:** audio.cpp 0.9.8 CPU portable
- **Start:** `run-audiocpp-kitten2-cpu.sh` (volume `sh/`; in-repo copy `launchers/run-audiocpp-kitten2-cpu.sh`)
- **Health:** `curl -s http://127.0.0.1:8087/health`
- **API:** `/v1/audio/speech`
- **Owner:** `audiocpp` · **Used by:** —
- **Quirks:** Cohere Transcribe 2 Nano Q8_0 (450M) streaming ASR on CPU is the orchid voice-input default (language tag must be primary subtag, e.g. en); Kokoro + Supertonic TTS also registered here for CPU use, Kitten TTS 2 (ternary, idle_unload_ms=600000) retained. Separate port from :8081 because audiocpp_server has one top-level backend and :8081 stays on Vulkan for nemotron-asr/kokoro GPU TTS. Cohere Transcribe 2.0 Nano streaming ASR on CPU (family cohere_asr2); orchid voice-input default ASR via server-cpu.json.
- **Candidates:** `cohere-asr` (Q8_0 (Nano 450M), current) · `Kitten-TTS-2-TQ2_1` (TQ2_1 (ternary CPU-only), current) · `kale-nano` (F32, current) · `kale-tiny` (F32, current)

### `:8083` decision — `local-decide`

- **Role:** The decision engine slot - bool / choice / score primitives
- **Service:** h2o-serve v2 shim on pinned llama-server b11773 (Vulkan)
- **Start:** `h2o.sh` (volume `sh/`; in-repo copy `launchers/h2o.sh`)
- **Health:** `curl -s http://127.0.0.1:8083/health`
- **API:** `/v1/systemone (calibrated; box via v2 shim); vision via mmproj`
- **Owner:** `jev-decision` · **Used by:** jev-decision, decision-model, frontend-uat, omnicli
- **Quirks:** v2.0 stock Q5_K_M + mmproj F16 served by the v2 h2o-serve shim on pinned llama.cpp 7e3eeee0 (build b11773, Vulkan). vision projector attached
- **Candidates:** `h2o-lightning-4b` (Q5_K_M (stock) + mmproj F16, current) · `Valen-Decision-1.5-0.8B` (Q5_K_M + vision Q8_0, candidate) · `Valen-Decision-1.5-0.8B-int4` (Q4_K_M (stock llama.cpp) + fp32 MixerHead, candidate) · `gliclass-v4-edge` (Q8_ONNX (617 MB) / FP32_ONNX (1.68 GB), candidate) · `GLiDE-0.4B` (Q8_0 (421 MB) + readout bf16 (522 KB), candidate) · `pplx-decider-flash-v1.2` (Q4_K_M + mmproj F16, retired) · `vllm-d3-mini` (Q4_K_M + mmproj Q8_0, candidate)

### `:8089` decision-aux — `local-decide-aux`

- **Role:** Secondary decision engine — Imajev-4B chat path, or letter/readout with READOUT=1
- **Service:** llama-server (Vulkan)
- **Start:** `imajev-decider.sh` (volume `sh/`; in-repo copy `launchers/imajev-decider.sh`)
- **Health:** `curl -s http://127.0.0.1:8089/health`
- **API:** `/v1/chat/completions (readout driven by the pplx-decider client)`
- **Owner:** `jev-decision` · **Used by:** jev-decision
- **Weights:** `models/mindchain/imajev-4b-GGUF/imajev-4b-Q4_K_M.gguf` · `models/mindchain/imajev-4b-GGUF/imajev-4b-mmproj-f16.gguf`
- **Quirks:** Supersedes the OneJev1.5-4B occupancy of this port. Not the primary decision API — :8083 remains the one clients should call; this slot exists for A/B work and for a second opinion while :8083 is held by another candidate. Qwen3.5-4B with a merged LoRA decision adapter, restored to the :8089 fallback slot it occupied during the ImageJevBench A/B against pplx on :8083. vision projector attached

### `:8082` ocr — `local-ocr`

- **Role:** Documents, PDFs and slides — fast prefill, high-throughput markdown
- **Service:** llama-server (Vulkan)
- **Start:** `lighton-ocr.sh` (volume `sh/`; in-repo copy `launchers/lighton-ocr.sh`)
- **Health:** `curl -s http://127.0.0.1:8082/health`
- **API:** `/v1/chat/completions`
- **Owner:** `ocr-cli` · **Used by:** ocr-cli, doc-layout, canvas-cli
- **Weights:** `models/prithivMLmods/LightOnOCR-3-0.8B-GGUF/LightOnOCR-3-0.8B.Q4_K_M.gguf` · `models/prithivMLmods/LightOnOCR-3-0.8B-GGUF/LightOnOCR-3-0.8B.mmproj-q8_0.gguf`
- **Quirks:** thinking variant — OCR output arrives in reasoning_content.

### `:8084` embed — `local-embed-bge`

- **Role:** Vector embeddings for RAG and semantic caching
- **Service:** llama-server (Vulkan)
- **Start:** `bge-small.sh` (volume `sh/`; in-repo copy `launchers/bge-small.sh`)
- **Health:** `curl -s http://127.0.0.1:8084/health`
- **API:** `/v1/embeddings`
- **Owner:** `kem-graph-memory` · **Used by:** kem-graph-memory, semantic-cache
- **Weights:** `models/unsloth/bge-small-en-v1.5-GGUF/bge-small-en-v1.5-f16.gguf`
- **Quirks:** THE ONE SLOT WHERE DIMENSION MATTERS. Indexes must record which candidate built them; see rag.db meta table. DEFAULT.
- **Candidates:** `bge-small-en-v1.5` (f16, current) · `embeddinggemma-2` (Q8_0 + mmproj Q8_0, alternate) · `qwen3-embedding` (Q8_0, alternate) · `nemotron-embed` (Q4_K_M, alternate) · `bge-m3` (Q8_0, alternate)

### `:8086` rerank — `local-rerank-bge`

- **Role:** Cross-encoder reranking for retrieval/search
- **Service:** llama-server (Vulkan)
- **Start:** `bge-reranker-v2-m3.sh` (volume `sh/`; in-repo copy `launchers/bge-reranker-v2-m3.sh`)
- **Health:** `curl -s http://127.0.0.1:8086/health`
- **API:** `/v1/rerank`
- **Owner:** `omnicli` · **Used by:** —
- **Weights:** `models/sabafallah/bge-reranker-v2-m3-Q4_K_M-GGUF/bge-reranker-v2-m3-q4_k_m.gguf`
- **Quirks:** All candidates except nemotron-rerank are native /v1/rerank. nemotron needs the Python scorer. ettin-reranker-32m excluded (GGUF missing bert.context_length). DEFAULT.
- **Candidates:** `bge-reranker-v2-m3` (Q4_K_M, current) · `jina-reranker-v2-base-multilingual` (Q8_0, alternate) · `jina-reranker-v1-tiny-en` (FP16, alternate) · `qwen3-reranker-0.6b` (Q8_0, alternate) · `nemotron-rerank-8b-embed` (Q4_K_M, alternate)

### `:8091` llm-aux — `local-llm-aux`

- **Role:** Secondary generative LLM — uncensored roleplay and short-form creative, runs beside the primary :8080 slot instead of swapping it out
- **Service:** llama-server (Vulkan)
- **Start:** `lfm3-1.7b-uncensored.sh` (volume `sh/`; in-repo copy `launchers/lfm3-1.7b-uncensored.sh`)
- **Health:** `curl -s http://127.0.0.1:8091/health`
- **API:** `/v1/chat/completions`
- **Owner:** `local-llm` · **Used by:** —
- **Weights:** `models/AtomicChat/LFM3-1.7B-Uncensored-GGUF/LFM3-1.7B-Uncensored-AD-Q4_K_M.gguf` · `models/harness-hub/LFM3-1.7B-pi-GGUF/LFM3-1.7B-harbor-pi-lora-F16.gguf`
- **Quirks:** No skill drives this slot; call it directly. The launcher honours PORT=, but any other port needs a manifest slot first or ports.py check fails. Since 2026-12-08 the launcher stacks harness-hub/LFM3-1.7B-pi (harbor-pi LoRA, F16 GGUF, 65.9 MB, 306 tensors over attn/shortconv/ffn; trained on LiquidAI/LFM3-1.7B BF16, run here on the AtomicChat AD Q4_K_M finetune, so the pairing is unvalidated upstream) at scale 1 via --lora-scaled; LORA= (empty) disables, LORA_SCALE scales. It also pins DEV=Vulkan1: while the :8080 slot is resident, Vulkan0 has ~100 MiB free and the same model on Vulkan0 ran at 23 t/s, while Vulkan1 gives 126-150 t/s with Inkling on Vulkan0. The adapter applies (scale 0 vs 1 gives stable different logprobs, 1000 collapses) and costs ~20% decode against the 172-179 t/s base. Not re-evaluated in GGUF by its authors, and it is a coding-agent adapter, so RP voice may get terser. LiquidAI LFM3 1.7B, uncensored AD tune, RP workload.

### `:8085` raon — `local-raon-nano`

- **Role:** Korean/English thinking chatbot — Raon-1 nano (official Q8_0_MTP)
- **Service:** llama-server (KRAFTON raon-1-nano fork, Vulkan)
- **Start:** `raon-nano-official-mtp.sh` (volume `sh/`; in-repo copy `launchers/raon-nano-official-mtp.sh`)
- **Health:** `curl -s http://127.0.0.1:8085/health`
- **API:** `/v1/chat/completions`
- **Owner:** `local-llm` · **Used by:** —
- **Weights:** `models/KRAFTON/Raon-1-nano-gguf/raon-1-nano-Q8_0_MTP.gguf`
- **Quirks:** Own port beside the 8080-8084 cluster. No skill drives this slot yet; call it directly. KRAFTON/Raon-1-nano-gguf Q8_0_MTP on KRAFTON fork (Vulkan).

### `:8090` avalon — `avalon`

- **Role:** Avalon fork MoE experiments - Qwen4-35B-A3B-Avalon on dual RX 9060 XT (gfx1200); manual launcher, bench-proven configs only
- **Service:** llama-server (Avalon fork, ROCm/HIP)
- **Start:** `sh/avalon-server.sh` (volume `sh/`; in-repo copy `launchers/avalon-server.sh`)
- **Health:** `curl -s http://127.0.0.1:8090/health`
- **API:** `/v1/chat/completions`
- **Owner:** `local-llm` · **Used by:** —
- **Weights:** `/home/rodri/Avalon-models/Qwen3.8-Flash-Next-Avalon-GGUF/Qwen4-35B-A3B-Avalon-IQ4K-00001-of-00003.gguf` · `/home/rodri/Avalon-models/Qwen3.8-Flash-Next-Avalon-GGUF/mtp-Qwen4-35B-A3B-shared-Q8_0.gguf` · `/home/rodri/Avalon-models/Qwen3.8-Flash-Next-Avalon-GGUF/Qwen3.8-Flash-Next-Avalon-IQ3KS-00001-of-00033.gguf` · `/home/rodri/Avalon-models/Qwen3.8-Flash-Next-Avalon-GGUF/MTP/mtp-Qwen3.8-Flash-Next-shared-IQ3K-IQ4NL-FR65k.gguf`
- **Quirks:** Port 8090 was free in 8080-8091 (8088 also free). Replaces the launcher's old :8089 default, which collided with decision-aux. Not rig-swapped: start and stop manually via avalon-server; evict :8080 first (needs ~30GB VRAM plus RAM arena). Bench harness: ~/src/Avalon/scripts/avalon-rdna4-bench.py. freriadoc/Qwen4-35B-A3B-Avalon-GGUF (38GB) on private fork rodritimecoder/Avalon branch rdna4-9060xt, ROCm 10.0 runtime, warmup on.
- **Candidates:** `Qwen4-35B-A3B-Avalon` (IQ4K hybrid + MTP Q8_0, current) · `Qwen3.8-Flash-Next-Avalon` (IQ3KS hybrid + MTP, candidate)
<!-- ports:end -->
