# Agent Skills (`agent-skills`)

[![Spec](https://img.shields.io/badge/spec-agentskills.io-blue.svg)](https://agentskills.io/specification)
[![Routing](https://img.shields.io/badge/loading-Shelf%20Mode-blue.svg)](AGENTS.md)
[![Verification](https://img.shields.io/badge/verification-Kem%20Gates-green.svg)](glitch-cat/kem-mode/SKILL.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A production-engineered collection of <!-- skills-summary:begin -->**42 autonomous AI agent skills** grouped across **6 domains**<!-- skills-summary:end --> and unified by a single discovery and verification architecture.

Built on the open [agentskills.io](https://agentskills.io) specification, with shelf-mode harness skill loading, native Code Mode, deterministic guardrails, and grounded verification gates. Agent routing lives in [`AGENTS.md`](AGENTS.md) (`CLAUDE.md` and `GEMINI.md` point to it).

## Architecture

1. **Agent Skills Open Specification** — every skill declares YAML frontmatter (`name`, `description`), progressive disclosure through `SKILL.md`, and relative references to its scripts and assets.
2. **Native Code Mode** — harnesses load every active skill's frontmatter (shelf mode); agents run multi-step plans with each harness's native Code Mode (`execute` in OpenCode, `codemode`/`tool_search` in Pi) and return concise synthesized results instead of dumping tool output into context.
3. **Grounded Verification** — a gate that cannot fail is not a gate. Checks are run against both a clean input and mutated negative controls, with `--json` output for machine-readable gates.
4. **Typed CLI contracts** — semantic `metavar` placeholders and typed parser contracts expose structured parameters instead of untyped strings.

## Skills by Domain

<!-- skills:begin -->
### `academic/` (9)

- [`academic-pipeline-v2`](academic/academic-pipeline-v2/SKILL.md) — Canvas+Zoom notes pipeline -> OKF/ICM -> HTML.
- [`agent-reach`](academic/agent-reach/SKILL.md) — Read-only web/social research (Reddit, X, GitHub, RSS).
- [`canvas-cli`](academic/canvas-cli/SKILL.md) — Read Canvas LMS courses, assignments, grades, files.
- [`cornell-notes`](academic/cornell-notes/SKILL.md) — Markdown notes -> print-ready Cornell HTML + Anki.
- [`edstem-cli`](academic/edstem-cli/SKILL.md) — Read and post Ed Discussion and Ed Courses.
- [`icm-architect`](academic/icm-architect/SKILL.md) — Design/restructure folders or vaults into ICM workspaces.
- [`markitdown-cli`](academic/markitdown-cli/SKILL.md) — PDF/DOCX/PPTX/XLSX/HTML/EPUB/images -> Markdown.
- [`okf-architect`](academic/okf-architect/SKILL.md) — Create/update/validate/query OKF v0.3 bundles.
- [`zoom-recorder`](academic/zoom-recorder/SKILL.md) — Download/transcribe Zoom cloud recordings (VTT, slides).

### `engineering/` (3)

- [`blood`](engineering/blood/SKILL.md) — Write, test and ship Blood code, or work on the Blood compiler. Use when a task touches `.blood` files, a `package.blood` or `workspace.blood`, a Blood store directory, `@derive`, the compiler under `compiler/`, or a Blood diagnostic that needs decoding.
- [`gws-cli`](engineering/gws-cli/SKILL.md) — Google Workspace CLI: Docs and Drive auth/read/write.
- [`leanrea`](engineering/leanrea/SKILL.md) — Reverse engineer binaries, APKs, DBs, pcaps, firmware.

### `glitch-cat/` (10)

- [`guard-hooks`](glitch-cat/guard-hooks/SKILL.md) — Code-enforced guardrails and protected-file locks.
- [`kem-apiv-loop`](glitch-cat/kem-apiv-loop/SKILL.md) — APIV loop for multi-step changes; parallel slice build and branch verify.
- [`kem-graph-memory`](glitch-cat/kem-graph-memory/SKILL.md) — OKF graph memory: SQLite graph, gates, RAG, HTML.
- [`kem-mode`](glitch-cat/kem-mode/SKILL.md) — Kem operating front door, principles, triggers (/kem-mode).
- [`kem-mrsi-loop`](glitch-cat/kem-mrsi-loop/SKILL.md) — MRSI performance loop: measure, rank, split, improve.
- [`kem-no-comments`](glitch-cat/kem-no-comments/SKILL.md) — Strip redundant code comments; encode as types/tests.
- [`kem-observe`](glitch-cat/kem-observe/SKILL.md) — Local Langfuse tracing across harnesses.
- [`kem-skill-fix`](glitch-cat/kem-skill-fix/SKILL.md) — Audit a SKILL.md with the six-tier fix-your-harness pipeline (tag/scriptify, trace, verify-for-real, fresh judge, prune, hooks), apply decided tag/prune/ hook fixes from a decisions.json, and maintain the per-skill .skill-fix- state.json ledger. Use for "audit this skill", "tag my SKILL.md", "fix your harness", "skill-fix this", or "which bundled scripts does this skill never name". The script never decides tags or prunes itself — an agent or the operator decides, kem-skill-fix applies and verifies.
- [`repo-doctor`](glitch-cat/repo-doctor/SKILL.md) — Audit/scaffold repo routing, README drift, hooks, and comment baselines.
- [`verification`](glitch-cat/verification/SKILL.md) — Verification runner: UI checks, diffs, probes, replay.

### `hardware/` (8)

- [`audiocpp`](hardware/audiocpp/SKILL.md) — Local STT/TTS, alignment, diarization, voice cloning.
- [`decision-model`](hardware/decision-model/SKILL.md) — Typed local bool/choice/score/box decisions (:8083).
- [`embed-rerank`](hardware/embed-rerank/SKILL.md) — Local embeddings, rerank, ColBERT skill router.
- [`llama-build`](hardware/llama-build/SKILL.md) — Track/rebuild upstream llama.cpp trees and patches.
- [`local-llm`](hardware/local-llm/SKILL.md) — Query offline local LLM coder/writer on :8080.
- [`model-layer`](hardware/model-layer/SKILL.md) — Local model servers, launchers, health, VRAM (:8000).
- [`skill-catalog`](hardware/skill-catalog/SKILL.md) — Build/search static frontmatter skill catalog (:8091).
- [`tailscale-ops`](hardware/tailscale-ops/SKILL.md) — Tailnet nodes, serve exposure, file transfer.

### `multimodal/` (5)

- [`agent-browser`](multimodal/agent-browser/SKILL.md) — Web browser automation: snapshots, actions, CDP.
- [`agent-desktop`](multimodal/agent-desktop/SKILL.md) — Native Ubuntu/GNOME app control via AT-SPI2.
- [`design-pack`](multimodal/design-pack/SKILL.md) — Strict design packs: tokens, states, drift gates.
- [`doc-layout`](multimodal/doc-layout/SKILL.md) — Complex/multi-column PDFs -> structured Markdown.
- [`ocr-cli`](multimodal/ocr-cli/SKILL.md) — Local OCR hub: images/PDFs/slides -> Markdown (:8082).

### `orchestration/` (7)

- [`cf-architect`](orchestration/cf-architect/SKILL.md) — Cloudflare architecture, deployment, tunnels, budget.
- [`gemini-studio`](orchestration/gemini-studio/SKILL.md) — Gemini AI Studio hosted inference, embeddings, sandbox.
- [`github-architect`](orchestration/github-architect/SKILL.md) — Git/GitHub hygiene: guarded commits, sync, privacy.
- [`isolate-run`](orchestration/isolate-run/SKILL.md) — Capability-gated Deno isolate for untrusted JS/TS.
- [`mcp-mounts`](orchestration/mcp-mounts/SKILL.md) — Manage mcpfs FUSE mounts, search, help, and calls.
- [`readme-check`](orchestration/readme-check/SKILL.md) — Check READMEs for broken links, drift, stale rows.
- [`subagent-spaces`](orchestration/subagent-spaces/SKILL.md) — Rootless Podman sandboxes for untrusted/parallel runs.
<!-- skills:end -->

## Quickstart

### Traditional agent discovery (`agentskills.io`)

Point your harness at `surface/` (generated flat symlink view of every active skill) or the domain directories:

- **OpenCode**: set `"skills": ["/path/to/agent-skills/surface"]` in `opencode.json`.
- **Claude Code / Gemini CLI / Cursor / Pi**: symlink or copy skills from `surface/` into your harness skills path.

### Native Code Mode

Each harness runs multi-step plans natively (`execute` in OpenCode, `codemode`/`tool_search` in Pi). Skills are discovered from harness-loaded frontmatter and read with the native read tool, returning only the synthesized result to the conversation.

## License

Released under the [MIT License](LICENSE).
