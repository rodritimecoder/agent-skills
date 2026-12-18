# Gemini free-tier limits & guardrails

Rate limits are enforced **per Google Cloud project**, not per API key, across three independent dimensions. Exceeding any one of them returns HTTP 429 — the others having headroom does not help. RPD resets at **midnight Pacific time**.

> Google does not publish fixed free-tier numbers; the rate-limit page points to Google AI Studio for your project's live values and says they may vary. The figures below are observed readings from community probes (Sept–Oct 2026), not guarantees. Treat them as defaults the CLI guardrails enforce, and override from your own AI Studio view when they differ.

## Observed free-tier limits

| Model | Use | RPM | Input TPM | RPD | Notes |
| :--- | :--- | ---: | ---: | ---: | :--- |
| `gemini-3.5-flash-lite` | `decide`, `chat`, `subagent` | ~15 | 250,000 | ~500 | Best free-tier headroom; default for this skill |
| `gemini-3.8-flash` | alternates | ~5 | 250,000 | ~20 | Stronger reasoning, much tighter quota |
| `gemini-3.6-flash` | alternates | ~5 | 250,000 | ~20 | Same tier as 3.8 |
| `gemini-flash-lite-latest` | alias | ~15 | 250,000 | ~500 | Tracks the flash-lite family |
| `gemini-embedding-2` | `embed` default | ~100 | 30,000 | ~1,000 | Multimodal, dims 128–3072 |
| `gemini-embedding-001` | `embed` text-only | ~100 | 30,000 | ~1,000 | Dims 128–3072, 2,048 input tokens |
| `antigravity-preview-09-2026` | `agent` | ~60 | — | — | Preview managed agent; tighter than text models |

Paid tiers jump sharply (Tier 1 embeddings: 3,000 RPM / 1M TPM). `gemini-4-carbon`, `gemini-4-argon`, and image/video models are **not available** on the free tier.

Sources: Google AI Studio rate-limit view; community readings collected at [aifreeapi.com](https://www.aifreeapi.com/en/posts/google-gemini-api-free-tier), [scriptbyai.com](https://www.scriptbyai.com/gemini-api-rate-limits/), and the Gemini API docs. Verify your own project in AI Studio before trusting a number for production traffic.

## Built-in guardrails

The CLI enforces RPM and RPD ceilings locally so a bulk loop cannot silently burn the free tier into 429s:

- State lives at `${XDG_STATE_HOME:-$HOME/.local/state}/gemini-studio/quota.json` — machine-local, not committed.
- Every model call records a timestamp and checks the rolling 60-second window and the Pacific-day counter **before** sending the request.
- On would-be violation it exits non-zero with the reset time instead of calling the API. The API call is never made.
- The 429/503 retry in `api_post` is the second layer: if Google enforces a tighter limit than the recorded default, the CLI backs off twice and surfaces the error.

Inspect or reset state:

```bash
gemini-studio quota              # per-model used/limit, next RPD reset
gemini-studio quota --json       # machine-readable
gemini-studio quota --reset      # clear local counters (does not change Google's quota)
```

Bypass for a deliberate over-quota test or when your AI Studio limits are higher:

```bash
GEMINI_STUDIO_NO_GUARD=1 gemini-studio chat --prompt "..."
```

Guardrails do not track TPM (token counts are only known after a response). Keep batches small and use `--out-json` / disk buffering rather than one giant request.

## Data-handling guardrail

Free-tier prompts may be used to improve Google's products. Do not send private code, customer data, or secrets through this skill. For confidential work use a paid tier or a local model (`local-llm`, `jev-decision`).
