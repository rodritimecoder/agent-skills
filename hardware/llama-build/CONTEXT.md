# llama.cpp Builds & Forks (`CONTEXT.md`)

Which `llama-server` binary sits behind every server, which tree or fork built
it, and who resolves it. The **slot roster, VRAM and candidates** belong to
[`../model-layer/SKILL.md`](../model-layer/SKILL.md); this file owns the binary
axis only.

**Contract**

- **Reads:** the declared scan roots (`MAP_ROOTS` in
  [`scripts/llama_build.py`](scripts/llama_build.py)), the launchers in
  `/run/media/rodri/AI/sh/` and `launchers/`, and the `macros:` block of
  [`../model-layer/config/llama-swap.yaml`](../model-layer/config/llama-swap.yaml).
- **Does:** resolves each `llama-server` to its nearest checkout, probes
  `--version`, and classifies it as upstream / fork / dist / source.
- **Writes:** the block between the `builds` markers below, via
  `llama_build.py map --render`.
- **Check:** `llama_build.py map --check` exits non-zero when the block and the
  machine disagree.

## Where the trees live

`$AI` = `/run/media/rodri/AI` (NTFS3: binaries and weights, no venvs or sockets).
`~` = `/home/rodri` (ext4: checkouts that need POSIX).

```
$AI/
├── llama.cpp/                        canonical upstream clone (ggml-org/llama.cpp)
│   ├── build/                        legacy; bge-small + lighton-ocr still point here
│   ├── build-vulkan/                 rig macro + llama-router
│   └── build-rocm10/                 luffy launcher (HIP)
├── llama-raon.cpp/                   KRAFTON fork, branch raon-1-nano ............ :8085
├── llama.cpp-sensenova-loop/         GuideboardLabs fork ................. SenseNova candidate
├── ROCmFPX/                          charlie12345 fork (FP4/FPX kernels) ... gemma4-26b rig model
├── ROCmFPX-HarshaVardhan3002/        HarshaVardhan3002 fork ................... Clover candidate
├── llama-b11729-bin-ubuntu-vulkan-x64/  upstream release dist ................. vllm-d3-mini
├── unsloth_llamacpp-linux-x64-vulkan/   Unsloth release dist ................... embeddinggemma-2
└── models/                           weights only, never a build tree

~/build/
└── llama.cpp-ggml/                   upstream clone (2026-10-29) ....... 5 llm candidates

~/src/
├── cafe-llama.cpp/                   quimmedes fork (unwired)
├── llama-ocr2/upstream/              OCR fork builds (unwired)
└── Avalon/                           freriadoc/Avalon, llama.cpp rebrand (unwired)
```

## Three routes to the same model

A slot does not have one binary; it has one *resolver*. The same weights can be
served by three different builds depending on how the server was started:

| Route | Resolver | What it reads | Example |
| :--- | :--- | :--- | :--- |
| `:8000` llama-swap | `llama-swap` + `${macros}` | `llama-swap.yaml` | `qwen3.6-35b` → `server_upstream_vulkan` |
| `llama-rig up <slot>` | `ports.json` → `launchers/<launcher>.sh` | the launcher's `SERVER` line | `llm` → `luffy-hermes-mtp-vulkan.sh` |
| hand-run | the script itself | its own `SERVER` line | `gemma_rocm_split.sh` |

`llama-rig` never reads the swap YAML for a slot candidate, and `llama-swap`
never reads `ports.json`. That is why a binary can be "the rig's" in one route
and "stale" in another; the map records both.

To go from a **port** to a **binary**: `ports.json` names the slot's launcher,
the consumers table below names that launcher's binary. Two reads, no disk scan.

## Rules

1. **"Current" is per checkout, not per upstream.** A build is current when its
   `--version` commit equals its own tree's `HEAD`. Upstream freshness is a
   second question: `llama_build.py status --fetch` compares that HEAD to
   `origin/master`.
2. **HIP trees are runnable, not broken.** They link `libhipblas` from
   `/opt/rocm/core-10.0/lib`, which is outside `ldconfig`. Every HIP launcher
   must export `LD_LIBRARY_PATH` itself; `status` reports
   `needs_library_path: true` instead of calling the binary dead.
3. **One macro, many models.** `server_upstream_vulkan` and
   `server_vulkan_rocm` in `llama-swap.yaml` are global defaults. Repointing a
   macro moves every model that interpolates it — check
   [`ports.py`](../../ports.py) and the map before editing.
4. **A new fork** is: clone under `$AI`, build into `build-<backend>/`, add the
   launcher in `sh/`, add the candidate in `ports.json`, run
   `sync-skills propagate`, then `llama_build.py map --render`.
5. **Never hand-edit the block below.** It is generated; run
   `llama_build.py map --check` after adding, moving or removing a build, and in
   any review that touches a launcher.
6. **Not every build must be wired.** `unwired` is a label, not a bug: those
   trees are benchmark scaffolding or half-finished forks. Deleting one is the
   owner's call, never an agent's.

## Known divergences (hand-written, not generated)

- `llama-swap.yaml` runs `qwen3.6-35b` with 65536 context and no
  `--spec-type draft-mtp`, while `luffy-hermes-mtp-vulkan.sh` runs 131072
  context with MTP. Same weights, different flags and different binaries
  (`build-vulkan` vs `build-rocm10`). Unifying them is a benchmarking decision,
  not a map edit.
- `bge-small.sh` and `lighton-ocr.sh` still pin `llama.cpp/build` (b11382),
  the oldest live tree. They work; they are simply not on the newer build.
- `cafe-llama.cpp` is a PR checkout kept for reference; no launcher names it.
- **Nemotron-3.5-Rerank-8B GGUF** (`netprojects`, arch `mistral3`, pretokenizer
  `nemotron-3.5-embed`) does not load on stock upstream llama.cpp
  (`unknown pre-tokenizer type: 'nemotron-3.5-embed'`). HF repo
  `netprojects/Nemotron-3.5-Rerank-8B-GGUF` ships `native-rerank.patch`
  (base `0ec4027`, registers `Mistral3ForSequenceClassification` + `CLS_OUT`,
  RANK pooling) — recorded in `patches/ledger.json` against current HEAD
  `7a4117eef` where it is **superseded** (context drifted). The card's
  "Native /v1/rerank" recipe requires BOTH a patched llama.cpp build AND the
  `rank` GGUF checkpoint (`...-rank-{BF16,Q8_0,Q4_K_M}.gguf`, separate download
  from `embed`); the patch here is for that path. The file downloaded locally
  is `...-embed-Q4_K_M.gguf` (**embed** variant): the card says it runs on stock
  llama.cpp with `--embedding --pooling mean` but needs HF's `score_weight.npy`
  + `rerank_wrapper.py` to apply `score = dot(score_weight, embedding)` with
  unnormalized embeddings and a `query: {q}\n\npassage: {d}` prompt (ZWNJ after
  `[`/`<`, `add_special: false`). All helper files exist on the HF repo but are
  NOT local. `rerank_wrapper.py` is Windows-oriented (`\\` path separators,
  `pairs.json` test input) — needs path fixes for Linux. **Verified 2026-11-20:**
  the embed GGUF loads on `build-vulkan` (HEAD `7a4117eef`; the older `build`
  tree fails on the pretokenizer). Downloaded HF `score_weight.npy` (shape
  `(1,4096)`) and wrote a Linux wrapper at
  `$AI/models/netprojects/Nemotron-3.5-Rerank-8B-GGUF/rerank_test_linux.py`
  that calls `/v1/embeddings` (not `/embedding`) and applies `dot(w, emb)` —
  it ordered 3/3 query/doc cases correctly (raw logits ~-0.01..-0.03), so the
  stock+wrapper path works with the rig build. Do not confuse rank vs embed:
  they need different build/checkpoint/wrapper combos.
- **ettin-reranker-32m-v1** (`cstr`, local `.../ettin-reranker-32m-v1-q8_0.gguf`)
  is a `bert`-arch GGUF whose metadata uses `bert.max_position_embeddings`
  (plus `bert.pooling_method`, `bert.output_dim`) but has no
  `bert.context_length`. Current llama.cpp's BERT loader requires
  `bert.context_length`, so it fails with `key not found in model:
  bert.context_length` — needs a re-convert, not a build flag. The three
  working rerankers on this build are Qwen3-Reranker-0.6B, bge-reranker-v2-m3
  and jina-reranker-v2-base-multilingual (`--reranking`, `/v1/rerank`).

## The map

`$AI` = `/run/media/rodri/AI`.

<!-- builds:begin -->
_Generated by `llama_build.py map --render`. Do not hand-edit._ `$AI` = `/run/media/rodri/AI`.

### Binaries (27)

| Tree | Binary | Backend | Version | Provenance | State |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `llama-inkling-rocm` | `~/build/llama-inkling-rocm/bin/llama-server` | hip | `212c547fe` (b12652) | source | unwired · needs `LD_LIBRARY_PATH` |
| `build-vulkan` | `~/build/llama-inkling2-loop/build-vulkan/bin/llama-server` | vulkan | `e505f651` (b3) | source | unwired |
| `build-hip` | `~/build/llama-main-rocm/build-hip/bin/llama-server` | hip | `a105b1924` (b13004) | source | unwired · needs `LD_LIBRARY_PATH` |
| `build-rocm-dual` | `~/build/llama.cpp-dspark-rocm/build-rocm-dual/bin/llama-server` | hip | `9f57b4453` (b12632) | source | unwired · needs `LD_LIBRARY_PATH` |
| `build-rocm` | `~/build/llama.cpp-ggml/build-rocm/bin/llama-server` | hip | `e0f142d` (b1) | upstream | current · needs `LD_LIBRARY_PATH` |
| `build-hip` | `~/build/rocmfpx/build-hip/bin/llama-server` | hip | `bc1e8ca` (b1) | fork | unwired · needs `LD_LIBRARY_PATH` |
| `app` | `~/build/unsloth-b12966-mix-rocm/app/llama-server` | other | `8c5da94e7` (b12966) | source | unwired |
| `unsloth-llama-b12588-rocm-gfx120X` | `~/build/unsloth-llama-b12588-rocm-gfx120X/llama-server` | hip | `883286076` (b12588) | source | unwired |
| `unsloth-llama-b12588-vulkan` | `~/build/unsloth-llama-b12588-vulkan/llama-server` | vulkan | `883286076` (b12588) | source | unknown |
| `unsloth-llama-b12651-rocm-gfx120X` | `~/build/unsloth-llama-b12651-rocm-gfx120X/llama-server` | hip | `d426a3774` (b12651) | source | unwired |
| `unsloth-llama-b13042-rocm-gfx120X` | `~/build/unsloth-llama-b13042-rocm-gfx120X/llama-server` | hip | `68f578885` (b13042) | source | unknown |
| `unsloth-llama-b13042-vulkan` | `~/build/unsloth-llama-b13042-vulkan/llama-server` | vulkan | `68f578885` (b13042) | source | unwired |
| `build` | `~/src/Avalon/build/bin/llama-server` | other | `e09e775` (b475) | fork | unwired · needs `LD_LIBRARY_PATH` |
| `build-vulkan` | `~/src/cafe-llama.cpp/build-vulkan/bin/llama-server` | vulkan | `f8ed252` (b1) | fork | unwired |
| `build-hip` | `~/src/llama-ocr2/upstream/build-hip/bin/llama-server` | hip | `7aca0d2` (b274) | fork | unwired · needs `LD_LIBRARY_PATH` |
| `build` | `~/src/llama-ocr2/upstream/build/bin/llama-server` | other | `7aca0d2` (b274) | fork | unwired |
| `build-rocm-clover` | `$AI/ROCmFPX-HarshaVardhan3002/build-rocm-clover/bin/llama-server` | hip | `642acd3` (b1) | fork | current · needs `LD_LIBRARY_PATH` |
| `build-vulkan-linux` | `$AI/ROCmFPX/build-vulkan-linux/bin/llama-server` | vulkan | — | fork | unknown |
| `llama-b11729` | `$AI/llama-b11729-bin-ubuntu-vulkan-x64/llama-b11729/llama-server` | other | `412a363c6` (b11729) | dist | unknown |
| `build-vulkan` | `$AI/llama-raon.cpp/build-vulkan/bin/llama-server` | vulkan | `b662635` (b1) | fork | current |
| `build-hip` | `$AI/llama.cpp-sensenova-loop/build-hip/bin/llama-server` | hip | `5b92f6474` (b12038) | fork | current · needs `LD_LIBRARY_PATH` |
| `build-rocm10` | `$AI/llama.cpp/build-rocm10/bin/llama-server` | hip | `6f311d7ad` (b12521) | upstream | stale · needs `LD_LIBRARY_PATH` |
| `build-vulkan` | `$AI/llama.cpp/build-vulkan/bin/llama-server` | vulkan | `7a4117eef` (b12536) | upstream | stale |
| `build` | `$AI/llama.cpp/build/bin/llama-server` | other | `11fe02151` (b11382) | upstream | stale |
| `unsloth_llamacpp-b12966-linux-x64-vulkan` | `$AI/unsloth_llamacpp-b12966-linux-x64-vulkan/llama-server` | vulkan | `8c5da94e7` (b12966) | dist | unknown |
| `unsloth_llamacpp-linux-x64-vulkan` | `$AI/unsloth_llamacpp-linux-x64-vulkan/llama-server` | vulkan | `4021fda1a` (b11443) | dist | unknown |
| `valen-gguf-runtime-0.2.0-linux-x86_64` | `$AI/valen-runtime/valen-gguf-runtime-0.2.0-linux-x86_64/bin/llama-server` | other | — | dist | broken |

### Consumers (37)

| Consumer | Kind | Target | State |
| :--- | :--- | :--- | :--- |
| `bge-m3.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `bge-reranker-v2-m3.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `bge-small.sh` | launcher | `$AI/llama.cpp/build/bin/llama-server` | ok |
| `clairic-flash.sh` | launcher | `$AI/unsloth_llamacpp-b12966-linux-x64-vulkan/llama-server` | ok |
| `clover-35b-a3b-vulkan.sh` | launcher | `$AI/ROCmFPX-HarshaVardhan3002/build-rocm-clover/bin/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `embeddinggemma-2.sh` | launcher | `$AI/unsloth_llamacpp-linux-x64-vulkan/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `gemma_nothink.sh` | launcher | `$AI/ROCmFPX/build-vulkan-linux/bin/llama-server` | ok |
| `gemma_nothink_official.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `gemma_rocm_split.sh` | launcher | `$AI/llama.cpp/build-rocm10/bin/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `gemma_vulkan_layer.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `imajev-decider.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `inkling-2-mini.sh` | launcher | `~/build/unsloth-llama-b12588-vulkan/llama-server` | ok |
| `jina-reranker-v1-tiny-en.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `jina-reranker-v2.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `lfm3-1.7b-uncensored.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `lighton-ocr.sh` | launcher | `$AI/llama.cpp/build/bin/llama-server` | ok |
| `llama-router.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `luffy-hermes-mtp-vulkan.sh` | launcher | `$AI/llama.cpp/build-rocm10/bin/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `nemotron-embed.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `nemotron-rerank.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `pplx-decider-flash.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `qwen3-embedding.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `qwen3-reranker.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `qwen36-35bmoe-ud-q3km-mtp.sh` | launcher | `~/build/llama.cpp-ggml/build-rocm/bin/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `qwen38-27b-aggressive-q4kp-mtp-dual-gpu-server.sh` | launcher | `~/build/llama.cpp-ggml/build-rocm/bin/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `qwen38-27b-dflash2-q4-262k-dual-gpu-server.sh` | launcher | `~/build/llama.cpp-ggml/build-rocm/bin/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `qwen38-27b-pi-lora.sh` | launcher | `~/build/llama.cpp-ggml/build-rocm/bin/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `qwen4-35b-a3b-ud-q4kxl-vulkan.sh` | launcher | `$AI/unsloth_llamacpp-b12966-linux-x64-vulkan/llama-server` | ok |
| `qwen4-pi.sh` | launcher | `~/build/unsloth-llama-b13042-rocm-gfx120X/llama-server` | ok |
| `raon-nano-official-mtp.sh` | launcher | `$AI/llama-raon.cpp/build-vulkan/bin/llama-server` | ok |
| `sensenova-loop-9b-rocm.sh` | launcher | `$AI/llama.cpp-sensenova-loop/build-hip/bin/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `swift15-qwen38-27b-heretic-iq3xxs-mtp.sh` | launcher | `~/build/llama.cpp-ggml/build-rocm/bin/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `thinkingcap-27b-heretic-q4km-vision-dual-gpu-server.sh` | launcher | `~/build/llama.cpp-ggml/build-rocm/bin/llama-server` | ok · sets `LD_LIBRARY_PATH` |
| `vesper-26b-a4b-nocturne-vulkan.sh` | launcher | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `vllm-d3-mini.sh` | launcher | `$AI/llama-b11729-bin-ubuntu-vulkan-x64/llama-b11729/llama-server` | ok |
| `server_upstream_vulkan` | rig_macro | `$AI/llama.cpp/build-vulkan/bin/llama-server` | ok |
| `server_vulkan_rocm` | rig_macro | `$AI/ROCmFPX/build-vulkan-linux/bin/llama-server` | ok |

### Drift (5)

- `~/build/rocmfpx/build-hip/bin/llama-server` — `bc1e8ca` vs repo HEAD `7bbc092`, 1 commits behind.
- `~/src/cafe-llama.cpp/build-vulkan/bin/llama-server` — `f8ed252` vs repo HEAD `438e778`, 1 commits behind.
- `$AI/llama.cpp/build-rocm10/bin/llama-server` — `6f311d7ad` vs repo HEAD `212c547fe`, 131 commits behind.
- `$AI/llama.cpp/build-vulkan/bin/llama-server` — `7a4117eef` vs repo HEAD `212c547fe`, 116 commits behind.
- `$AI/llama.cpp/build/bin/llama-server` — `11fe02151` vs repo HEAD `212c547fe`, 1270 commits behind.

### Unwired (14)

- `~/build/llama-inkling-rocm/bin/llama-server` — no launcher or rig macro names it.
- `~/build/llama-inkling2-loop/build-vulkan/bin/llama-server` — no launcher or rig macro names it.
- `~/build/llama-main-rocm/build-hip/bin/llama-server` — no launcher or rig macro names it.
- `~/build/llama.cpp-dspark-rocm/build-rocm-dual/bin/llama-server` — no launcher or rig macro names it.
- `~/build/rocmfpx/build-hip/bin/llama-server` — no launcher or rig macro names it.
- `~/build/unsloth-b12966-mix-rocm/app/llama-server` — no launcher or rig macro names it.
- `~/build/unsloth-llama-b12588-rocm-gfx120X/llama-server` — no launcher or rig macro names it.
- `~/build/unsloth-llama-b12651-rocm-gfx120X/llama-server` — no launcher or rig macro names it.
- `~/build/unsloth-llama-b13042-vulkan/llama-server` — no launcher or rig macro names it.
- `~/src/Avalon/build/bin/llama-server` — no launcher or rig macro names it.
- `~/src/cafe-llama.cpp/build-vulkan/bin/llama-server` — no launcher or rig macro names it.
- `~/src/llama-ocr2/upstream/build-hip/bin/llama-server` — no launcher or rig macro names it.
- `~/src/llama-ocr2/upstream/build/bin/llama-server` — no launcher or rig macro names it.
- `$AI/valen-runtime/valen-gguf-runtime-0.2.0-linux-x86_64/bin/llama-server` — no launcher or rig macro names it.
<!-- builds:end -->
