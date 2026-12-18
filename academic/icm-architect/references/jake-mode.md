# Jake mode — when not to build the agent layer

Companion notes for use inside [icm-architect](../SKILL.md) only. Read while building or restructuring an ICM workspace, when a choice tempts you to build a router, an automation layer, a sharing platform, or a pass/fail-only gate. This file has no trigger and no contract of its own: if icm-architect is not the active method, do not use it.

Source: Jake Van Clief, "Stop Building AI Agents. One Folder Helped Me Make $753,000 in 3 Months" (KLRIjQHptxo, 39:02), from the vaulted transcript; every quote below is verbatim with its `[mm:ss]` line. Names follow the vault capture corrections (Claude Code / `CLAUDE.md`, EdubaWare). The invariants — entry map, load-only, contracts, sequencing, plain-file state, validation scripts — are owned by [SKILL.md](../SKILL.md) and its references; this file adds only the five calls that skill does not already make.

Contents: Dissolve · Navigate · Borrow · Sync first · Steer taste · Delivery factory pass · Brand recipe · Cohort recipe · Scripts

## 1. Dissolve, don't solve

Before building machinery for a problem, ask whether restructuring the work removes the need for it and still gets the outcome. If the folder structure plus tools that already exist deliver the result, the framework problem never appears and should not be engineered for.

> "if you remove the need to have that problem in the first place and get the outcome anyway, then you don't need a lot of that work" [37:08]

> "That does not mean those other problems go away" [37:28]

Boundary: dissolution is a first check, not a claim that nothing remains. Where ICM genuinely loses — real-time multi-agent collaboration, high-concurrency serving, mid-pipeline branching — framework code is still the answer; see Guardrails in [SKILL.md](../SKILL.md).

## 2. Let the model navigate; don't pre-build the router

Inside a workspace, don't write branching logic that decides which prompt fragment to inject for each question. Point the model at the map and let it walk to the prompt it needs; a model inside your context can be slightly off and still land, where a pre-built agent-shaped route has to be right on every question. When structure is worth building at all is already decided by the Guardrails ladder in [SKILL.md](../SKILL.md); the map and load-only rules are invariants 2 and 7 there. This section adds only the negative: don't engineer the router ahead of use.

> "I realized that was so much extra overengineering when we could flip it" [13:18]

> "The model can navigate where the prompts are and become the agent it needs to be" [13:32]

## 3. Borrow primitives instead of building the layer

When a step needs an outside service (mail, calendar, a database), first check for the harness primitive — a connector or MCP — before building a custom automation, cron job, or deployed service around it. The folder keeps the intent and the data; the borrowed connector does transport. ICM and MCP are complementary layers, not substitutes: see [references/method-paper.md](method-paper.md), "A Note on MCP".

> "just connecting to my Gmail through a connector, a good old plug-in, right, connecting through Gmail" [28:55]

> "I don't need to build that extra layer" [29:34]

## 4. Share by existing sync first

To share a workspace, put the same folder tree on file sync that already exists (Google Drive, OneDrive) mounted locally, where it reads as ordinary folders any model can point at. Treat a permissioned platform as step two, only when coarse sync-sharing stops working — per-folder read control is the known open problem sync leaves behind.

> "You can also do this with OneDrive. You can install it locally. It acts almost like a normal file and folder structure here, right?" [32:03]

> "Permissions, who reads what file, how can you handle that?" [33:05]

## 5. Steer taste continuously where quality is relative

Invariant 6 in [SKILL.md](../SKILL.md) ends every step at a check, and a check is pass/fail. Where best is relative — design, strategy, copy someone must sign — a gate alone cannot tell clean from merely done. Stay in the loop during the run: read drafts as they appear and inject your opinion at the points where it changes the outcome, before anything is sent or published. The check still stops wrong turns; steering is what shapes the ones that pass.

> "especially in things like design or strategy where best is relative" [10:39]

> "The ability for you to inject your thoughts at the right times along the work matters more in this situation" [10:50]

> "If I just let a hundred agents go do that, I guarantee you it would get it done, but it's not gonna be as clean" [31:24]

## Delivery factory pass

The five calls above, run as questions at ICM's own gates. Still gated: this pass only runs while `icm-architect` is the active method, at the steps that already exist.

1. **Form-pick** (Build step 2; Restructure step 5): dissolve first. Write one line in the root `CONTEXT.md`: `Dissolved: <problem> — folder + <existing sync/connector> deliver <outcome>; framework built: none.` If it cannot be dissolved, name the case where ICM loses instead of building silently.
2. **Contracts** (Build step 4): borrow scan, then taste loop. Before writing an automation step, name the connector/MCP it borrows — or write why a layer is being built. Every `## Check` that guards sent or published work names its opinion-injection point, for example:

   ```markdown
   ## Check
   A person reads each draft before send and injects opinion on tone and examples; a script `check.md` still gates facts and format.
   ```

3. **Delivery** (before sharing or sending): sync-first plan — where the folder syncs, who reads what — plus one capacity line recorded in the root contract's status: `Delivered: <artifact or cohort> — <human-hours> — framework built: <none or list>`. The metric is capacity per human, not agents built.

> "It is not the AI that made the money." [16:03]

`scripts/jake_audit.py` lints gates 2–3 mechanically (see Scripts). Its warnings are gate questions; break an invariant on purpose and write why, per [SKILL.md](../SKILL.md).

## Recipe: Brand agent — blank folder to brand library

Part 1, run as ICM Build with the Record library / Knowledge bundle form. Scaffold with `scripts/jake_init.py brand TARGET --name "<Client>"` (skeleton below), or build by hand.

```
CLAUDE.md / GEMINI.md  → one-line pointers to AGENTS.md
AGENTS.md              → root map: brand/ · knowledge/ · jobs/ — where to look per question
brand/CONTEXT.md       → rules, logos, fonts, assets, voice (the factory)
knowledge/CONTEXT.md   → sourced company facts
jobs/CONTEXT.md        → one record per client job; copy jobs/brief-template.md per job
```

1. Start from an empty folder named for the client. Optionally seed the structure with this skill.
2. Point a model at the company website and let it pull the library — pages, labelled images, icons/logos sorted PNG/SVG, concept lists, HTML packets — into `brand/` and `knowledge/`.

   > "I just gave them the website" [03:51]

3. Hand-write the routing layer on top (above). Keep the entry and pointer files tiny; per-folder rules live in each `CONTEXT.md`.
4. Exit check (the walk test, swapped tool): open the same folder in a different model/tool, ask a brand question, and confirm the model walks to `brand/CONTEXT.md` unaided and answers from the real assets.

   > "Boom! I've now just made a brand agent." [07:04]

5. Record the capacity line: folder-to-brand-agent in one sitting, human-hours spent.

## Recipe: Cohort ops — one folder runs the cohort

Part 3 (Lyceum pattern), run as ICM Build with the Record library form. Scaffold with `scripts/jake_init.py cohort TARGET --name "<Cohort>"`.

```
learners/   → one record per learner (record-template.md) + learners.csv roster sheet
sessions/   → NN_<session>/ per session: material, later group chat and debrief
ops/        → connector drafts a person reads before send (no custom sending agent, no cron)
```

1. Fill `learners/` records and the matching `learners.csv` (Jake's original used a spreadsheet; CSV is the plain-text ICM form). Copy `sessions/session-template/` per session.
2. Ask map questions before building anything: status comes from walking the learner records, no query language or LMS schema.

   > "Tell me about my students" [16:57]
   >
   > "it immediately is able to come through and see a hundred and forty-seven people" [17:37]

3. Send by borrowing (§3) with taste steering (§5): the folder owns recipients, the Gmail connector creates drafts, a person reads and injects opinion before send. Nothing auto-sends.
4. Exit check: a status answer is auditable by clicking the records behind it, and outbound drafts exist unsent until reviewed.
5. Record capacity: team size, learners served, human-hours per session and per send.

> "Already, this replaces ninety percent of LMSs out there, right?" [19:13]

## Scripts

Bundled with this skill, run from the skill root. They serve the recipes above; neither is copied into a workspace unless you want the lint in `_tools/`.

- `scripts/jake_init.py` — `brand|cohort TARGET [--name NAME] [--force]`: scaffold the recipe skeletons (root map, `CLAUDE.md`/`GEMINI.md` pointers, per-folder contracts with taste checks) and print next steps. Stubs only; you fill facts with the model.
- `scripts/jake_audit.py` — `[WORKSPACE] [--json]`: delivery-factory lint. Errors only on a missing root `AGENTS.md`. Warns on an entry file over ~60 lines, a pointer file carrying content, automation-layer language with no connector/MCP named, and checks with no person/taste injection point; info on sharing before sync. Exit 1 only on error.
