# Sources — `search-read-lane`

**Kind:** derived skill. The loop is modelled on the retrieval card shown in the 2026-12-04 recap
reel, cross-checked against three earlier vault records, and measured on a fixture built here.

---

## Primary source

`DgfaY6mg8Ec` — *"Your Questions, Straight Answers"* (uploaded 2026-12-03)
vault: [`2026-12-03_your_questions_straight_answers_DgfaY6mg8Ec`](/run/media/rodri/AI/creator-vault/kem_glitch/2026-12-03_your_questions_straight_answers_DgfaY6mg8Ec/notes.md)
transcript: `.../transcript.md`

**Verbatim (spoken):**

- [00:00] *"Yes, but call it what it is, which is a central store for context. The whole value is in retrieval, finding the right thing fast and cheap."*
- [00:20] *"They're a folder of notes, at best indexed with a YAML front matter. And retrieval comes down to two tools, keyword search, which is grep and read. So the more you dump in, the more there is to search and the more wrong notes get read into context. Old notes never get replaced unless you run formal maintenance. So the model reads last month's decisions right next to today's."*
- [00:41] *"That's context poisoning. So really, it's an attention problem, which makes it a context management problem. Keep it clean, retire what's out of date and pull in only what the question needs."*
- [01:02] *"A real knowledge graph needs an ontology, which means modeling what exists and how it connects, plus tooling that can traverse it. And you can't outsource any of that to the model."*

**Shown on screen, never spoken (visual claim — no transcript line exists):**

- `KG RACE · LIVE CLASS · 3 OCT` / `FABLE 5.1 · SEARCHING A FOLDER`: the label *"search, read, reason, repeat"*, `1 TOOL CALLS · 0 FILES READ · 15.6 SECONDS`, and a 16-note folder containing `refunds-policy-2024-superseded.md`, `ooo-march-sarah.md`, `org-ops-manager.md`, ten noise notes (frames `t0023`, `t0041`).
- `HAIKU 4.5 · ON THE KNOWLEDGE GRAPH`: the five boxes — prompt → **hook** (*"code, before the model sees a word"*) → walk (`Refund approvals —approved_by→ Ops Manager —held_by→ Sarah Chen —delegates_to→ Marcus Webb`) → **injection** (*"3 facts into the prompt"*) → answer; status line `memory: 8 facts recalled in 3 ms` (frame `t0070`).

---

## Corroborating vault records

| Record | What it supplies |
| :--- | :--- |
| [`2026-10-29_karpathy_llm_wikis_DfFSZDvN6oV`](/run/media/rodri/AI/creator-vault/kem_glitch/2026-10-29_karpathy_llm_wikis_DfFSZDvN6oV/notes.md) | A cite-your-source hook took verified answers from 70% → **92.5%** on a 200-file test; folders + ICM matched the best wiki at **100%** for **0.97×** vs its **2.05×** tokens |
| [`2026-11-17_attention`](/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-17_do_you_really_understand_attention_and_how_it_impa_Df2XtROtvML/notes.md) | Context as a budget: one distractor token flips the answer (`question 46% · filler 54%`), so the injected set is the thing that competes for weight |
| [`2026-11-13_tier_list`](/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-13_tier_list_for_my_reels_based_on_what_builds_reliab_Dfr4vU4tkTO/notes.md) | Native memory = **B**, knowledge graphs = **C** — the placement this lane is built to occupy |
| [`2026-08-15_graph_is_not_obsidian_DcEBQNPNPzs`](/run/media/rodri/AI/creator-vault/kem_glitch/2026-08-15_graph_is_not_obsidian_DcEBQNPNPzs/notes.md) | Modelled relations vs generated links; the boundary where the lane must escalate to `kem-graph-memory` |

---

## Shown vs modeled

| Element | Status |
| :--- | :--- |
| `search, read, reason, repeat` | **shown** as a UI label on the class card |
| `1 tool call · 0 files read · 15.6 s` | **shown** — the folder arm greps and never opens |
| `8 facts recalled · 3 facts into the prompt` | **shown** — recall wide, inject narrow |
| the `status` / `source` / `valid_from` gate | **modeled** — the card shows `refunds-policy-2024-superseded.md` and `ooo-march-sarah.md`; the front-matter rules are ours |
| the applicability arithmetic (`£800` vs `over £500`) | **modeled** |
| the 3-fact budget as a hard cap | **modeled**, from the `3 facts` label |
| the fixture, the four arms, every score in the README | **ours**, measured by `lane.py` here — not his numbers |
| rules-only, no decision model (2026-12-04) | **ours** — see the decision record in `SKILL.md` |

---

## Measurement

```bash
cd glitch-cat/search-read-lane
python3 lane.py --write results.md
python3 -m unittest discover -s tests -v
```

`lane.py` scores four arms against five questions with planted traps. Evidence-level pass: the
injected facts contain every required fact and none of the forbidden (superseded / draft /
out-of-window) ones. The 15 fixture notes are synthetic and exist only to make the gate testable.
