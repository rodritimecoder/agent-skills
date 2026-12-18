# Agent Skills (`agent-skills`)

[![Spec](https://img.shields.io/badge/spec-agentskills.io-blue.svg)](https://agentskills.io/specification)
[![Code Mode](https://img.shields.io/badge/runtime-Code--Mode%20%7C%20Omnicli-orange.svg)](orchestration/omnicli/SKILL.md)
[![Verification](https://img.shields.io/badge/verification-Kem%20Gates%20-green.svg)](glitch-cat/kem-mode/SKILL.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A production-engineered collection of **48 autonomous AI agent skills** grouped by domain and unified by a single discovery and verification architecture.

Built on the open [agentskills.io](https://agentskills.io) specification, with Code-Mode tool execution through `omnicli`, deterministic guardrails, and grounded verification gates.

## Architecture

1. **Agent Skills Open Specification** — every skill declares YAML frontmatter (`name`, `description`), progressive disclosure through `SKILL.md` under 500 lines, and relative references to its scripts and assets.
2. **Code Mode via `omnicli`** — agents run multi-step plans in a sandbox and return concise synthesized results instead of dumping tool output into context.
3. **Grounded Verification** — a gate that cannot fail is not a gate. Checks are run against both a clean input and mutated negative controls, with `--json` output for machine-readable gates.
4. **Typed CLI contracts** — semantic `metavar` placeholders and typed parser contracts expose structured parameters instead of untyped strings.

## Skills by Domain

### `academic/` (9)

- [`academic-pipeline-v2`](academic/academic-pipeline-v2/SKILL.md) — text-first university notes pipeline from ingest through review
- [`agent-reach`](academic/agent-reach/SKILL.md) — internet and social-media research router
- [`canvas-cli`](academic/canvas-cli/SKILL.md) — Canvas LMS courses, assignments, grades, files and calendar
- [`cornell-notes`](academic/cornell-notes/SKILL.md) — Markdown notes to print-ready Cornell Notes HTML with self-quiz
- [`edstem-cli`](academic/edstem-cli/SKILL.md) — Ed Discussion and Ed Courses threads, search and posting
- [`icm-architect`](academic/icm-architect/SKILL.md) — design processes and knowledge bases as ICM workspaces
- [`markitdown-cli`](academic/markitdown-cli/SKILL.md) — convert PDF, Office and other documents to Markdown
- [`okf-architect`](academic/okf-architect/SKILL.md) — Open Knowledge Format v0.3 bundles: author, migrate, validate
- [`zoom-recorder`](academic/zoom-recorder/SKILL.md) — Zoom cloud recording transcripts, slides and metadata

### `engineering/` (2)

- [`gws-cli`](engineering/gws-cli/SKILL.md) — Google Workspace CLI authentication and operations
- [`leanrea`](engineering/leanrea/SKILL.md) — reverse-engineer shipped software with local CLI tools

### `glitch-cat/` (16)

- [`apiv-loop`](glitch-cat/apiv-loop/SKILL.md) — Align → Plan → Implement → Verify loop for multi-slice work
- [`design-tokens`](glitch-cat/design-tokens/SKILL.md) — design-token layer and stdlib-only page renderer
- [`guard-hooks`](glitch-cat/guard-hooks/SKILL.md) — deterministic pre-execution guardrails and protected-file locks
- [`kem-graph-memory`](glitch-cat/kem-graph-memory/SKILL.md) — SQLite knowledge graph with k-hop traversal and deduplication
- [`kem-mode`](glitch-cat/kem-mode/SKILL.md) — operating front door, steering principles and trigger table
- [`kem-no-comments`](glitch-cat/kem-no-comments/SKILL.md) — strip and categorize code comments with a fresh reviewer
- [`kem-observe`](glitch-cat/kem-observe/SKILL.md) — local Langfuse observability for agent turns
- [`kem-pi`](glitch-cat/kem-pi/skills/guard-hooks-pi/SKILL.md) — Kem guard rails packaged as a Pi extension and skill
- [`kem-skill-fix`](glitch-cat/kem-skill-fix/SKILL.md) — six-tier SKILL.md audit and repair pipeline
- [`memory`](glitch-cat/memory/SKILL.md) — four-layer markdown agent memory: transcripts, notes, wiki, header
- [`output-meter`](glitch-cat/output-meter/SKILL.md) — advisory reply-quality scoring with named filler invariants
- [`parallel-test-lane`](glitch-cat/parallel-test-lane/SKILL.md) — partition regression tests into isolated and parallel lanes
- [`search-read-lane`](glitch-cat/search-read-lane/SKILL.md) — deterministic search → gate → read → inject retrieval lane
- [`semantic-cache`](glitch-cat/semantic-cache/SKILL.md) — verified response cache with vector similarity bypass
- [`state-compactor`](glitch-cat/state-compactor/SKILL.md) — zero-loss session state ledger for long-running work
- [`verification`](glitch-cat/verification/SKILL.md) — hands-and-eyes verification stack and repository harness generator

### `hardware/` (8)

- [`audiocpp`](hardware/audiocpp/SKILL.md) — local speech-to-text, text-to-speech, alignment and voice cloning
- [`decision-model`](hardware/decision-model/SKILL.md) — calibrated yes/no, choice, score and visual grounding
- [`embed-rerank`](hardware/embed-rerank/SKILL.md) — local embeddings, cross-encoder reranking and MaxSim scoring
- [`llama-build`](hardware/llama-build/SKILL.md) — maintain llama.cpp builds, patches and binary provenance
- [`local-llm`](hardware/local-llm/SKILL.md) — query the local LLM slot
- [`model-layer`](hardware/model-layer/SKILL.md) — inventory and operate every local model server
- [`skill-catalog`](hardware/skill-catalog/SKILL.md) — static frontmatter skill catalog and vectorless search
- [`tailscale-ops`](hardware/tailscale-ops/SKILL.md) — tailnet status, serve exposure and cross-device copies

### `multimodal/` (5)

- [`agent-browser`](multimodal/agent-browser/SKILL.md) — atomic observe/intend/act browser loop
- [`design-pack`](multimodal/design-pack/SKILL.md) — reusable visual look packs, references, tokens and components
- [`doc-layout`](multimodal/doc-layout/SKILL.md) — layout-aware document parsing with region detection
- [`ocr-cli`](multimodal/ocr-cli/SKILL.md) — LightOnOCR document transcription with optional grounding
- [`playwright`](multimodal/playwright/SKILL.md) — drive a real browser through Playwright over CDP

### `orchestration/` (7)

- [`cf-architect`](orchestration/cf-architect/SKILL.md) — Cloudflare deploys, hosting, scaling and tunnels
- [`gemini-studio`](orchestration/gemini-studio/SKILL.md) — Google AI Studio / Gemini free-tier hosted inference
- [`github-architect`](orchestration/github-architect/SKILL.md) — commit/push hygiene, sync, private repos and secret shields
- [`isolate-run`](orchestration/isolate-run/SKILL.md) — run untrusted JS/TS in a capability-gated V8 isolate
- [`omnicli`](orchestration/omnicli/SKILL.md) — exec-only Code Mode gateway over the workstation tool catalog
- [`readme-check`](orchestration/readme-check/SKILL.md) — gate repository README faces against files on disk
- [`subagent-spaces`](orchestration/subagent-spaces/SKILL.md) — isolated, resource-pinned parallel worker environments

### Root (1)

- [`repo-fixup`](repo-fixup/SKILL.md) — bring a repository into ICM routing and docs-gate compliance

## Quickstart

### Traditional agent discovery (`agentskills.io`)

Point your harness at the repository root or a flat symlink surface of the skill directories:

- **OpenCode**: set `"skills": ["/path/to/agent-skills"]` in `opencode.json`.
- **Claude Code / Gemini CLI / Cursor / Pi**: symlink or copy the skill directories into your harness skills path.

### Code Mode (`omnicli`)

`omnicli` exposes the catalog inside one sandboxed plan: discover tools with `searchTools`, read contracts with `describeTool`, and call them as `await tools.*`, returning only the synthesized result.

## License

Released under the [MIT License](LICENSE).
