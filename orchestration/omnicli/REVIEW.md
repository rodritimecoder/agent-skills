# omnicli — fresh-context audit (`REVIEW.md`)

> **Resolution status (2026-12-21):** fixes for actions 1–3 landed in `8eae789f`. The current code filters policy-disabled tools out of `ALL_TOOLS`, discovery and `searchTools`; `searchSkills(q)` reads `SKILL.md` bodies through the `docs` FTS5 table (with in-memory BM25 fill) and returns each skill's `md_path`/`location`; `describeNamespace` returns `md_path`; the fingerprint hashes `SKILL.md` plus discovered scripts; rebuild runs `VACUUM` and no longer resurrects deleted scripts. **The body below is the 2026-12-10 pre-fix snapshot** — its claim table, 43-skill/374-tool numbers and "no/never" findings describe what was broken then, not current behavior.
>
> **Still open:** action 4 (output-cap parity across CLI, MCP and OpenCode plugin) and action 5 (`sessions/` + `plans/` GC and search-quality cleanup). The current `test_lean_budget.mjs` passes; note it counts every file in this directory (including docs and any generated `.verify/artifacts/`), so keep new files accounted for.

**Verdict: `FIX-NARROW`** — The QuickJS-WASM sandbox, policy fail-closed core, and cross-face parity are solid and lean, but gateway-mode skill discovery/loading is broken end-to-end, disabled tools (39.3%) flood search as callable, and the catalog fingerprint misses all script edits/additions/deletions.

> Audit scope: read-only fresh-context review of `/home/rodri/src/my-agent-skills/orchestration/omnicli` (`principle: fresh-context-judges`). Zero repo source files modified; all negative-control mutations ran in an isolated `/tmp` copy and were deleted.

---

## 1. Pi Parity

Compared [`lib/pi-discovery.mjs`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/pi-discovery.mjs) and [`lib/codemode.mjs`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs) against installed `@earendil-works/pi-codemode@1.8.0` ([`node_modules/@earendil-works/pi-codemode/dist/index.d.ts`](/home/rodri/src/my-agent-skills/orchestration/omnicli/node_modules/@earendil-works/pi-codemode/dist/index.d.ts)) and Pi coding-agent 1.8.0 ([`docs/codemode.md`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/docs/codemode.md), [`docs/skills.md`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/docs/skills.md), [`extensions/codemode/tool.js`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/tool.js), [`extensions/codemode/execute.js`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/execute.js)).

Note on upstream provenance: `@earendil-works/pi-codemode@1.8.0` exports the sandbox (`CodemodeSandbox`, `parseCodemodeSource`, `renderToolSample`, `toCodemodeIdentifier`, `resolveSchemaRef`) but does **not** ship `discovery.ts`/`ranking.ts`. `omnicli` vendored post-1.8.0 `discovery.ts` + `ranking.ts` (commit `c63b40f4`, [`lib/pi-discovery.mjs:28-38`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/pi-discovery.mjs:28-38)) on top of the 1.8.0 runtime.

| Pi Host Behaviour | Status in `omnicli` | Evidence |
| :--- | :--- | :--- |
| QuickJS-WASM worker sandbox (`256 MiB` heap, `@options` parsing, `text`/`image`/`console`/`exit`/`return`, `ALL_TOOLS`) | **Copied** | [`lib/codemode.mjs:9,128,203-207`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:9) matches Pi [`execute.js:21,460,538-559`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/execute.js:21). |
| Output formatting (`==> text N/M <==`, `<console_output>`, `saveImages`, `truncateOutput` half-head/half-tail + temp spill, `Script completed/failed` header) | **Copied** | [`lib/codemode.mjs:33-92,218-227`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:33-92) mirrors Pi [`execute.js:291-438,583-606`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/execute.js:291-438). |
| Discovery globals (`api`, `searchTools`, `describeTool`, `describeNamespace`) + BM25 ranker | **Copied (post-1.8.0)** | [`lib/pi-discovery.mjs:51-66,564-601`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/pi-discovery.mjs:51-66); Pi 1.8.0 only had `searchTools`/`describeTool`/`describeNamespace` ([`execute.js:620-686`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/execute.js:620-686)), so `api()` is ahead of 1.8.0. |
| `models.*` (`getModelsOfType`, `getAvailableOfType`, `getModelOfType`, `classify`, `generateImages`, concurrency cap 4) | **Adapted** | [`lib/models.mjs:7-222`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/models.mjs:7-222) adapts Pi's model registry to hardcoded loopback slots (`:8080`, `:8083`, `:8089`, `:8091`) and `/v1/systemone`. Minor doc drift: `DOCS = "docs/codemode.md"` ([`lib/models.mjs:14`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/models.mjs:14)) points to a non-existent relative path in `omnicli`. |
| `store()` / `load()` persistence | **Adapted** | Pi appends `codemode-store` custom entries to the session branch ([`execute.js:262-274,576-578`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/execute.js:262-274)); `omnicli` writes flat JSON files under `~/.local/share/omnicli/sessions/<id>.store.json` ([`lib/codemode.mjs:94-105`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:94-105)) with no branching or locking. |
| Push-side tool/namespace description (`codemodeSection` / `createCodemodeDescription` with `inlineBudget: 3000`) | **Missing (dead code)** | `codemodeSection` ([`lib/pi-discovery.mjs:83`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/pi-discovery.mjs:83)) has **zero callers** anywhere in `omnicli`. Even `renderCodemodeDescription()` ([`lib/codemode.mjs:24`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:24)) is only called in [`tests/test_codemode.mjs:414-424`](/home/rodri/src/my-agent-skills/orchestration/omnicli/tests/test_codemode.mjs:414-424); [`lib/mcp.mjs:20`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/mcp.mjs:20) and [`plugin/omnicli-route.js:15`](/home/rodri/src/my-agent-skills/orchestration/omnicli/plugin/omnicli-route.js:15) hardcode static 1-line descriptions. |
| Worker concurrency pool (`PI_CODEMODE_MAX_WORKERS=2`, 60s waiter queue) | **Missing** | Pi bounds workers via `reserveCodemodeWorker` + `acquireWorker` ([`execute.js:23-71,513-556`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/execute.js:23-71)); `omnicli` spawns unbounded workers per `executeCodemode` call ([`lib/codemode.mjs:203-206`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:203-206)). |
| Callable-only tool exposure | **Missing (diverged)** | Pi filters to `callable` tools before building `sandboxTools` and discovery globals ([`execute.js:476-482,541`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/execute.js:476-482)); `omnicli` exposes all 374 tools including 147 disabled ones ([`lib/codemode.mjs:135-168`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:135-168)). |
| Grammar-constrained raw JS sampling (`CODEMODE_SOURCE_GRAMMAR`), `prepareLoadout` (`on`/`only`), `reachesTools`, live `onUpdate` progress, `usage` rollup, `tool.promptGuidelines` | **Missing** | Present in Pi [`tool.js:256-318`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/tool.js:256-318) and [`execute.js:469-475`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/execute.js:469-475); absent in `omnicli` (standard JSON `{code}` over MCP/plugin). |
| Separate Agent Skills discovery in system prompt (`docs/skills.md`) | **Missing in gateway mode** | Pi loads every skill's `name`, `description`, and `SKILL.md` path into the system prompt ([`docs/skills.md:43-45`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/docs/skills.md:43-45), [`core/skills.js:121-250`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/core/skills.js:121-250)) independently of `codemode`. In `omnicli` gateway mode, harnesses strip all other skills without giving `omnicli` a replacement path-discovery surface. |

`codemodeSection` check:
```text
$ grep -rn "codemodeSection" /home/rodri/src/my-agent-skills/orchestration/omnicli/ --exclude-dir=node_modules --exclude-dir=.venv  # exit 0
lib/pi-discovery.mjs:38: * `codemodeSection` is included: it needs only the three imported helpers.
lib/pi-discovery.mjs:70: * ({@link codemodeSection}).
lib/pi-discovery.mjs:83:export function codemodeSection(catalog, budget, inline = new Set()) {
```
Never imported or called anywhere.

---

## 2. Search Quality (Skills + Tools)

Live catalog state (`node omnicli.mjs index --check --json`, exit `0`; `node omnicli.mjs policy`, exit `0`):
- **43 skills**, **374 tools** (`102 script`, `243 subcommand`, `29 cli`), **43 `docs` rows**, **227 enabled / 147 disabled (39.3%)**.
- **1 zero-tool skill**: `leanrea` (`tools = 0`).
- Top namespaces by tool count: `edstem-cli:24`, `state-compactor:23`, `kem-graph-memory:22` (**22/22 disabled**), `github-architect:19`, `memory:17`, `verification:17`.

Live `omnicli exec` queries executed (both runs exit `0`):

1. **Tool-intent query**: `api({ query: "check destructive shell command" })` / `searchTools("check destructive shell command", { limit: 5 })`
   - Top-1 hit: `guard_hooks_scripts_guard_check` (accurate!).
   - **Namespace flooding**: all 5/5 `searchTools` results and 5/6 `api()` results are subcommands of `guard-hooks/scripts/guard` (`check`, `check-staged`, `check-exam`, `check-file`, `check-stamp`).
2. **Skill-intent query (tool-bearing skill)**: `api({ query: "which skill should I load for browser screenshots" })`
   - Results: `["agent_browser_scripts_t3_locate", "markitdown_cli_cli", "guard_hooks_scripts_hook_audit", "local_llm_cli", "kem_mode_scripts_tag_steps_check"]`.
   - Top-1 lands on an `agent-browser` helper script (not the `agent-browser` skill itself), while slots 2–5 are pure noise — and slots 3 (`guard-hooks/scripts/hook_audit`) and 5 (`kem-mode/scripts/tag_steps:check`) are **disabled by policy**. Natural-language query terms (`which`, `skill`, `should`, `load`) are absent from `STOP_WORDS` ([`lib/pi-discovery.mjs:621-643`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/pi-discovery.mjs:621-643)), distorting BM25 term coverage.
3. **Skill-intent & exact-name queries on zero-tool skill (`leanrea`)**:
   - `api({ query: "leanrea" })` → `"// nothing matches \"leanrea\""`
   - `searchTools("leanrea", { limit: 5 })` → `[]`
   - `api({ query: "reverse engineer electron app.asar decompile" })` → returns 6 `verification` tools and **zero mention of `leanrea`**, even though `leanrea`'s `SKILL.md` description literally contains `"reverse engineer"`, `"Electron"`, `"app.asar"`, and `"decompiling"`.
   - `api("leanrea")` → literally `"// leanrea"` (no description, because `Answer.header()` at [`lib/pi-discovery.mjs:342-353`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/pi-discovery.mjs:342-353) prints `namespace.instructions`, whereas [`lib/codemode.mjs:156`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:156) puts `skill.description` only in `namespace.description` and never sets `instructions`).
   - `describeNamespace("leanrea")` returns `{ name, description, tools: [] }` **only** if the caller already knows the exact name `"leanrea"`, and still omits `md_path` and instructions.
4. **Sparse 2-word queries**:
   - `"git commit"` → Top-1 `github_architect_scripts_git_sync_guarded_commit` (good), flooded 6/6 by `github-architect` subcommands + duplicate `github_architect_cli`.
   - `"tailscale serve"` → Top-2 are duplicate pair `tailscale_ops_cli` and `tailscale_ops_scripts_ts_ops` (28 of 43 skills register both a `/cli` shim and its underlying script!), followed by `embed_rerank_scripts_serve` and 3 `audiocpp` subcommands.
5. **Disabled-by-policy & namespace flooding (`"memory"`)**:
   - `searchTools("memory", { limit: 8 })` → `["memory__tools_mem", "kem_graph_memory_graph_memory_hook", "kem_graph_memory_graph_memory_digest_start", "kem_graph_memory_graph_memory_digest_end", "kem_graph_memory_graph_memory_rag_hook", "kem_graph_memory_graph_memory_index", "kem_graph_memory_graph_memory_distil", "memory__tools_mem_stats"]`.
   - **6 of 8 results (75%)** are disabled `kem-graph-memory` tools (`22/22` disabled in policy). `ALL_TOOLS.length` inside the sandbox is `374` (all tools, including all 147 disabled tools), with zero disabled marker. Calling slot #2 throws:
     `omnicli codemode: tool "kem-graph-memory/graph_memory:hook" is disabled by policy; enable it with \`omnicli policy enable kem-graph-memory/graph_memory:hook\``.

**Answers to Section 2 questions:**
- **First-class searchable skills?** **No.** Skills are only reachable indirectly via `namespaceText` attached to their tools ([`lib/pi-discovery.mjs:184-195`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/pi-discovery.mjs:184-195)); zero-tool skills have zero search documents and are completely invisible to `searchTools()` and `api({ query })`.
- **Is the SQLite `docs` FTS5 table ever queried?** **No.** Created at [`lib/catalog.mjs:15`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:15), cleared/inserted at [`lib/catalog.mjs:287,290,300`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:287), never `SELECT`ed anywhere in `lib/` or `omnicli.mjs`.
- **Disabled tools surfaced as callable?** **Yes.** All 147 disabled tools appear in `ALL_TOOLS`, `searchTools()`, and `api()` without status flags and only fail at execution time ([`lib/codemode.mjs:139`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:139)).
- **Namespace flooding?** **Yes.** Multi-subcommand scripts (`guard-hooks`, `github-architect`, `kem-graph-memory`, `audiocpp`) plus `/cli` + underlying script duplicates (28 skills) routinely occupy 5–6 of the 6 `api()` / 8 `searchTools()` slots.

---

## 3. Context / Token Behaviour

### Repo Gate Runs (all GREEN)
- `node --test tests/test_lean_budget.mjs tests/test_catalog.mjs` → **exit 0** (`11/11 pass`, `96.5 ms`):
  - **Total non-test LOC**: `1701` across 12 files (limit `< 1800`; `lib/pi-discovery.mjs` at 712 LOC is explicitly excluded at [`tests/test_lean_budget.mjs:20`](/home/rodri/src/my-agent-skills/orchestration/omnicli/tests/test_lean_budget.mjs:20)). Headroom is 99 lines.
  - **Per-file ceiling**: `28` source files checked; largest `lib/pi-discovery.mjs` (`712` lines, limit `< 1000`).
  - **Turn-0 surface**: **`413` tokens** over `1649` chars (limit `< 600`):
    - `SKILL.md`: `1235` chars (`309` tokens)
    - `EXEC_TOOL_SPEC` ([`plugin/omnicli-route.js:13-17`](/home/rodri/src/my-agent-skills/orchestration/omnicli/plugin/omnicli-route.js:13-17)): `192` chars (`48` tokens)
    - `ROUTING` ([`hooks/agy_omnicli_hook.py:5-9`](/home/rodri/src/my-agent-skills/orchestration/omnicli/hooks/agy_omnicli_hook.py:5-9)): `222` chars (`56` tokens)
- `node --test tests/test_codemode.mjs tests/test_policy.mjs tests/test_mcp.mjs tests/test_cli.mjs tests/test_models.mjs tests/test_plugin.mjs` → **exit 0** (`103/103 pass`, `2.0 s`).
- `node tests/pi-parity.mjs` → **exit 0** (`28/28 PASS`, `SCORE=100`, `TOP1=100`).

### `store`/`load` Persistence & Sessions/Plans Growth
- **Commit semantics**: [`lib/codemode.mjs:214-215`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:214-215) persists `storeWrites` only when `result.ok === true` via atomic temp-write + `renameSync` (`writeStore` at [`lib/codemode.mjs:97-105`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:97-105)); sandbox enforces Pi's `262,144` char per-value and `1,048,576` char total store caps (`MAX_STORE_VALUE_CHARS` / `MAX_STORE_TOTAL_CHARS`). However, `writeStore` does a lock-free read-modify-write, so concurrent scripts on the same session ID (e.g. `"default"`) can clobber each other's keys.
- **Unbounded growth (no GC/TTL)**:
  - `~/.local/share/omnicli/sessions/`: **179 files** (`61` `.store.json` + `118` orphaned legacy `.json` files, `559` payload bytes / `732 KB` disk blocks, spanning `2026-11-17` to `2026-12-08`). Zero cleanup/pruning logic exists anywhere in `lib/` or `omnicli.mjs`.
  - `~/.local/share/omnicli/plans/`: **261 uncleaned `plan-*.mjs` files** (`78,377` bytes) written by [`plugin/omnicli-route.js:92`](/home/rodri/src/my-agent-skills/orchestration/omnicli/plugin/omnicli-route.js:92) and never removed after `omnicli exec` returns.
  - `~/.local/share/omnicli/catalog.db`: **18.8 MB** (`4,591` pages), of which **`4,127` pages (89.9%, ~16.9 MB)** are un-reclaimed freelist pages left behind after `DROP TABLE IF EXISTS skill_vectors` ([`lib/catalog.mjs:287`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:287)) without `VACUUM`.

### Output Truncation Mismatch Across Faces
- [`lib/codemode.mjs:10,83-92,223`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:10): defaults to `maxOutputTokens = 10000` (`40,000` chars), truncates head+tail cleanly (surrogate-pair safe), and spills full text to `/tmp/omnicli-codemode-<hex>.txt` (`0600`).
- **Face mismatch**: [`lib/mcp.mjs:13,39,115`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/mcp.mjs:13) enforces `DEFAULT_MAX_BYTES = 16000` and **refuses** larger responses with `isError: true` (`{"error":"response exceeds max_bytes",...}`), while [`plugin/omnicli-route.js:7,44-55`](/home/rodri/src/my-agent-skills/orchestration/omnicli/plugin/omnicli-route.js:7) silently **re-truncates** at `16,000` bytes without spilling. Any script returning 17 KB–39 KB succeeds in CLI, hard-fails in MCP, and loses middle content in OpenCode.

---

## 4. Catalog Correctness

### Freshness Fingerprint & Ghost Rows
[`lib/catalog.mjs:249-258`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:249-258) hashes ONLY `lib/catalog.mjs` (`mtimeMs:size`) and each skill's `SKILL.md` (`mtimeMs:size`). Verified empirically in a scratch `/tmp` fixture:
- Edit `scripts/run.py` docstring + add `--new-flag` (leaving `SKILL.md` untouched): `checkFreshness().fresh` stays **`true`**! `loadCatalog()` refreshes `summary` from disk (`"NEW DOCSTRING CHANGED."`) but keeps the stale DB contract (`properties: ["old_flag"]`, missing `new_flag`).
- Add a brand-new executable `scripts/extra.sh` (without touching `SKILL.md`): `checkFreshness().fresh` stays **`true`**.
- Delete `scripts/run.py` (without touching `SKILL.md`): `checkFreshness().fresh` stays **`true`**, AND [`lib/catalog.mjs:321`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:321) merges remaining DB rows back into `tools`, resurrecting the deleted script as a **ghost tool** (`["demo/scripts/extra", "demo/scripts/run"]`)!

### Contract Extraction via `--help` Probes
[`lib/catalog.mjs:179-248`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:179-248) runs `PY_PROBE` (monkey-patching `argparse.ArgumentParser.print_help`), `NODE_PROBE` (monkey-patching `node:util.parseArgs`), raw `--help`, and `--omni-schema` in a scratch `cwd` with a 12s timeout.
- Live DB coverage across 374 tools: `330` have `inputSchema` (`235` with non-string types from probes/schemas, `59` all-string fallback, `36` empty `properties: {}`), `44` have **no `inputSchema`** (`args: unknown`).
- Flaws observed:
  1. **Fallback `parseHelp` leaks `--help` into tool schemas** (`16` tools, e.g. `guard-hooks/cli`, `local-llm/cli`, `tailscale-ops/cli`) and types **every** `--flag` as `"string"` ([`lib/catalog.mjs:206`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:206)) even for booleans (`--json`, `--dry-run`).
  2. **Hardcoded positional heuristic** at [`lib/catalog.mjs:200`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:200): `/(?<![\w-])([a-z][\w-]*)\s*(?:STATE|QUESTION|\.\.\.|$)/g` — `STATE|QUESTION` is leaked from one specific skill (`decision-model`) and mis-parses general usage lines.
  3. **Untrusted/side-effect risk in `mentionsHelp`** ([`lib/catalog.mjs:182`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:182)): any Python file `< 4096` bytes containing `__main__` is executed with `--help` even if it does not handle `--help`.

### Policy Fail-Closed Behaviour
- [`lib/policy.mjs:16-27,61-64`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/policy.mjs:16-27): **Solid fail-closed implementation.** Missing file, corrupt JSON, non-object JSON, missing tool entry, or non-boolean `enabled` (e.g. `"true"`, `1`, `null`) all fall back to `defaultVal = false`.
- **One subtle interaction**: [`lib/codemode.mjs:139`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:139) passes `Boolean(tool.enabled)` as `defaultVal` to `policyDecide(tool.id, Boolean(tool.enabled))`. That means if a tool is `enabled = 1` in `catalog.db` (e.g. from a prior `ensureBuilt`), removing its entry from `policy.json` (or corrupting `policy.json`) still lets the DB's cached `enabled = 1` grant execution (`test_codemode.mjs` explicitly tests this at `"a catalogue tool enabled in the DB runs without a policy entry"`). Policy is therefore fail-closed for *new* tools and explicit `false` overrides, but treats `catalog.db` as a secondary allow cache when `policy.json` is absent/corrupt.

---

## 5. Design Fit (Gateway Mode vs Shelf Mode & OpenAI `mcpfs`)

### Can a model find AND load a skill end-to-end in gateway mode?
**No — it fails both halves of the loop, and this workstation is currently running in gateway mode** (`~/.config/skills-frontline` = `gateway`; `/home/rodri/src/my-agent-skills/surface` contains only `omnicli -> ../omnicli`, confirmed via `sync_skills.sh:458-504,550-569`).

1. **Find breaks**:
   - At turn 0, harnesses receive only `omnicli` (`SKILL.md` + 1-line tool spec). Because `codemodeSection` is never called, the model receives **zero list of the 43 available skills/namespaces**.
   - Inside `codemode`, `searchTools()`/`api({ query })` only search tools, not skills: zero-tool skills (`leanrea`) are completely unreachable, and skill-intent queries return noisy/disabled tools (`agent-browser` query returned 4 noise/disabled tools in slots 2–5).
2. **Load breaks completely**:
   - Even after identifying a skill name (e.g. `agent-browser` or `leanrea`), `describeNamespace(name)` only returns `{ name, description, tools }` ([`lib/codemode.mjs:156`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:156)). It **never returns `skill.md_path`, `skill.path`, or the `SKILL.md` body (`instructions`)**.
   - The QuickJS sandbox has no filesystem access, and all `skill-catalog` tools (`skill-catalog/scripts/agent_search`, `build_catalog`, `rg_retrieve`) are **disabled by policy**.
   - Therefore, in gateway mode, a model **cannot discover a skill's `SKILL.md` path or read its instructions through `omnicli`**. It must either switch back to `shelf` mode (Pi's model, [`docs/skills.md:43-45`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/docs/skills.md:43-45)) or fall back to shell-scanning `~/src/my-agent-skills` (which `AGENTS.md` explicitly forbids).
   - Minor `sync_skills.sh` drift: `apply_frontline_surface` ([`sync_skills.sh:563-568`](/home/rodri/src/my-agent-skills/sync_skills.sh:563-568)) falls back to `archived/$gateway` while `apply_frontline` ([`sync_skills.sh:482`](/home/rodri/src/my-agent-skills/sync_skills.sh:482)) uses `orchestration/omnicli`.

### Comparison with OpenAI `mcpfs`
OpenAI's `mcpfs` (`github.com/openai/mcpfs`) mounts MCP servers as a read-only filesystem (`tools/` as executable scripts, `resources/` as lazy files, `skills/` as `SKILL.md` directories, and a root `search` command returning **concrete paths** across tools, resources, and skills).

- **One piece worth adopting**: **Make search return first-class skill entries with their canonical `SKILL.md` path (path-returning skill discovery)** — i.e., surface `skills/<name>/SKILL.md` (`md_path`) alongside matching tools in `api({ query })` / `describeNamespace()` (backed by the already-populated `docs` FTS5 table). That single addition closes the gateway-mode find→load gap without needing FUSE, because every host harness already has a native file-read tool once `omnicli` returns the `SKILL.md` path. (Do **not** adopt FUSE mounting or bash-script-per-tool execution; QuickJS-WASM batching + `models.*` is strictly better for multi-call plans.)

---

## 6. Verification of Prior-Chat Claims

| Claim | Verdict | Evidence |
| :--- | :--- | :--- |
| **C1**: `codemodeSection` is vendored but never called by `omnicli` host code. | **VERIFIED** | Defined/exported at [`lib/pi-discovery.mjs:83`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/pi-discovery.mjs:83). `grep -rn "codemodeSection" orchestration/omnicli/` matches only lines 38, 70, and 83 of `lib/pi-discovery.mjs` (0 callers in `lib/`, `omnicli.mjs`, `plugin/`, `hooks/`, or `tests/`). Bonus finding: `renderCodemodeDescription()` ([`lib/codemode.mjs:24`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:24)) is also unused in production (only unit-tested). |
| **C2**: The `docs` FTS5 table is populated but never queried anywhere in `lib/`. | **VERIFIED** | Schema created at [`lib/catalog.mjs:15`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:15); populated at [`lib/catalog.mjs:287,290,300`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:287) (43 rows verified in `~/.local/share/omnicli/catalog.db`). Zero `SELECT ... FROM docs` or `MATCH` queries exist anywhere in `lib/` or `omnicli.mjs`. |
| **C3**: Catalog fingerprint covers only `SKILL.md` files + `catalog.mjs`, not tool scripts. | **VERIFIED** | [`lib/catalog.mjs:249-258`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:249-258) hashes only `lib/catalog.mjs` (`mtimeMs:size`) and `skills[name].md_path` (`SKILL.md` `mtimeMs:size`). Empirically confirmed in `/tmp` fixture: editing a `.py` script's docstring and flags, adding a new `.sh` script, and deleting `.py` all left `checkFreshness().fresh === true`. |

---

## `mutants_tested`

All negative-control mutations ran in an isolated `/tmp/omnicli-mutant-*` copy of `orchestration/omnicli` (symlinked `node_modules`), verified GREEN before mutation (`exit 0`), RED under each mutant (`exit 1`), and GREEN again after restoration (`exit 0`), then deleted. `git status --short orchestration/omnicli` confirmed zero workspace modifications.

1. **`turn-0-budget-bloat`**:
   - **Mutation**: Appended `\n` + 900 `'x'` chars to `SKILL.md` in scratch copy (pushing turn-0 tokens from `413` to `638` over `2551` chars, above `MAX_TURN0_TOKENS = 600`).
   - **Command**: `node --test tests/test_lean_budget.mjs`
   - **Red result**: `exit 1` (`pass 2, fail 1`) — `AssertionError [ERR_ASSERTION]: turn-0 payload is 638 tokens over 2551 chars (limit < 600): SKILL.md 2137 chars, exec spec (EXEC_TOOL_SPEC export) 192 chars, routing (ROUTING string literals) 222 chars`.
   - **Restored**: `exit 0` (`413` tokens).
2. **`catalog-constant-fingerprint`**:
   - **Mutation**: Replaced `return hash.digest("hex").slice(0, 16);` in `lib/catalog.mjs:257` with `return "0000000000000000";`.
   - **Command**: `node --test tests/test_catalog.mjs`
   - **Red result**: `exit 1` (`pass 7, fail 1`) — `✖ ensureBuilt and checkFreshness move fresh -> stale -> fresh` (`AssertionError [ERR_ASSERTION]: Expected values to be strictly equal` on `stale.stale === true`).
   - **Restored**: `exit 0` (`8/8 pass`).
3. **`policy-fail-open-default`**:
   - **Mutation**: Flipped `export function decide(toolId, defaultVal = false)` in `lib/policy.mjs:61` to `defaultVal = true`.
   - **Command**: `node --test tests/test_policy.mjs`
   - **Red result**: `exit 1` (`pass 17, fail 1`) — `✖ decide fails closed for missing, disabled and malformed entries`.
   - **Restored**: `exit 0` (`18/18 pass`).

---

## Ranked Next Actions (max 5)

1. **Close the gateway-mode find→load gap using `docs` FTS5 + `md_path` (or switch frontline to `shelf`)**
   - **Change**: Wire `skill.md_path` (and optionally a `searchSkills(q)` / skill-hit section in `api({ query })` backed by the existing `docs` FTS5 table) into `buildDiscoveryCatalog()` ([`lib/codemode.mjs:155-168`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:155-168)) and `describeNamespace()` so models in gateway mode can search zero-tool skills (`leanrea`) and get concrete `SKILL.md` paths to read. Alternatively, if gateway mode is dropped in favor of Pi's `shelf` mode, remove dead `docs` FTS5 and `codemodeSection`.
   - **Cost / Risk**: Low–Medium (~40–80 LOC; watch the `1,800` non-test LOC budget — currently `1,701`, 99 LOC headroom) / Low risk (additive discovery fields; update `tests/pi-parity.mjs` expectations if `api()` output changes).
2. **Exclude disabled-by-policy tools from `sandboxTools` and `discoveryCatalog`**
   - **Change**: Filter `tools` through `decideFn(tool.id, Boolean(tool.enabled))` before building `sandboxTools` and `discoveryCatalog` in [`lib/codemode.mjs:135-168`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/codemode.mjs:135-168) (matching Pi [`execute.js:476`](/home/rodri/.pi/agent/install/releases/1.8.0/node_modules/@earendil-works/pi-coding-agent/dist/extensions/codemode/execute.js:476)), or expose disabled count only via an opt-in diagnostic. Immediately eliminates the 6/8 disabled-tool flooding on `"memory"` and stops advertising 147 uncallable tools in `ALL_TOOLS`.
   - **Cost / Risk**: Low (~10 LOC) / Low risk (verify `tests/test_codemode.mjs` & `tests/pi-parity.mjs` case `A14` which currently expects a policy-error message on direct call to a disabled tool — keep direct-call rejection message or update test contract explicitly).
3. **Include tool scripts in `fingerprint()`, stop ghost-tool resurrection, and `VACUUM` on rebuild**
   - **Change**: Hash discovered script paths + `mtimeMs:size` inside `fingerprint()` ([`lib/catalog.mjs:249-258`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:249-258)), remove the stale-DB fallback append at [`lib/catalog.mjs:321`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:321) (or only keep `subcommand` rows whose `parent` still exists on disk), and run `VACUUM` after `ensureBuilt` rebuilds (reclaims ~16.9 MB of dead freelist pages in `catalog.db`).
   - **Cost / Risk**: Low (~25 LOC) / Low risk (slightly more `statSync` calls in `checkFreshness`, ~1–2 ms for ~130 scripts).
4. **Harmonize output-size caps across CLI, MCP, and OpenCode plugin**
   - **Change**: Align `DEFAULT_MAX_BYTES` in [`lib/mcp.mjs:13`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/mcp.mjs:13) and `CAP` in [`plugin/omnicli-route.js:7`](/home/rodri/src/my-agent-skills/orchestration/omnicli/plugin/omnicli-route.js:7) with `executeCodemode`'s `maxOutputTokens` truncation-with-spill (e.g. pass `maxOutputTokens: Math.floor(maxBytes / 4)` into `executeCodemode` instead of letting codemode return 20–40 KB only for MCP to hard-refuse it as an error).
   - **Cost / Risk**: Low (~10 LOC) / Low risk (check `tests/test_mcp.mjs` `"oversize result is refused"` contract before changing refusal semantics).
5. **Add cleanup/GC for `sessions/`, `plans/`, and deduplicate `/cli` + script pairs / `parseHelp` noise**
   - **Change**: Unlink `plan-*.mjs` in a `finally` block in [`plugin/omnicli-route.js:92-115`](/home/rodri/src/my-agent-skills/orchestration/omnicli/plugin/omnicli-route.js:92-115), prune stale/empty session files older than e.g. 30 days in `~/.local/share/omnicli/sessions/`, strip `--help` from `parseHelp` flags ([`lib/catalog.mjs:199`](/home/rodri/src/my-agent-skills/orchestration/omnicli/lib/catalog.mjs:199)), and wire or delete dead `codemodeSection` / `renderCodemodeDescription`.
   - **Cost / Risk**: Low (~30 LOC; deleting dead exports actually *reclaims* LOC budget) / Low risk.
