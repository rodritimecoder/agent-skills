---
name: output-meter
description: >
  Advisory output-quality feedback loop. Scores specific filler invariants in a
  reply (named regex patterns, not raw length), writes a per-session score when
  the session goes idle, and injects the previous reply's violations into the
  next context. Opt-in via a marker file, default off, and excluded for
  creative writing. Use when a standing style rule keeps drifting and needs a
  mechanical, never-blocking score fed forward instead of one more prose rule.
compatibility: "Requires python3 for scoring; OpenCode V2 for the plugin loop. Fail-open everywhere."
allowed-tools: "Bash(python3:*) Read Write"
---

# Output Meter

The machine scores the reply; the next turn sees the score. Provenance,
timestamps and verbatim quotes live in `SOURCES.md`.

## Step map (D/P/H)

- [D] Score filler invariants — `output_meter.py`
- [D] Idle/context plugin loop — `opencode-plugin/output-meter.js`
- [H] Create `.output-meter-enabled` marker (default off)
- [P] Feed violations forward; advisory, never blocks

## The loop

| Phase | Code | What runs |
| :--- | :--- | :--- |
| Score | `output_meter.py lint()` | Named filler invariants only; length is metadata, never score |
| Idle | plugin `session.idle` -> `output_meter.py idle` | Writes one JSON score per session |
| Context | plugin `context` hook -> `output_meter.py context` | Injects last violations into next turn |
| Off | marker file absent | No score, no injection; default state |

## Score directly

```bash
PY=glitch-cat/output-meter/output_meter.py

python3 $PY probe                                   # control gate: slop>0, clean==0
python3 $PY score --text "This is a robust solution."
python3 $PY score --file reply.md
python3 $PY invariants                              # list the named patterns
```

JSON on stdout. `score` is the sum of invariant hits; `words` / `sentences`
are reported but never counted. Code blocks, inline code and URLs are stripped
before scoring so the counter is "the same for every reply".

## Turn the loop on

1. Create the marker file in the project root:

   ```bash
   touch .output-meter-enabled
   ```

   Without it the plugin is inert. Set `OUTPUT_METER=0` to kill it outright.
   Override the filename with `OUTPUT_METER_MARKER`.

2. Load `opencode-plugin/output-meter.js` as an OpenCode V2 plugin. On
   `session.idle` it scores the last assistant text and writes
   `.output-meter/sessions/<session-id>.json`. On the next `context` hook it
   injects a short advisory block naming the violations.

3. Nothing blocks and nothing is overruled. The injection is advisory text the
   model may ignore; there is no exit-code gate on the conversation.

## Exclusions

- **Creative writing** is out of scope ("creative writing, marketing copy,
  anything where the voice is the point."). A source path under a creative /
  novel / story / draft / marketing segment is skipped, as is a root containing
  `.output-meter-creative`.
- Empty replies are not scored.
- Everything is fail-open: missing python, a bad hook payload, or an unreadable
  score file are no-ops.

## Verify

```bash
python3 glitch-cat/output-meter/tests/test_meter.py
```

13 unit tests including the control probe (seeded slop > 0, clean reply == 0),
marker default-off, creative exclusion, per-session write and next-context
injection, and a static check of the plugin wiring.
