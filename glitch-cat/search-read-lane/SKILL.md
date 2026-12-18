---
name: search-read-lane
description: >
  Use when an agent must answer from a folder or vault without pouring it into context: a
  deterministic search -> gate -> read -> inject lane with a fact budget, per-fact provenance
  citations, and a validity check so superseded or draft notes cannot poison the answer.
  The cheap rung between notes-index (find) and kem-graph-memory (typed relations). Use it for
  "who/what/when" questions over notes, policies, meeting logs and docs, and as the baseline a
  graph or RAG layer has to beat.
allowed-tools: "Bash(python3:*) Read Grep Glob"
---

# `search-read-lane` — retrieval that cannot be talked out of the gate

Grep-and-read is not one shot. One search, one read, one answer is how a superseded policy
gets into the window and stays there. This lane turns it into a **bounded walk**: search wide,
gate hard, read narrow, inject a budget, cite everything.

The protocol is model-free. Every step is deterministic; a decision model is an optional
replacement for two of the steps (see *Decision-model swap*), adopted only if it beats the
rule it replaces on this fixture.

## Step map (D/P/H)

- [P] SEARCH wide; GATE draft/superseded/expired/no-source
- [P] READ applicable facts; WALK entities, ≤3 hops
- [D] Fixture scoreboard run — `lane.py`
- [P] INJECT ≤3 facts, each with `path:line`

---

## When to use

- Answering from notes, policies, runbooks, meeting logs, `notes.md` records.
- Any corpus that has **versions** (drafts, superseded docs, dated delegations).
- Before reaching for a graph or a vector store: run the lane first and measure it. If the
  lane answers the question, do not build the graph.

**Do not use** for multi-hop questions that need typed edges the folder does not state
(`delegates_to`, `superseded_by` as data) — or when the chain in step 4 exceeds three hops.
That is the signal to escalate to `kem-graph-memory`.

---

## The lane

```
1 SEARCH   query terms -> candidate notes          (cheap, wide, names + lines)
2 GATE     drop status=draft|superseded|archived, drop notes with no source,
           drop notes whose valid_from/valid_to does not include the as-of date
3 READ     rank facts, not files; keep only facts that APPLY
           (money/quantity/date arithmetic against the question)
4 WALK     take the single best fact, extract the entities it names, look each up,
           add the fact that RELATES it (is the / covers / on leave / held by / reports to).
           Stop at the budget or three hops.
5 INJECT   the budgeted facts, each with `path:line`, and nothing else.
```

### Rules

1. **Recall wide, inject narrow.** Shortlist up to 12 notes; inject at most **3 facts**. The
   ratio is the point — `memory: 8 facts recalled in 3 ms` then `3 facts into the prompt`.
2. **No source, no fact.** A fact without `path:line` is not injectable. Cited claims are the
   cheapest accuracy win available (+22.5 points verified on a 200-file test in the LLM-wiki
   benchmark, for one instruction).
3. **Superseded is not evidence.** `status: superseded|draft` never enters the window, even if
   it ranks first. Rank is not authority.
4. **Validity is per question, not per corpus.** A delegation that covers 1–31 March must not
   answer a November question. Check the as-of date against `valid_from`/`valid_to`.
5. **Applicability is arithmetic.** "Over £500" does not apply to a £300 question. Filter facts
   by the question's amount before ranking, not after answering.
6. **Walk entities, not keywords.** When a fact names a role (`Ops Manager`), the next query is
   that role, and only a fact that *relates* it counts. This is the cheap version of a k-hop
   walk: no ontology, but no random hops either.
7. **The gate is code, not a suggestion.** Put it in the loop, not in the prompt. A model that
   is merely told to ignore stale notes will occasionally read them.

---

## The scoreboard

Log these on every run, per question. They are the ledger that justifies the lane:

| Field | Meaning |
| --- | --- |
| `files_read` | notes touched (not scanned) |
| `facts_injected` | facts in the window (≤ budget) |
| `chars_injected` | context actually spent |
| `forbidden_hits` | superseded / draft / out-of-window facts that leaked — must be 0 |
| `hops` | walk depth (≤ 3) |
| `gated` | what was dropped and why (`status=draft`, `expired 2026-03-31`, `no source`) |

---

## Decision-model swap

Three steps are rule-based today and are the only candidates for a model. `lg-decision-4B`
(typed `choice` / `noul` / `score`, served at `/v1/systemone`) is a **historical candidate**
only — the current `:8083` default is `h2o-lightning-4b` (see Decision record below). It can
replace them **one at a time**, each behind the same interface, each adopted only if it wins
on this fixture:

| Step | Rule today | Typed question | Adopt if |
| --- | --- | --- | --- |
| 2 GATE | front-matter status + dates | `{"supersedes": {"type": "noul", "instructions": "Does note B supersede note A for this question?"}}` | it catches a case the rules miss without a false drop |
| 3 APPLY | threshold arithmetic | `{"applies": {"type": "noul", "instructions": "Does this policy clause apply to this request?"}}` | it handles non-numeric conditions (region, product, contract) the rules cannot |
| 4 WALK | role/relation lookup | `{"next": {"type": "choice", "criteria": {"<entity id>": "...", ...}}}` | it resolves a chain the folder does not state explicitly |

Model calls are **not** a reason to widen the budget. A decision model that needs five facts to
be right has already lost to a rule that needs three.

---

## Reference implementation

`lane.py` runs four arms over the fixture (`baseline`, `budget`, `gate`, `lane`) and prints the
scoreboard. It is the harness, not the product — in a live session the agent executes the same
steps with `Grep`/`Read`, and the harness is what proves the steps are worth following.

```bash
python3 fixture/_build.py          # regenerate the fixture
python3 lane.py --write results.md # scoreboard + lane trace
python3 -m unittest discover -s tests -v
```

### The fixture (poisoned refund folder)

15 notes: a current refund policy, a **superseded** one (£250 → Head of Support), an unapproved
**draft** (£1,000 → CEO), an Ops Manager role register, a **March-only** delegation to Marcus
Webb, and ten notes of topical noise (newsletter, meeting notes, incident log, rota…). Five
questions, including the March/November pair that only the validity gate separates.

Expected shape of a healthy run: baseline injects contradictions and fails most questions;
`gate` stops the poisoning but cannot link role → delegation; `lane` passes all five inside a
three-fact budget.

---

## Decision record — no decision model by default (2026-12-04)

- Kem's own tier list (`2026-11-13`, reel `Dfr4vU4tkTO`) files **"new model re-releases, decision models and all that other kind of shiny stuff" in C tier** — *"great tools, but they shouldn't be where your focus is, and you'll know when they're useful."* Native memory (folders + ripgrep + maintenance) is B; the meta harness is A; the development workflow is S.
- The JEV material runs `2026-09-21` → `2026-10-18` and then stops. Every Nov–Dec reel answers with rules, hooks, gates and verification — the `2026-12-04` recap reduces memory to "keep it clean, retire what's out of date, pull in only what the question needs" and never reaches for a classifier.
- Board evidence (Jev Decision Index, `data/index.json`, 2026-11-21): 4B decision heads top out near **50 Full**; the 27–31B class sits at **74**. The public column does not count, and `lg-decision-4B` is **#1 public (78.56) / #184 Full (43.98)** — the largest public→private collapse on the board.
- On this fixture the rules score **5/5 with 0 forbidden facts** and no step needs a model.

The `:8083` slot keeps `h2o-lightning-4b` (already the declared default). Revisit only when a GATE/APPLY/WALK case appears that the rules cannot express at all — not when a leaderboard looks good.

## Anti-patterns

- Reading the top-k files "just in case" — that is the baseline arm, and it fails.
- Injecting a whole note because one sentence matched.
- Trusting filename rank as authority (the superseded policy ranks *first* on refund questions).
- Letting the model choose whether to consult memory — a hook can't be skipped, a tool call can.
- Growing the budget to fix a missing fact. A missing fact is a missing **relation**, not a
  missing budget.
