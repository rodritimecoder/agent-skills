# Decision Backend Contract (`hardware/decision-model/CONTEXT.md`)

Operational contract for the `:8083` decision slot. `SKILL.md` says what the
primitives are; this file says how to add or swap a backend without a tangent.
Read it before touching a backend, a weight file, or a launcher.

## Inputs

| Input | Path |
|---|---|
| Client | `scripts/decision_model.py` |
| Tests | `tests/` |
| h2o shim | `modules/h2o_serve.py` |
| Valen int4 shim | `modules/valen_int4_serve.py` |
| Slot registry | `../../ports.json` (`id: decision`) |
| Launchers (authoritative) | `/run/media/rodri/AI/sh/` |
| Weights | `/run/media/rodri/AI/models/` |
| Vendor runtimes | `/run/media/rodri/AI/` (never under `AI/sh/`) |

## The slot

`:8083` is one-of-many. The client names the served model and shapes the
request from the model id, not from the port.

| Backend | Wire state | Box type | Answer shape |
|---|---|---|---|
| h2o-lightning-4b | `state.context` + top-level `images` (box: `assets` map) | `box` | `box{left,top,right,bottom}`, `present`, `confidence` |
| Valen-Decision-1.5 | `state.messages`, inline `data:image/...` URLs | `bbox` | `bbox[x1,y1,x2,y2]`, `point`, `confidence` (no presence) |
| Valen-Decision-1.5-int4 | `state.messages` | unsupported | text only (noul, choice, score) |
| GLiDE-0.4B | `state.context` | unsupported | text only |

The CLI primitive is always `box`. Only the wire type differs.

h2o v2 keeps this exact shape: the v2 shim serves the same `state.context` +
`assets` map and `box` answer, defaults to `jevbench`, accepts `"mode": "aa"` per
request, and pins `--image-max-tokens 1600`. Plain `noul`/`choice`/`score`
questions carry images in the top-level `images` data-URL array; only a question
that names the image (the `box` payload) needs the `assets` map, because the shim
counts an asset as referenced only when its name appears in a request string.

## Process: add or serve a backend

1. **Read the vendor guide and the runtime's startup log.** The log states
   version pins and accuracy flags; the guide states the supported quant set.
   *Check:* you can name the runtime version, the quantizer binary, and the
   image/context flags before downloading anything.
2. **Download the vendor files and verify their published hashes.**
   *Check:* `sha256sum -c` passes for every file you will serve.
3. **Quantize only with the vendor's own tool.** For Valen that is
   `build/bin/llama-quantize` from the runtime's source tree. A stock llama.cpp
   cannot load a custom architecture.
   *Check:* the quantized file loads in the vendor server, not just in
   `llama-quantize --dry-run`.
4. **Serve on a scratch port first** (`:809x`), with the exact flags the
   launcher will use.
   *Check:* `/health` is up and `/v1/models` names the file you just built.
5. **Run the acceptance pair:** one text question and one `box` on a real
   image (screenshot or photo). Use the primitive the skill will call.
   *Check:* text returns a probability, box returns four corners and a
   confidence you would accept, `--crop` writes a sensible region.
6. **Place the files.** Weights in `models/<org>/`, runtime in `AI/<name>/`,
   launcher in `AI/sh/` (authoritative). Never put a runtime tree under `AI/sh/`.
   *Check:* `ports.py drift` shows no new weight or launcher divergence.
7. **Register and publish.** Add the candidate in `ports.json`, update
   `SKILL.md` only if the contract changed, then `render --write`, propagate,
   commit only your files, push.
   *Check:* `ports.py check` reports nothing new; `sync-skills` was run after
   the launcher edit.

## Check: done means

- `decision_model doctor` shows `:8083` online.
- `decision_model caps` lists `bool, choice, score, box`.
- One text call and one real-image `box` call succeed, with a saved crop.
- `tests/` pass (`uv run --with pytest python3 -m pytest tests -q`).
- The launcher is executable from `AI/sh/` and restarts cleanly.

If any of these fail, the backend is not done. Nothing else is the task.

## Stop rules

- **Two diagnostic servers maximum.** If isolating a difference needs a third
  configuration, stop and report the difference. Do not build a quant matrix.
- **Synthetic fixtures never gate.** An anomaly on a drawn shape is a report
  line. Only a real screenshot or photo can fail acceptance.
- **Do not invent a stricter gate.** The vendor's published gate applies to the
  vendor's published files. Q5_K_M + Q8 vision is a local build; test it on the
  acceptance pair and report the numbers. Chasing parity with F32 across many
  inputs is a separate task the owner must ask for.
- **An anomaly outside the acceptance path is not investigated.** Write it in
  the final report and move on.
- **Read the startup log before the first test.** Accuracy flags such as
  `--image-min-tokens 1024` are printed there, once.

## Known traps

- Valen's wire type is `bbox`, not `box`. h2o's is `box`. The client maps both.
- Valen has no presence head: `present` is `null`, and only `confidence` gates.
- The int4 candidate is a stock-llama.cpp conversion (Qwen3.5 backbone + separate fp32 MixerHead), not the custom `valen` architecture. It is text-only and causal-only: no bbox head, and probabilities track the vendor's published *causal* reference, not the official block semantics. `box_capable()` withholds `box` for any model id containing `int4`.
- Small images lose the grounding target at the default token budget.
  `valen.sh` pins `--image-min-tokens 1024`; keep it.
- `sync-skills` rsyncs `AI/sh/` into `launchers/` with `--delete`. A runtime
  stored there is copied into the repo and can delete launchers on the next run.
- Launchers are edited in `AI/sh/`, then propagated; edits made only in
  `launchers/` are overwritten.
- `ports.py check` exits 0 clean (2026-12-10; missing candidate weights are
  warnings only). The earlier `llama-router.sh :8080` / `SKIP_PORTS_CHECK=1`
  trap is stale — do not suppress the check.

## Outputs

- A candidate entry in `ports.json` and the generated docs.
- A launcher in `AI/sh/` and its propagated copy.
- A client that answers all four primitives against the new occupant.
- This file updated when a trap is discovered, so the next run starts here.

## Historical reference — pplx-decider (retired)

**h2o-lightning-4b is the main/primary decider on this slot.** `pplx-decider-flash-v1.2`
(4.8B) is a **retired** historical candidate (already `retired` in `ports.json`) —
its evidence is kept here, not treated as a competing skill or live tool. Full A/B
evidence: [`docs/vision-jev-ab-imajev-vs-pplx.md`](../../docs/vision-jev-ab-imajev-vs-pplx.md).

- **Local A/B findings vs Imajev-4B:** better calibration (ECE 0.040 vs 0.150 category; 0.084 vs 0.179 spatial-swap) and faster p50 (0.70/0.77 s vs 1.13/1.19 s); it **cannot do the bbox track** (0 % parse, empty completions). Both heads share a blind spot on hard spatial negatives — 0.500, confidently wrong. Neither localises; both only detect.
- **Retirement cause:** alongside the 35B model it needed non-causal attention (`qwen35.attention.causal=false`) and `-ub 8192` / `-b 8192`, using ~8.2 GB VRAM plus ~7.9 GB GTT system RAM.
- **Why nothing is deleted:** `measure_tokens.py` still uses the pplx tokenizer and the 3.6 GB weights are retained so the A/B numbers can be reproduced.
- **Published scores:** pplx has no published **image/vision-board** score; "Decision Index 0.3: 60.06" is **text** JevBench (text-only), not a vision score.
- **Legacy client:** `modules/pplx_decider.py` is preserved for joint protocol v3 testing.
