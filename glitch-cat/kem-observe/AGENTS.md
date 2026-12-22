# Kem Observe — Agent Rules

## Route

Use `kem-observe` for local Langfuse/OpenCode lifecycle work. Langfuse owns capture and the
stock UI. Do not add a custom viewer, capture plugin, trace store, SQLite database, AI
Gateway, or tailnet exposure. The local Pi context ledger (`context.jsonl`, read by
`kem-observe context`) is a read-side, body-free exception: token counts plus names/paths
only, written by the Pi extension, never a content store or trace database.

## Mutation rules

- Use `_tools/kem_observe.py`; do not hand-edit OpenCode JSONC or managed credentials.
- Plugin installation/removal belongs to the official `opencode plugin add/remove` CLI in
  `_tools/opencode.py`. Preserve unrelated config keys, plugins, and providers.
- Treat `~/.local/share/kem-observe/langfuse/.env` and the fixed-name volumes as one recovery
  unit. Lost env plus surviving volumes must refuse secret rotation.
- `down` and `disable` never remove volumes. Only the documented manual operator procedure
  may use `down --volumes`, after a verified backup.
- Never print API keys, env secrets, passwords, or tokens. Keep deployment root `0700` and
  compose/env/credential files `0600`.
- Keep UI/API on `http://127.0.0.1:3000` and MinIO on `http://127.0.0.1:9090`; publish no
  other host ports.

## Verification rules

- Unit checks use fake deployment/OpenCode modules and temporary directories. Never deploy
  services or mutate real HOME/OpenCode config in tests.
- Every Python/Node test sets `KEM_OBSERVE_CONTEXT_LEDGER` to a fresh temporary path; never
  write the real context ledger. Context reader tests cover missing, empty and corrupt lines
  (error includes `<path>:<line>`), unknown sessions, and bad `--limit`/action arguments.
- `context` is read-only and must load no deploy/opencode/Langfuse module; it never creates
  the ledger directory or file.
- `verify` must prove a real root `opencode.turn` containing the nonce and a child
  `GENERATION` through Observations API v2. Legacy trace API calls are failures.
- A T3 inheritance claim requires a real delegate through the OpenCode provider with its own
  nonce. Do not infer it from an `opencode run` trace.
- Run all four C1-C test files, JSON validation, symlink resolution, executable-mode, and help
  checks before handoff.
- Read-side harness selection (`--harness {opencode,pi,agy,all}`) supports OpenCode
  (`opencode.turn`), Pi (`Conversational Turn` / `Subagent Turn` from
  `@langfuse/pi-observability-plugin`), and Antigravity (`agy.turn` from `agy-observe`); do
  not add a duplicate capture plugin inside this skill.

## Provenance

Kem quotes, timestamps, upload/mined dates, and the shown-versus-modeled split live in
`SOURCES.md`. Official Langfuse/OpenCode implementation guidance and pins are separate.
Routing descriptions must not contain reel IDs or club names.
