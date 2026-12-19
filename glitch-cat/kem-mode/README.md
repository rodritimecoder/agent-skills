# 🐱 Kem Mode (`kem-mode`)

Skill contract: [SKILL.md](./SKILL.md).

Kem Glitch's operating front door (folded together with the former `kem-thought` library) —
37 steering principles distilled from Glitch Cat Club transcripts, the unified Kem-skill
trigger table, deterministic hooks for OpenCode and Antigravity, and `/kem-mode`.

Lineage: Lauren Tan's `pstack` packages principles and operational skills behind `poteto-mode`
with auto-invocation switched off. This is the same shape, a different spine: subtraction and
taste there, determinism and evidence here (*code decides wherever it can*, *always run the
control*, *the poison sits upstream*).

## Layout

```
kem-mode/
├── SKILL.md                  # /kem-mode — 6-move contract, Kem-skill trigger table, 6-bucket router
├── SOURCES.md                # principle → reel → timestamp → vault entry (skill root: not indexed)
├── commands/
│   └── kem-mode.md           # OpenCode /kem-mode slash command (routed via omnicli)
├── hooks/
│   └── agy_kem_mode_hook.py  # Antigravity PreInvocation (preamble, /kem-mode, JIT) + PreToolUse guard
├── opencode-plugin/
│   └── kem-mode.js           # OpenCode V2 context + prompt hook (preamble + JIT injection)
├── harnesses/                # Host harness bindings (t3-code, gemini-antigravity, opencode, etc.)
├── principles/               # 37 principles, one file each
│   ├── INDEX.md              # generated catalogue: slug, when it applies, source reel
│   ├── code-decides.md
│   ├── ...
├── scripts/
│   ├── build_index.py        # writes principles/INDEX.md; --check fails on drift
│   ├── mode_cite.py          # check <artifact> [--require N] — fails on a missing citation
│   ├── mutate.py             # stdlib mutation tester — exits 1 on surviving mutants
│   ├── tag_steps.py          # check/suggest D/P/H step tags — [D] must resolve to an in-skill script
│   ├── skill_fix.py          # six-tier SKILL.md audit/apply (imports the skill_fix_* libraries below)
│   ├── skill_fix_hooks.py    # Tier 3A hook audit + prune drift guard (import-only; no CLI)
│   ├── skill_fix_trace.py    # Tier 1A trace check (import-only; no CLI)
│   ├── skill_fix_verify.py   # Tiers 2B/2A verify + freshness checks (import-only; no CLI)
│   └── skill_usage.py        # OpenCode skill census + multi-harness injection receipts
├── tests/
│   ├── kem_mode_plugin.test.mjs
│   ├── test_agy_kem_mode_hook.py
│   ├── test_loader_budget.py      # gates every skill/principle loader against silent truncation
│   ├── test_mode_cite.py          # the citation gate's own tests
│   ├── test_mutate.py             # mutation tester unit tests
│   ├── test_routing_coverage.py   # 37/37 routes, zero dangling slugs, SKILL.md byte budget
│   ├── test_tag_steps.py          # the D/P/H step-tag gate's own tests (incl. the real SKILL.md)
│   └── test_skill_usage.py
└── references/
    ├── routing.md            # 25-row task-shape → principle routing matrix (all 37 covered)
    └── voice.md              # how Kem speaks: structure, metaphors, sign-off
```

## The principles

Every principle is one file. The filename is the citation handle, and it is also the
trigger: the JIT hooks match a prompt against the words of the slug, in order. So a
slug is written as the shortest phrase an operator might actually type, and the H1
keeps the full sentence — a deliberate split, not drift. When a slug is retired the
old name stays in `scripts/mode_cite.py` as an alias so older artifacts still pass.
The H1 must contain every word of its slug, enforced by `test_principle_heading_matches_slug`.

**The law** — `code-decides` · `rules-in-code-not-context` · `these-are-just-software` ·
`no-subagent-for-tiny-jobs`

**Harness & gates** — `start-with-a-workflow` · `tag-every-step` ·
`gates-can-fail` · `start-low-step-up` · `fail-back-to-align` ·
`earn-the-rule` · `red-is-red`

**Parallelism & state** — `isolate-before-fan-out` · `fresh-context-judges` ·
`contain-the-swarm` · `one-lens-per-agent`

**Context & memory** — `context-is-a-budget` · `pass-state-not-summary` ·
`context-poisoning` · `the-poison-sits-upstream` · `model-the-domain`

**Evidence** — `define-done-first` · `prototype-the-decision` ·
`give-it-hands-and-eyes` · `hold-out-the-tests` · `mutate-the-test` · `measure-then-claim` ·
`cite-what-you-claim` · `fix-the-measuring-not-the-results` · `the-old-system-is-the-oracle` ·
`verified-commit` · `state-the-invariant-first` · `check-the-judge` · `always-run-the-control` ·
`observability-trace`

**Craft & coordination** — `label-provenance` · `foundations-over-shiny-objects` · `no-code-comments`

## Use

```
/kem-mode
```

Or steer mid-session by name:

```
use code decides wherever it can
the poison sits upstream — find the first broken step
measure, then claim — run the control first
```

Each principle file is short enough to load on demand. `references/routing.md` holds the full
25-row task-shape matrix for picking them, backed by a six-bucket quick router in `SKILL.md`:
all 37 have at least one row, and the table is a default route rather than a whitelist, so
naming a principle always works.

## How this was derived

1. The vault entries under `creator-vault/kem_glitch/` that produced a
   principle were read in full (transcript + analysis notes) — the full mapping is in `SOURCES.md`.
2. Doctrine was extracted per talk: candidate rules, metaphors, anti-patterns, vocabulary,
   verbal tics.
3. Candidates were merged across talks by frequency and by whether the point was
   load-bearing in Kem's own argument.
4. Each surviving rule was rewritten as an imperative with a mechanism, and pinned to a
   verbatim quote with a timestamp.

Full mapping in `SOURCES.md`. Quotes are Kem's; the rules are the
distillation. Where the two disagree, the quote wins.

## Extending it

Seven catalogued reels are not yet mined
(`creator-vault/kem_glitch/REELS_LEDGER.md`), and his YouTube mirror
(`@glitchcatclub/shorts`) lags Instagram. When a new talk is mined:

1. Add the vault entry to the "Talks mined" table.
2. Add or revise principles — prefer revising an existing rule over stacking a new one.
3. Update the principle → source table with reel ID and timestamp.
4. Keep the file shape: **Rule / Why / In practice / Kem quote.**
5. Re-run `sync-skills publish`.

Guard rail: no principle without a quote from a transcript. If it cannot be quoted, it is
not Kem's thinking yet — it is a guess, and guesses belong in a different file.

---

*Kem at Glitch Cat Club signing out.*
