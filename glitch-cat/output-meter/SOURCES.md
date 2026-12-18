# Sources — output-meter

Every mechanism here traces to one explicitly captured reel + artefact. No
invented quotes; page/line references are to the local vault copies.

## Primary artefact

- **Artefact 13 — "STE, Tested — a controlled evaluation of three ways to make
  Claude write plainly"** (written artefact / HTML field test).
- Source: <https://claude.ai/code/artifact/7e14d97c-7d12-421e-ad68-1f1f4c22b954>
- Lab index: <https://glitchcatclub.com/lab> · artefact 13.
- **Captured:** 2026-10-25 · public · 1,955 views (most-viewed of the sixteen).
- **Run:** 2026-08-28 · Claude Code 2.1.250 · same model on every reply.
- Local copies: `artefacts/13_ste_tested/notes.md`, `artefact.txt`, `artefact.html`
  under `/run/media/rodri/AI/creator-vault/kem_glitch/`.

### Verbatim quotes

1. **The idle write** — `meter.py` docstring (`artefact.txt:197`):
   > "Stop hook: score the reply that just finished and write one line to
   > meter.log, beside this file. Never blocks, prints nothing."

2. **Regex invariants, not raw length** — `meter.py` docstring
   (`artefact.txt:199`):
   > "A regex pass, not a grammar parser: the same for every reply."

3. **The feedback loop** (`notes.md:73`):
   > "Every reply scored and fed into the next one. **'That is enforcement.'**"

4. **Why a hook beats a standing instruction** (`notes.md:72`):
   > "a standing instruction the model **drifts from** as the conversation grows.
   > Nothing checks the reply."

5. **The next-context injection** (`notes.md:90`):
   > "if the meter scored the previous reply with violations → the card **opens
   > by naming them**"

6. **Creative-writing exclusion** (`notes.md:100`):
   > "creative writing, marketing copy, anything where the voice is the point."

7. **The named slop list** (`notes.md:92`, `artefact.txt:210-213`):
   > "slop words (a long list: *simply, seamlessly, robust, leverag\\*,
   > comprehensive, powerful, streamlin\\*, facilitat\\*, performant, plethora,
   > myriad, delve, crucial, pivotal*)"

8. **Measured closed loop** (`notes.md:79`):
   > "Tested live: long sentences 2 → 1 → 0; hedges 2 → 0; replies 362 → 292 →
   > 150 words."

## Underlying reel

- **"Standard Technical English: Winning the Prompt-Writeoff With Hooks, Not
  Skills"** — reel `DclKZARteCP`, uploaded 2026-08-28, mined 2026-10-21.
- Caption: *"I'll show you how to implement STE (Standard Technical English)
  better than everyone else. Full guide and artefact on my instagram broadcast
  channel!"*
- Local: `2026-08-28_standard_technical_english_DclKZARteCP/notes.md` (verified 2026-11-02:
  media byte-identical to source URL; ASR vs transcript 0.935).

## Mapping artifact -> implementation

| Artefact 13 element | This tool |
| :--- | :--- |
| `meter.py` `Stop` hook, scores each reply, writes `meter.log` | `output_meter.py idle` + `.output-meter/sessions/<id>.json` |
| `card.py` `UserPromptSubmit`, "opens by naming them" | plugin `context` hook -> `context_injection()` |
| Regex linter, named invariants, length not score | `INVARIANTS` dict; `score = sum(hits)`; length is metadata |
| "optional" meter | marker file required, default off |
| "creative writing ... where the voice is the point" | `is_creative()` path/segment + marker exclusion |
| "Never blocks" | fail-open plugin, advisory-only injection |

## Where it is not used

The artefact's own skill mapping assigns "Score the output, feed the score
forward" to `eval-pipeline` / `eval-router`, and `guard-hooks` is the general
"rule delivered by a hook, not prose" mechanism. This slice adds the missing
half the artefact calls out: a meter that always runs, scoped to reply quality.
