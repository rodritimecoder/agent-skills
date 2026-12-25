# Agent Skills (`agent-skills`)

[![Spec](https://img.shields.io/badge/spec-agentskills.io-blue.svg)](https://agentskills.io/specification)
[![Routing](https://img.shields.io/badge/loading-Shelf%20Mode-blue.svg)](AGENTS.md)
[![Verification](https://img.shields.io/badge/verification-Kem%20Gates-green.svg)](glitch-cat/kem-mode/SKILL.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A production-engineered collection of <!-- skills-summary:begin -->**40 autonomous AI agent skills** grouped across **6 domains**<!-- skills-summary:end --> and unified by a single discovery and verification architecture.

Built on the open [agentskills.io](https://agentskills.io) specification, with shelf-mode harness skill loading, native Code Mode, deterministic guardrails, and grounded verification gates. Agent routing lives in [`AGENTS.md`](AGENTS.md) (`CLAUDE.md` and `GEMINI.md` point to it).

## Architecture

1. **Agent Skills Open Specification** — every skill declares YAML frontmatter (`name`, `description`), progressive disclosure through `SKILL.md`, and relative references to its scripts and assets.
2. **Native Code Mode** — harnesses load every active skill's frontmatter (shelf mode); agents run multi-step plans with each harness's native Code Mode (`execute` in OpenCode, `codemode`/`tool_search` in Pi) and return concise synthesized results instead of dumping tool output into context.
3. **Grounded Verification** — a gate that cannot fail is not a gate. Checks are run against both a clean input and mutated negative controls, with `--json` output for machine-readable gates.
4. **Typed CLI contracts** — semantic `metavar` placeholders and typed parser contracts expose structured parameters instead of untyped strings.

## Skills by Domain

<!-- skills:begin -->
### `academic/` (9)

- [`academic-pipeline-v2`](academic/academic-pipeline-v2/SKILL.md) — End-to-end university notes pipeline: ingest Canvas + Zoom, classify, structure into OKF/ICM, and render graph/anki/cornell HTML. Use for full pipeline runs or debugging stages; not for a single-note fix.
- [`agent-reach`](academic/agent-reach/SKILL.md) — Read-only online and social-media research across Reddit, X, LinkedIn, YouTube, GitHub, RSS, and web articles. Use when researching anything online. Not for posting, data analysis, or local vault search.
- [`canvas-cli`](academic/canvas-cli/SKILL.md) — Read Canvas LMS data: courses, assignments, submissions, grades, files, pages, announcements, and calendar. Use for school/university/LMS questions, deadlines, marks, or Canvas auth setup.
- [`cornell-notes`](academic/cornell-notes/SKILL.md) — Convert Markdown notes into print-ready Cornell Notes HTML with cues, self-quiz, and Anki export. Use for study sheets, revision notes, or PDF print-fit issues.
- [`edstem-cli`](academic/edstem-cli/SKILL.md) — Read and post on Ed Discussion and Ed Courses: courses, forum threads, replies, lessons, and cloud IDE workspaces. Use for class forums, announcements, and assignments.
- [`icm-architect`](academic/icm-architect/SKILL.md) — Design or restructure folders, repos, or vaults into ICM (folder-as-agent) workspaces. Use for "ICM this", context maps, repo mapping, second brains, or structuring research.
- [`markitdown-cli`](academic/markitdown-cli/SKILL.md) — Convert PDF, DOCX, PPTX, XLSX, HTML, EPUB, CSV, images, archives, or URLs into Markdown (with --ocr for scans). Use to read unsupported file types. Legacy .doc/.ppt not supported.
- [`okf-architect`](academic/okf-architect/SKILL.md) — Create, update, migrate, repair, validate, or query Open Knowledge Format (OKF) v0.3 bundles with provenance and trust tiers. Use for OKF docs, conformance checks, or bundle Q&A.
- [`zoom-recorder`](academic/zoom-recorder/SKILL.md) — Download and transcribe Zoom cloud recording links (VTT transcript, slide keyframes, metadata; handles passcodes/wrappers). Use for Zoom links; local files use vault_mine.py.

### `engineering/` (3)

- [`blood`](engineering/blood/SKILL.md) — Write, test and ship Blood code, or work on the Blood compiler. Use when a task touches `.blood` files, a `package.blood` or `workspace.blood`, a Blood store directory, `@derive`, the compiler under `compiler/`, or a Blood diagnostic that needs decoding.
- [`gws-cli`](engineering/gws-cli/SKILL.md) — Google Workspace `gws` CLI for auth, Google Docs read/write, and Drive file/folder/permission management. Use for gws commands, flags, or Drive/Docs ops; confirm before writes/deletes.
- [`leanrea`](engineering/leanrea/SKILL.md) — Reverse engineer closed-source apps, binaries, APKs, bundles, SQLite DBs, pcaps, or firmware using plain local CLI tools. Not for live browser testing (use playwright/verification).

### `glitch-cat/` (9)

- [`guard-hooks`](glitch-cat/guard-hooks/SKILL.md) — Deterministic pre-execution guardrails and protected-file locks for destructive commands, recursive rm, credentials, and state files. Use when a rule must be enforced in code, not prompts.
- [`kem-apiv-loop`](glitch-cat/kem-apiv-loop/SKILL.md) — Align -> Plan -> Implement -> Verify loop for multi-step features, ports, or refactors. Use when intent needs aligning before code; cuts file-disjoint vertical slices and runs ready slices in parallel by default, serial only for dependencies/shared files.
- [`kem-graph-memory`](glitch-cat/kem-graph-memory/SKILL.md) — Use when an OKF v0.3 bundle or notes corpus needs deterministic graph memory: project concepts into a SQLite knowledge graph (typed relations, UUID5 identity, aliases), enforce deprecated/superseded and stale gates in code, recall k-hop facts or inject them via a prompt hook, optionally run BM25 + bge-small RAG, or render the graph to HTML.
- [`kem-icm`](glitch-cat/kem-icm/SKILL.md) — Audit and fix code repos or skills for ICM routing, README/bundle drift, and Kem 6-tier compliance (tags, gates, hooks, readme-check). Not for knowledge workspaces (icm-architect) or comment stripping (kem-no-comments).
- [`kem-mode`](glitch-cat/kem-mode/SKILL.md) — Kem operating front door: steering principles, Kem-skill triggers, hooks, and /kem-mode contract. Use for /kem-mode, "what would kem do", named principles, or negative-control gates.
- [`kem-no-comments`](glitch-cat/kem-no-comments/SKILL.md) — Strip redundant or excuse code comments via fresh read-only review, encoding constraints as types/tests/lint and ratcheting. Use for comment cleanups or pre-review strips.
- [`kem-observe`](glitch-cat/kem-observe/SKILL.md) — Operate local Langfuse tracing and observability across OpenCode, Pi, and Antigravity harnesses. Use to set up, check, prove, open, or disable local tracing.
- [`kem-team-board`](glitch-cat/kem-team-board/SKILL.md) — Append-only shared board and standby-teammate protocol layered on top of kem-apiv-loop for parallel, multi-slice builds. Use when a reviewed .apiv/<slug>.md plan dispatches parallel slices and the harness lacks a native board.
- [`verification`](glitch-cat/verification/SKILL.md) — Verification runner and repo harness generator: CDP UI checks, pixel diffs, CLI/HTTP probes, flake checks, mutation controls, and replay. Use to prove changes work like a user.

### `hardware/` (8)

- [`audiocpp`](hardware/audiocpp/SKILL.md) — Local speech-to-text, text-to-speech, forced alignment, diarization, and voice cloning. Use for transcribing, narrating, cloning, or aligning audio locally.
- [`decision-model`](hardware/decision-model/SKILL.md) — Calibrated local decision and visual grounding engine (:8083): typed bool, choice, score, and bounding-box queries without prose. Use for classification, scoring, grounding, or candidate comparisons; swapping is model-layer.
- [`embed-rerank`](hardware/embed-rerank/SKILL.md) — Local vector embeddings (:8084), cross-encoder reranking (:8086), and ONNX ColBERT MaxSim skill router (:8791). Not for chat (:8080), OCR (:8082), or typed decisions (:8083).
- [`llama-build`](hardware/llama-build/SKILL.md) — Track, update, and rebuild upstream llama.cpp trees and record model-specific patches mapped to rig binaries. Use to check staleness, locate builds, or rebuild cleanly (--ff-only). Read-only by default.
- [`local-llm`](hardware/local-llm/SKILL.md) — Query the primary offline local LLM coder/writer on :8080 (zero-cost drafting, refactors, scripts, private prompts). Use for "the local llm" or offline code/text; roster/swapping is model-layer.
- [`model-layer`](hardware/model-layer/SKILL.md) — Manage all local model servers, launchers, health checks, VRAM budget, and llama-rig swapping (:8000). Read first before starting, stopping, swapping, debugging, or calling local inference endpoints.
- [`skill-catalog`](hardware/skill-catalog/SKILL.md) — Build and search a static frontmatter JSONL skill catalog using ripgrep plus LLM reranking (:8091), no embeddings. Use to rebuild the catalog, search it, or change its contract.
- [`tailscale-ops`](hardware/tailscale-ops/SKILL.md) — Tailscale runtime ops: check online nodes, inspect or apply declared tailnet serve exposure, and copy files between devices. Use for tailnet sync, exposure, or transfers.

### `multimodal/` (5)

- [`agent-browser`](multimodal/agent-browser/SKILL.md) — Browser automation via the upstream Vercel Rust CLI: accessibility-tree snapshots with @ref handles, one-command actions, CDP attach, sessions, auth vault, and policy gates. Use for web content; use agent-desktop for native apps.
- [`agent-desktop`](multimodal/agent-desktop/SKILL.md) — Desktop app control via the OS accessibility tree (AT-SPI2 on Linux): snapshot JSON with @ref handles, semantic click/type, fresh-snapshot verification, headless by default. Use for native Ubuntu/GNOME apps; use agent-browser for web content.
- [`design-pack`](multimodal/design-pack/SKILL.md) — Reusable, enforceable design packs (glitch-console, material3-expressive, pi-console) with tokens, states, and drift gates. Use when a project needs a strict design system instead of a prompt.
- [`doc-layout`](multimodal/doc-layout/SKILL.md) — Layout-aware document parsing (ONNX region detection + VLM OCR) into structured Markdown with figures, tables, and formulas. Use for complex/multi-column PDFs or extracting figures.
- [`ocr-cli`](multimodal/ocr-cli/SKILL.md) — Local OCR hub (:8082) turning images, PDFs, slides, and screenshots into Markdown with optional grounding boxes and crops. Not for locating arbitrary objects (use decision-model box) or multi-column pipelines (doc-layout).

### `orchestration/` (6)

- [`cf-architect`](orchestration/cf-architect/SKILL.md) — Cloudflare architecture, deployment, free-tier budget math, Tunnel exposure, and Workers/Durable Objects/Containers/R2 selection. Use before deploying or scaling on Cloudflare.
- [`gemini-studio`](orchestration/gemini-studio/SKILL.md) — Google AI Studio / Gemini free-tier hosted inference: typed decisions, Gemini embeddings, fast bash subagent, and managed sandbox. Use for dedicated Gemini API tasks (needs GEMINI_API_KEY).
- [`github-architect`](orchestration/github-architect/SKILL.md) — Git/GitHub hygiene via `git-sync` and `github-architect`: guarded commits, secret/blob shielding, syncing, repo privacy, and onboarding. Use when committing, pushing, or syncing repos.
- [`isolate-run`](orchestration/isolate-run/SKILL.md) — Run untrusted JS/TS in a capability-gated Deno V8 isolate with allow-lists, heap cap, and timeout. Use for generated snippets or pure-JS shards. Not for native builds/git/shell (use subagent-spaces).
- [`readme-check`](orchestration/readme-check/SKILL.md) — Check any repo's README files for broken relative links, machine-local absolute paths, missing landing pages, and stale catalogue rows. Use via `readme-check.json`.
- [`subagent-spaces`](orchestration/subagent-spaces/SKILL.md) — Isolated CPU-pinned rootless Podman sandboxes for untrusted builds, test suites, or parallel local workers. Use when execution must not touch the host. Not for cloud runs.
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
