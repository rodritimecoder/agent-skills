---
name: decision-model
description: >
  Calibrated decision and visual grounding engine for the :8083 slot. Use this skill when you
  need a calibrated yes/no, a categorical choice, a numeric score, a visual bounding box, or a
  performance/memory question about a decision candidate — which model is loaded, how fast it
  runs, its RAM/VRAM needs, or whether it runs on ONNX or CPU. It rotates between
  h2o-lightning-4b, Valen-Decision-1.5-0.8B (vision + native bbox head), Fastino GLiDE-0.4B
  (ModernBERT + 255-way readout), and GLiCLASS v4 Edge (CPU + ONNX, ~600 MB RAM, 0 VRAM,
  ~26 ms median). A stock-llama.cpp int4 Valen variant answers text decisions only. Answers typed bool, choice, score and bounding-box queries (normalized
  4-corner coordinates with calibrated confidence) without open-ended prose. The client
  names the served model in every result. The server roster and swapping belongs to model-layer.
compatibility: "Requires a decision server on :8083 answering /v1/systemone (noul | choice | score). h2o-lightning-4b v2 (stock Q5_K_M + F16 projector) runs behind the h2o-serve shim with its pinned llama.cpp on :8621; Valen-Decision-1.5 runs on its own `valen` runtime (gguf-runtime 0.2.0, CPU) with bbox served natively; Valen int4 is stock llama.cpp + valen_int4_serve (text only); GLiDE-0.4B runs behind glide-serve with a private llama.cpp encoder. Set DECISION_REQUIRE_H2O=1 to reject any other slot occupant."
allowed-tools: "Bash(python3:*) Bash(decision-model:*) Bash(h2o-serve:*) Bash(glide-serve:*) Read Write"
---

# Decision Model (`decision-model`)

The workstation's decision and visual perception engine. The slot normally holds **h2o-lightning-4b v2** (4B, stock `Q5_K_M` + `mmproj-lightning-f16`) behind the h2o-serve shim; **Valen-Decision-1.5-0.8B** is the small CPU alternative with a native bbox head.

A calibrated decision model never generates open-ended prose. It evaluates a context and typed questions, returning probabilities over a closed answer set in sub-second latency. h2o and Valen both understand structured text and visual assets (screenshots, documents, UI elements).

Backend bring-up, acceptance and stop rules: [CONTEXT.md](CONTEXT.md).

---

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Run `<command> --help`
for flags and exit codes; structured data goes to stdout, diagnostics to stderr.

- `scripts/decision_model.py` — decision-model client — Calibrated Decision & Visual Grounding engine.

## Agent workflow — one exec plan

Drive this skill through **one JavaScript `omnicli exec` plan**. Discovery and
invocation both happen inside that plan — no ranking/discovery-tool call, no
two-step CLI invocation, and no intermediate payloads in the context window.

The plan reads the read-only skills window and asks `describe(toolId)` for the
one tool's exact input schema — all inside the same plan:

| Level | What it gives you | Helper |
| :--- | :--- | :--- |
| L1 | name + description of every installed skill | `lsSkills()` from `omnicli_skills` |
| L2 | this skill's full `SKILL.md` body | `readSkill(name)` from `omnicli_skills` |
| L3 | one file under this skill root (`references/`, `assets/`, `scripts/`) | `readResource(name, rel)` from `omnicli_skills` |
| Schema | exact input schema for the one tool you will call | `describe(toolId)` from `omnicli_tools` |

```js
import { lsSkills, readSkill, readResource } from "omnicli_skills";
import { describe, invoke, result } from "omnicli_tools";

// L1 — pick the skill by description (no ranking call).
const entry = lsSkills().find((s) => s.name === "decision-model");
if (!entry) throw new Error("skill not installed");
// L2 — read instructions only when the step needs them.
const body = readSkill("decision-model");
// L3 — one file by relative path (absolute paths and '..' are rejected).
const extra = readResource("decision-model", "CONTEXT.md");
// Schema — exact input schema for the one tool you will call.
const toolId = "decision-model/scripts/decision_model";
const { contract } = await describe(toolId);
if (!contract.inputSchema) throw new Error("no input schema");

// One catalogued tool call with a raw argv array, then ONE bounded result.
const out = await invoke(toolId, ["--json", "doctor"]);
result({
  ok: out.exit_code === 0,
  tool: toolId,
  proof: "agent-skills-three-levels",
  data: { exitCode: out.exit_code,
          bodyBytes: body.length, extraBytes: extra.length,
          description: entry.description.slice(0, 120),
          hasSchema: Boolean(contract.inputSchema),
          output: String(out.output || "").slice(0, 180) },
});
```

Emit **one** bounded result (the ~8 KB cap is shared with stdout); slice every
field and never echo a whole `SKILL.md` or reference file. Reading this skill's
instructions or its `allowed-tools` frontmatter grants **no** permissions —
`catalog/policy.py` / `omnicli enable` is the sole authorization gate, and every
call still crosses the bridge with projection and the byte cap. See
[skill-discovery.md](../../orchestration/omnicli/references/skill-discovery.md)
for the three-level ladder and the end-to-end proof.

## ⚡ Primitives & Capabilities

| Primitive | Output | Best Used For |
| :--- | :--- | :--- |
| **`bool`** | `{decision, probability, confidence}` | Gating, branch guards, rule verification, invariant checks |
| **`choice`** | `{selection, probabilities{...}}` | Classification, intent routing, workflow dispatch |
| **`score`** | `{score, probabilities{...}}` | Quality thresholds, urgency, risk on `[0.0, 1.0]` |
| **`box`** | `{box[4], confidence, present?, found}` | **Visual grounding:** 4-corner coordinates (`left`, `top`, `right`, `bottom`) for a target phrase |

### The Visual Box Gates
When requesting bounding boxes via `box`:
- **`present` (P(target is in the frame)):** h2o's primary gate. If `present < 0.5`, reject even if a candidate box is generated. Valen's bbox head has no separate presence output, so the client reports `present: null` and only the confidence gate applies.
- **`confidence` (P(IoU ≥ 0.5)):** Measures box tightness. Reject if `confidence < 0.30`.

---

## 🛠️ Usage

```bash
DM="python3 hardware/decision-model/scripts/decision_model.py"

# 1. Health check
$DM doctor

# 2. Binary decision (Text or with --image)
$DM bool \
  --context "User requested refund after 45 days. Return policy limit is 30 days." \
  --question "Is this refund within policy?"
# Decision: NO | P(true) = 0.0042

# 3. Categorical choice
$DM choice \
  --context "Parallel unit tests must run isolated across 16 CPU cores." \
  --question "Which execution lane?" \
  --options sequential_lane parallel_lane skip_tests

# 4. Scalar score
$DM score \
  --context "All 48 skill tests passing with 0 warnings." \
  --criteria "test suite quality"

# 5. Visual bounding box (4 corners + optional crop)
$DM box \
  --image receipt.png \
  --target "the total amount" \
  --crop /tmp/total_crop.png

# 6. What can this slot actually answer?
$DM caps
# model       h2oai/h2o-lightning-4b (stock Q5_K_M + F16 projector)
# slot        :8083  (box on :8083)
# primitives  bool, choice, score, box
```

`box` accepts `--min-present` (default 0.5) and `--min-confidence`
(default 0.30), and refuses when the served model has no box primitive — the
error names the occupant and points at `h2o.sh` / `valen.sh`. `jev box` reaches
the same primitive under the "where is X" routing vocabulary.

---

## 🚀 Server Launchers

### h2o-lightning-4b (v2) on the decision slot
```bash
/run/media/rodri/AI/sh/h2o.sh              # :8083, v2 shim + pinned llama.cpp on :8621
/run/media/rodri/AI/sh/decide.sh glide    # rotate the slot to another candidate
```
v2 has two paths. The **native** GGUF loads in a stock `llama-server` and answers text and images, but has no `box` primitive — the decision head and the box readout live in h2oai's package server. The **shim** path drives stock `Q5_K_M` + `mmproj-lightning-f16` through `h2o-serve` (Python front on `:8083`, pinned Vulkan backend on `:8621`, llama.cpp `7e3eeee0` / build b11773) and adds `box` on top of `noul`/`choice`/`score`. `h2o.sh` uses the shim so the box primitive survives. It defaults to the `jevbench` mode, accepts `"mode": "aa"` per request, and serves images at a 1600-token budget. The shim serves decisions and boxes on the same port, so the box primitive follows `DECISION_PORT`; a standalone front on `:8761` is the fallback when another candidate occupies the slot, selected with `CLIP_BOX_PORT=8761`.

### Valen-Decision-1.5-0.8B on the decision slot
```bash
/run/media/rodri/AI/sh/valen.sh             # :8083, own CPU runtime, native bbox
DECISION_RESTART=1 /run/media/rodri/AI/sh/valen.sh   # take the port from h2o
```
Valen is a custom `valen` architecture (block bidirectional attention, decision mixer, grounding head), so only the runtime that ships with the weights (`gguf-runtime-v0.2.0`, Linux x86-64 CPU) can load it — not the system llama.cpp. One forward pass answers `noul`, `choice`, `score` and `bbox`; output tokens are always 0, so the whole request must fit `-c/-b/-ub` (4096 by default).

- **Weight files:** `/run/media/rodri/AI/models/Valen-Team/` — `Valen-Decision-1.5-0.8B-Q5_K_M.gguf` (569 MB) and `vision-native-limits-Q8_0.gguf` (111 MB), both quantized with the runtime's patched `llama-quantize` from the published F32 files. `src/` keeps the SHA-verified F32 originals for reference.
- **Pairing caveat:** with the default image token budget, small images can shift the box (the grounding head sees a few hundred tokens). `valen.sh` pins `--image-min-tokens 1024`, after which Q5_K_M + Q8 vision tracked F32 within 0.016 on the reviewed shapes, UI links and photos.
- **Bbox answers** are `bbox: [x1,y1,x2,y2]`, `point: [x,y]`, `confidence`, both normalized to image width/height. The client flattens this to the same four corners as h2o so `--crop`, `pixels` and the gates behave identically.
- **Request shape:** images go inline in `state.messages` as `data:image/...;base64,...`; a `bbox` question names its image by zero-based index. The client picks this shape from the served model id (`is_valen`), so `h2o.sh` and `valen.sh` share one CLI.
- **Cost:** ~570 MB text + 111 MB vision on CPU, about 1 s per image request, 0 VRAM.

### GLiDE-0.4B (Fastino) on the decision slot
```bash
/run/media/rodri/AI/sh/glide-decider.sh      # :8083 front, encoder on a private llama.cpp port
/run/media/rodri/AI/sh/decide.sh glide       # rotate the shared slot to it
```
GLiDE is a 0.4B ModernBERT **encoder** plus a separate 255x1024 bf16 decision readout. The GGUF carries the encoder only — no `modern-bert.decision.type`, no head tensors — so a stock `llama-server` answers `501 This model is not a decision model` on `/v1/systemone`. `modules/glide_serve.py` closes the gap the same way `pplx_decider.py` does: it runs llama-server with `--embeddings --pooling none`, reads the hidden state of the last real token before `[SEP]`, applies the readout, softmaxes the first N option slots and serves Fastino's own `/v1/systemone` contract (`choice`, `noul`, `score`, `probabilities`, `confidence`). Prompts, option codes and truncation follow `glide/prompt.py`: 7999 tokens max, first 1024 + tail.

- **Weights:** `models/irdor/GLiDE-0.4B-Q8_0-GGUF/` — `glide-0.4b-q8_0.gguf` (421 MB on disk, 400 MiB, 8.5 BPW) + `readout.safetensors` (522 KB) + `decision_config.json` (255 single-token option codes). The readout is not in the GGUF; keep it next to it.
- **Verified against the model card** on Q8_0: refund `0.789` vs `0.784`, cancel `0.086` vs `0.089`, urgent `0.593` vs `0.595`, priority `[0.031, 0.306, 0.663]` vs `[0.032, 0.311, 0.656]`, and the card's exact `usage.input_tokens = 395` — prompt layout and tokenization match the official server.
- **Text only:** `images`/`files` answer `422`, and `box` is unsupported (`422`). A doctor line claiming the box shim is online is the shared-port assumption of `decision_model.py`, not a capability of this model.
- **No KV cache.** It is a non-causal encoder, so llama.cpp builds a no-cache graph: the memory breakdown's `context` column is `0 MiB`, and `-ctk q8_0 -ctv q8_0` are accepted but allocate nothing. (A causal model of this shape would need 112 KiB/token — 0.9 GiB at 7999 in f16, 0.45 GiB in q8_0; here the question does not arise.)
- **Memory is the ubatch, not the model.** Weights are 347 MiB per GPU; `-c/-b/-ub` reserve a full-batch attention graph on top. Measured on one RX 9060 XT (`--device Vulkan0`, which `glide-serve` pins by default): ub 512 → 372 MB VRAM + 61 MB host, 2048 → 457 + 72, 4096 → 598 + 180, 7999 → 963 + 427. On both GPUs the same 7999 shape costs 1.9 + 1.7 GB VRAM and 1.4 GB host (~5 GB): each split reserves its own copy of the graph, so always pin `GLIDE_DEVICE`. If states stay under 2k tokens, `GLIDE_CTX=2048 glide-decider.sh` runs in ~0.5 GB.
- **Why VRAM *and* RAM.** On Vulkan, VRAM holds the 347 MB of weights plus the graph; RAM holds the mmap'd GGUF pages, a `Vulkan_Host` compute split (375 MB reserved) for the embedding/output ops and cross-device staging, and the 38 MB Python shim. Resident is much smaller than reserved: backend RSS 162 MB, shim 38 MB.
- **RAM only.** `GLIDE_NGL=0 glide-decider.sh` adds `--device none --no-op-offload` (plain `-ngl 0` still reserves 615 MB on the card): 0 MB VRAM, 1.05 GB reserved / ~0.55 GB resident. The cost is the O(n²) attention: a 150-token prompt takes ~150 ms instead of 40 ms, and a full 7999-token prompt 17.6 s instead of 2.3 s. Fine as a fallback when the cards are full and states are short.
- **Cost:** one forward pass per question, ~60 ms per question at the 8k-reserved graph, deterministic. `glide-decider.sh --status` / `--stop` manage both ports.

### The wire contract (shared with every slot candidate)
```json
{"state": {"context": "…"},
 "questions": {"q": {"type": "noul", "instructions": "Is this within policy?"}}}
```
| CLI primitive | wire type | question field | answer field |
| :--- | :--- | :--- | :--- |
| `bool` | `noul` | `instructions` | `noul` = P(true) |
| `choice` | `choice` | `instructions` + `criteria` map | `choice`, `probabilities` |
| `score` | `score` | `instructions` + ordered `criteria` levels | `score` = level index, `legend` |
| `box` | `box` \| `bbox` | `instructions` | h2o: `box`, `confidence`, `present`; Valen: `bbox`, `point`, `confidence` |

Valen swaps the envelope, not the primitives: `state.messages` with inline data URLs, `noul`/`choice`/`score` unchanged, and `box` sent as `bbox`. The client normalizes both answer shapes to four corners.

`bool` + `question` is the retired dialect: llama.cpp and the shim both answer `422` to it.

---

## 📜 Historical reference — pplx-decider (retired)

**h2o-lightning-4b is the main/primary decider in this slot.** Perplexity's
`pplx-decider-flash-v1.2` (4.8B) is a **retired** historical candidate (already
marked `retired` in `ports.json`) — its evidence belongs here for reference,
not as a competing skill or a live tool. For the full A/B evidence see
[`docs/vision-jev-ab-imajev-vs-pplx.md`](../../docs/vision-jev-ab-imajev-vs-pplx.md).

- **Architecture:** Qwen3.5-4B backbone with a Qwen3-VL vision tower and a `[255, 2560]` BF16 readout head distilled from 27B teachers; joint protocol v3 decision head.
- **Local A/B findings vs Imajev-4B:** pplx had better local calibration (ECE 0.040 vs 0.150 category; 0.084 vs 0.179 spatial-swap) and a faster p50 (0.70/0.77 s vs 1.13/1.19 s). It **cannot do the bbox track** (empty chat completions, 0 % parse). Both models share a blind spot on hard spatial negatives — 0.500 accuracy while confidently wrong. Neither 4B head localises; both detect.
- **Why it was retired:** alongside the 35B model it required non-causal attention (`qwen35.attention.causal=false`) and an 8192-token ubatch (`-ub 8192 -b 8192`), consuming ~8.2 GB VRAM and spilling ~7.9 GB into GTT system RAM.
- **Why nothing is deleted:** `measure_tokens.py` still uses the pplx tokenizer, and the 3.6 GB weights are retained for reproduction of the A/B numbers.
- **Published scores:** pplx has **no published image-board/vision score**. The "Decision Index 0.3: 60.06" figure is the **text** JevBench (text-only), not a vision score.
- **Legacy client:** Preserved at [`modules/pplx_decider.py`](modules/pplx_decider.py) for testing joint protocol v3.
