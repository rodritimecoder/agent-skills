---
name: skill-catalog

description: >
  Static frontmatter skill catalog and vectorless skill search. Build a deterministic JSONL
  catalog (name, description, path) from canonical SKILL.md frontmatter, then search it with
  ripgrep skill discovery plus an LLM-in-the-loop re-ranker on the :8091 llm-aux slot — no
  embedding vectors and no :8084 embed dependency. Use this skill to rebuild the catalog, run
  a search, or change the search contract.

compatibility: "Static build needs only python3 (stdlib, no PyYAML). The search arm needs the :8091 llm-aux slot answering plain /v1/chat/completions."
allowed-tools: "Bash(python3:*) Read"
---

# Skill Catalog (`skill-catalog`)

The machine's static catalog of skills, plus the vectorless search arm that turns
a natural-language request into a skill name without any embedding index. The
catalog is a plain JSONL file built from SKILL.md frontmatter; search is ripgrep
for candidate recall followed by an LLM re-rank on the `:8091` llm-aux slot.

## Step map (D/P/H)

- [D] Build JSONL catalog — `scripts/build_catalog.py`
- [D] Ripgrep recall over catalog — `scripts/rg_retrieve.py`
- [P] Ensure :8091 via llama-rig; LLM re-rank or ABSTAIN
- [H] Escalate ABSTAIN; approve search-contract changes

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Run `<command> --help`
for flags and exit codes; structured data goes to stdout, diagnostics to stderr.

- `scripts/build_catalog.py` — Static JSONL skill-catalog builder; CLI `python3 scripts/build_catalog.py --skills-root <repo> --out <skills.jsonl> [--json]` (`main()`).
- `scripts/rg_retrieve.py` — Ripgrep retrieval over the catalog JSONL; CLI `python3 scripts/rg_retrieve.py --catalog <skills.jsonl> --query "<q>" [--top-k N] [--terms <csv>] [--json]` (`main()`; importable `search(terms, catalog_path, top_k)`).
- `scripts/agent_search.py` — Agentic search loop over `:8091` (LLM re-rank / `ABSTAIN`); CLI `python3 scripts/agent_search.py "<query>" [--catalog <skills.jsonl>] [--llm-url <url>] [--max-steps N] [--json]` (`main()`; importable `run(query, catalog_path, ...)`).

## The static catalog — `build_catalog.py`

```bash
python3 hardware/skill-catalog/scripts/build_catalog.py \
  --skills-root /path/to/repo --out /home/rodri/.cache/skill-catalog/skills.jsonl
```

- **Discovery:** walks `--skills-root` for every `SKILL.md`, skipping `surface/`,
  `.apiv/`, `archived/`, `.git`, `.t3`, and `node_modules` at any depth. It does
  not follow symlinks, so a skill's canonical home (e.g. `hardware/model-layer/`)
  is found once rather than through its root-level symlink.
- **Frontmatter:** parsed with a minimal hand-rolled YAML reader (no PyYAML) that
  handles `key: value`, quoted scalars, and folded (`description: >`) / literal
  (`description: |`) block scalars. Case and punctuation are preserved.
- **Output:** one JSON object per line — `{"name", "description", "path"}` —
  sorted deterministically by name, deduped one-home-per-name, `description`
  truncated to 1024 chars, `path` repo-relative to the SKILL.md file.
- **Determinism:** the same tree always yields byte-identical output. The build
  prints the entry count and byte count to stdout, writes to `--out` (parents
  created), and exits 0.

### JSONL schema

| Key | Type | Meaning |
| :--- | :--- | :--- |
| `name` | string | Skill name (frontmatter `name`); skills without one are skipped. |
| `description` | string | Frontmatter `description`, ≤ 1024 chars, case/punctuation preserved. |
| `path` | string | Repo-relative path to the skill's `SKILL.md`. |

## ripgrep skill discovery

Search uses the absolute ripgrep binary — never a `PATH` lookup, never a shell
interpolation of untrusted text:

- **Binary:** `/home/rodri/.pi/agent/bin/rg` (v15.2.0).
- **Invocation:** `subprocess.run([RG, ...], ...)` with a list `argv` and
  `shell=False`. Query text is a list element, not a shell string — never
  `shell-interpolate` user or skill text into a command line.
- **Recall:** `rg` scans the catalog (or the `SKILL.md` corpus) for candidate
  names/descriptions; it is a recall step only, not a ranking step.

## LLM-in-the-loop search — the six-search / ABSTAIN contract

The search arm narrows ripgrep candidates with the `:8091` llm-aux slot:

- **Model:** the registered `:8091` llm-aux slot (LFM3-1.7B-Uncensored-AD Q4_K_M),
  plain `/v1/chat/completions`, JSON output, **no native tool calls**.
- **Bring-up:** `llama-rig ensure llm-aux` (pre-approved).
- **Budget:** at most **6 search steps** — each step runs one `rg` recall and one
  LLM re-rank, then either answers with a skill name/path or refines the query.
- **ABSTAIN:** when no skill matches with confidence, the arm returns an explicit
  `ABSTAIN` rather than a forced best guess.

## Untouched

- **omnicli's exec-only gate** is never used for search; discovery and re-rank run
  through `rg` + `:8091` directly.
- **`:8084` embed** is never touched — no embeddings, no vector index, no new port,
  and no `ports.json` edit.
- **`:8080` and `:8084` slots** stay as-is; the only model touched is `:8091`.
