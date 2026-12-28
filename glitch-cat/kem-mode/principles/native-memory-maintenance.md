# Native Memory Maintenance

**Apply when:** Building or tending a folder-based agent memory or notes store — use structured folders, keyword search or a small local FTS index, explicit rules, and scheduled staleness cleanup before reaching for a graph or LLM wiki.

**Rule:** Treat plain folders plus search as a maintained system, not a pile of files: write rules for where facts live, index only changed files on a schedule, add one rule telling the model to search the index first, and prune stale notes.

**Why:** Native memory matched the best LLM wiki build at roughly half the token cost, without graph ontology overhead. Dumping more unmaintained notes into grep-searchable folders degrades retrieval into context poisoning, while maintaining rules and staleness fixes the actual bottleneck.

**In practice:**
- Start with clean folders and keyword search (`ripgrep`); add per-folder index files when the corpus grows.
- Once the folder reaches thousands of files, add one small local SQLite FTS index with cheap summaries on long notes and a periodic incremental refresh touching only changed files.
- Add a short rule in `AGENTS.md` / `CONTEXT.md` telling the model to query the index first — and remember a rule is an instruction, not a lock.
- Spend maintenance effort removing stale or superseded notes rather than adopting trending graph repos.

**Kem:** *"So create rules, create rules for it, keep it maintained, remove staleness, develop systems. That's where the work goes."* — Do You Need a Graph? [01:42]

**Kem:** *"Then you set up a timer on your computer that refreshes it every six hours or whatever suits you. It only ever touches notes that [UH] have changed, so it costs pennies to keep it current. And one short rule in your rules file, which tells the model to search the index first."* — SQLite FTS Index for Native Memory Search [00:44]

**Kem:** *"It matched the best LLM Wiki build at half the cost, so it goes in Tier B."* — Tier List for My Reels [00:56]
