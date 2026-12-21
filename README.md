# Agent Skills (`agent-skills`)

[![Spec](https://img.shields.io/badge/spec-agentskills.io-blue.svg)](https://agentskills.io/specification)
[![Code Mode](https://img.shields.io/badge/runtime-Code--Mode%20%7C%20Omnicli-orange.svg)](orchestration/omnicli/SKILL.md)
[![Verification](https://img.shields.io/badge/verification-Kem%20Gates-green.svg)](glitch-cat/kem-mode/SKILL.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A production-engineered collection of **38 autonomous AI agent skills** grouped across **6 domains** and unified by a single discovery and verification architecture.

Built on the open [agentskills.io](https://agentskills.io) specification, with Code-Mode tool execution through `omnicli`, deterministic guardrails, and grounded verification gates.

## Architecture

1. **Agent Skills Open Specification** — every skill declares YAML frontmatter (`name`, `description`), progressive disclosure through `SKILL.md`, and relative references to its scripts and assets.
2. **Code Mode via `omnicli`** — agents run multi-step plans in a QuickJS-WASM sandbox (`codemode{code}`) and return concise synthesized results instead of dumping tool output into context.
3. **Grounded Verification** — a gate that cannot fail is not a gate. Checks are run against both a clean input and mutated negative controls, with `--json` output for machine-readable gates.
4. **Typed CLI contracts** — semantic `metavar` placeholders and typed parser contracts expose structured parameters instead of untyped strings.

## Skills by Domain

### `academic/` (9)

- [`academic-pipeline-v2`](academic/academic-pipeline-v2/SKILL.md) — text-first university notes pipeline from ingest through review
- [`agent-reach`](academic/agent-reach/SKILL.md) — read-only online and social-media research across web, GitHub, Reddit, X, and YouTube
- [`canvas-cli`](academic/canvas-cli/SKILL.md) — Canvas LMS courses, assignments, grades, files, and calendar
- [`cornell-notes`](academic/cornell-notes/SKILL.md) — Markdown notes to print-ready Cornell Notes HTML with cues, self-quiz, and Anki export
- [`edstem-cli`](academic/edstem-cli/SKILL.md) — Ed Discussion and Ed Courses threads, lessons, search, and posting
- [`icm-architect`](academic/icm-architect/SKILL.md) — design processes, repos, and vaults as ICM (folder-as-agent) workspaces
- [`markitdown-cli`](academic/markitdown-cli/SKILL.md) — convert PDF, Office, HTML, images, and URLs to Markdown
- [`okf-architect`](academic/okf-architect/SKILL.md) — Open Knowledge Format v0.3 bundles: author, migrate, validate, and query
- [`zoom-recorder`](academic/zoom-recorder/SKILL.md) — Zoom cloud recording transcripts, slide keyframes, and metadata

### `engineering/` (2)

- [`gws-cli`](engineering/gws-cli/SKILL.md) — Google Workspace CLI for auth, Google Docs, and Drive operations
- [`leanrea`](engineering/leanrea/SKILL.md) — reverse-engineer shipped software, binaries, APKs, and bundles with plain local CLI tools

### `glitch-cat/` (7)

- [`guard-hooks`](glitch-cat/guard-hooks/SKILL.md) — deterministic pre-execution guardrails, path-tiered `rm`, and protected-file locks
- [`kem-apiv-loop`](glitch-cat/kem-apiv-loop/SKILL.md) — Align → Plan → Implement → Verify loop for multi-step features, ports, and refactors
- [`kem-icm`](glitch-cat/kem-icm/SKILL.md) — ICM routing audit, 6-tier `SKILL.md` compliance, and read-only comment census (unifies `repo-fixup` + `kem-skill-fix`)
- [`kem-mode`](glitch-cat/kem-mode/SKILL.md) — operating front door: 37 steering principles, Kem-skill triggers, hooks, and `/kem-mode` contract
- [`kem-no-comments`](glitch-cat/kem-no-comments/SKILL.md) — strip redundant or excuse code comments via fresh read-only review and census ratchet
- [`kem-observe`](glitch-cat/kem-observe/SKILL.md) — local Langfuse tracing and observability across OpenCode, Pi, and Antigravity harnesses
- [`verification`](glitch-cat/verification/SKILL.md) — hands-and-eyes verification stack (`verify-app`): CDP/ARIA, CLI/HTTP, pixel diffs, flake checks, and mutation controls

### `hardware/` (8)

- [`audiocpp`](hardware/audiocpp/SKILL.md) — local speech-to-text, text-to-speech, forced alignment, diarization, and voice cloning
- [`decision-model`](hardware/decision-model/SKILL.md) — calibrated local decision and visual grounding engine (`bool`, `choice`, `score`, bounding boxes)
- [`embed-rerank`](hardware/embed-rerank/SKILL.md) — local vector embeddings, cross-encoder reranking, and ONNX ColBERT MaxSim skill routing
- [`llama-build`](hardware/llama-build/SKILL.md) — track, rebuild, and document upstream `llama.cpp` builds and model-specific patches
- [`local-llm`](hardware/local-llm/SKILL.md) — query the primary offline local LLM coder/writer slot
- [`model-layer`](hardware/model-layer/SKILL.md) — manage local model servers, launchers, health checks, VRAM budget, and `llama-rig` swapping
- [`skill-catalog`](hardware/skill-catalog/SKILL.md) — static frontmatter JSONL skill catalog with ripgrep + LLM reranking
- [`tailscale-ops`](hardware/tailscale-ops/SKILL.md) — tailnet node status, declared serve exposure, and cross-device file transfers

### `multimodal/` (5)

- [`agent-browser`](multimodal/agent-browser/SKILL.md) — atomic observe/intend/act browser step-loop protocol with perception bundles and stale detection
- [`design-pack`](multimodal/design-pack/SKILL.md) — reusable, enforceable visual design packs with tokens, states, and component specs
- [`doc-layout`](multimodal/doc-layout/SKILL.md) — layout-aware document parsing (ONNX region detection + VLM OCR) into structured Markdown
- [`ocr-cli`](multimodal/ocr-cli/SKILL.md) — local OCR hub turning images, PDFs, slides, and screenshots into Markdown with optional grounding
- [`playwright`](multimodal/playwright/SKILL.md) — drive a real browser through Playwright over CDP with accessible locators and screenshots

### `orchestration/` (7)

- [`cf-architect`](orchestration/cf-architect/SKILL.md) — Cloudflare architecture, Workers/Durable Objects/Containers, free-tier budget math, and Tunnels
- [`gemini-studio`](orchestration/gemini-studio/SKILL.md) — Google AI Studio / Gemini free-tier hosted inference: typed decisions, embeddings, and bash subagent
- [`github-architect`](orchestration/github-architect/SKILL.md) — commit/push hygiene via `git-sync`, secret/blob shielding, and repository sync
- [`isolate-run`](orchestration/isolate-run/SKILL.md) — run untrusted JS/TS in a capability-gated Deno V8 isolate with allow-lists and heap caps
- [`omnicli`](orchestration/omnicli/SKILL.md) — exec-only Code Mode gateway over the workstation tool catalog
- [`readme-check`](orchestration/readme-check/SKILL.md) — config-driven README drift checker for broken relative links, absolute paths, and missing landing pages
- [`subagent-spaces`](orchestration/subagent-spaces/SKILL.md) — isolated, CPU-pinned rootless Podman sandboxes for untrusted builds or parallel workers

## Quickstart

### Traditional agent discovery (`agentskills.io`)

Point your harness at `surface/` (flat symlink view of all 38 skills) or the domain directories:

- **OpenCode**: set `"skills": ["/path/to/agent-skills/surface"]` in `opencode.json`.
- **Claude Code / Gemini CLI / Cursor / Pi**: symlink or copy skills from `surface/` into your harness skills path.

### Code Mode (`omnicli`)

`omnicli` exposes the catalog inside one sandboxed plan: discover tools with `searchTools`, read contracts with `describeTool`, and call them as `await tools.*`, returning only the synthesized result.

## License

Released under the [MIT License](LICENSE).
