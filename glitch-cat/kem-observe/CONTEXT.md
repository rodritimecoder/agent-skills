# Kem Observe — Architecture & Context

## Purpose and boundary

`kem-observe` operates a local Langfuse v4 deployment and the official OpenCode
observability plugin. Langfuse owns telemetry capture, observation storage, trace trees,
token/cost accounting, and the stock UI. This skill owns lifecycle commands, private
configuration, health checks, and proof queries only.

Non-goals: custom viewer, custom capture plugin inside this skill, SQLite trace store,
Langfuse clone, Langfuse Cloud, AI Gateway/model rerouting, tailnet exposure.
Exception (read-side, body-free): `kem-observe context` reads the local Pi context ledger
(`context.jsonl`) written by Pi's `context-window` extension — token counts and
section/skill/context-file/tool names and paths only, no prompt or output content, no Langfuse
or service dependency, no new capture path inside this skill.

## Topology

```text
OpenCode / T3-through-OpenCode
  -> official @langfuse/opencode-observability-plugin@0.7.0
  -> http://127.0.0.1:3000 (Langfuse web/API)
  -> Langfuse worker and backing services
  -> persistent named volumes

Operator -> kem-observe CLI -> Podman Compose + official opencode plugin CLI
Operator -> http://127.0.0.1:3000 (stock Langfuse UI)
MinIO    -> http://127.0.0.1:9090 (loopback only)
```

- Compose project: `kem-observe-langfuse`.
- Server pin: Langfuse `4.85.0`.
- Published ports: only `127.0.0.1:3000:3000` and `127.0.0.1:9090:9000`.
- Deployment root: `~/.local/share/kem-observe/langfuse/` (`0700`).
- Compose/env/credential files: `0600`.

## Ownership and state

| State | Owner | Rule |
| :-- | :-- | :-- |
| Compose/env/secrets | `kem-observe` | Generate once; never rotate silently against surviving volumes |
| OpenCode `opencode.json(c)` | operator | Only official `opencode plugin add/remove`; private backup first; preserve unrelated keys/plugins/providers |
| `opencode-langfuse.json` | `kem-observe` only when SHA-256 sidecar matches | `0600`; unowned file requires `--force` plus backup |
| `context.jsonl` | Pi `context-window` extension writes; `kem-observe` reads | `0600` in `0700` deployment root; `KEM_OBSERVE_CONTEXT_LEDGER` overrides path; body-free rows; reader never creates or modifies it |
| Langfuse volumes | operator data | `down`/`disable` preserve; manual destruction is explicit and irreversible |

The credentials contain `publicKey`, `secretKey`, `baseUrl=http://127.0.0.1:3000`,
`environment=development`, and `userId=rodri`. Plugin tags identify `app:opencode` and
`harness:opencode`. T3-through-OpenCode turns inherit the global plugin; no T3 capture code
is present.

The env file and fixed-name volumes are one recovery unit. Lost env with any surviving
volume is a refusal condition, not permission to generate replacement secrets. Back up and
restore both together.

## Shared module interfaces

`_tools/deploy.py`:

- `preflight() -> dict`
- `ensure_deployment() -> dict`
- `up() -> dict`, `down() -> dict`, `status() -> dict`, `doctor() -> dict`
- `credentials() -> dict`
- `verify_observations(nonce: str, since: str) -> dict`
- `latest_trace(since: str, session=None, harness="opencode") -> dict` (newest turn matching `harness` + per-trace usage/tool/error rollup)
- `fetch_trace_rows(trace_id: str) -> dict` (accepts any root in `ALL_TURN_NAMES`: OpenCode `opencode.turn`, Pi `Conversational Turn` / `Subagent Turn`, Agy `agy.turn`)
- `episodes(since: str, skill=None, trace_id=None, harness="opencode") -> dict`

`up` treats a container that reports `running` with no live process (`Pid == 0`, or a
nonzero `Pid` whose host process no longer exists) as stale:
it removes that container, recreates its service, and reports the names in `recovered`.
`status` exposes the same set as `stale`; `doctor` names it. Container removal never touches
volumes. `_wait_for_ready` raises `StaleDeploymentError` on the first stale poll instead of
waiting out the readiness timeout.

`_tools/opencode.py`:

- `configure(credentials: dict, force=False, allow_env_override=False) -> dict`
- `enable(force=False) -> dict`, `disable() -> dict`, `status() -> dict`

`_tools/context.py`:

- `ledger_path() -> Path` (`KEM_OBSERVE_CONTEXT_LEDGER` expanded else deployment root `context.jsonl`)
- `load_records(path=None) -> list[dict]` (read-only; missing/empty/corrupt fail with `<path>:<line>` where applicable)
- `run(action="last", session=None, limit=10) -> dict` (`last`/`history`/`diff`/`details` data shape; no deploy/opencode/Langfuse import)

`_tools/local_traces.py` + `_tools/mcp_tags.py` (synced one-way to `my-pi` as `trace_store.py` / `mcp_tags.py`):

- Zero-daemon read-side inspection of local Schema v1 JSONL traces (`sessions`, `session`, `show`, `artifact`, `mcp`, `capture`, `prune`) under `KEM_OBSERVE_HOME` (`~/.local/share/kem-observe`). Lazy-loaded with zero `deploy`/`opencode`/Langfuse dependency; `prune` deletes only `<home>/traces` and `<home>/artifacts`.

`_tools/kem_observe.py` dispatches `context` with `needed=("context",)` only, passes the
lazily loaded module (or an injected test seam), validates action/session/limit (exit `2`),
and emits readable text summaries or the JSON envelope.

`_tools/kem_observe.py` loads these modules lazily, composes the command contract, maps
failures to stable exit codes, and redacts secrets. `setup` always loads the newly created
managed credentials and calls `configure`. Standalone `enable` also loads both modules,
recovers the key pair from the persistent deployment env with `deploy.credentials()`, and
calls `configure(credentials, force=<flag>)`, so it works after `disable` deleted the managed
credential file. With `--allow-env-override`, setup waives only preflight's exact dual-key
credential conflict and passes the explicit override to `configure`; every other preflight
error still stops setup. `up` includes bounded readiness. `doctor` combines deployment checks
with OpenCode configuration status.

## Trace use boundary

The plugin converts the live session record (prompts, reasoning, tool inputs/outputs) into
observations. `kem-observe` reads those observations back only for lifecycle proof, lookup,
and read-side segmentation: `verify` (nonce in the `opencode.turn` root input plus a
`GENERATION` child), `latest_trace(since, session=None)` (turn rollup plus timeline URL for
`last`/`open --last`; an optional `sessionId` is applied by the Observations API v2 filter, so a
newer builder/nonce turn cannot displace the recorded session's own trace),
and `episodes` (per-turn split at skill anchors — `skill` tool invocation explicit, `read` of
`SKILL.md` inferred, harness-injected `[kem mode:skill:<id>]` giving turn-level/inferred
attribution (`anchorKind: skill-injected-turn`, added by `episodes` only —
injected is not invoked), no anchor = labelled whole-turn fallback — with duration/generation/tool/
token/error rollup per episode, a `firstError` pointer to where it broke, and a cross-run
`episodeSummary`). Segmentation is inference over existing observations; it
writes nothing itself. `episodes` examines at most the 20 newest turn traces in the
window (`tracesTruncated` says when capped); a `--skill`-filtered scan examines up to the
200 newest traces, with `tracesExamined`/`tracesTruncated` reporting the slice examined.
It never reads vault/ASR transcripts — a different
record from session observations — nor harness session logs: Kem's cheapest rung (read the
session log back) is deliberately not a second capture path here; the plugin record is the
chosen source, and with tracing disabled there is no kem-observe record at all. That
session-log reader remains out of scope: `diff` and `evaluate` read the same plugin
observations, add no capture path, and never run automatically on a read. `diff` aligns
two runs read-side (below) and `evaluate` runs a registry check only when explicitly
invoked (below); neither locates the semantically earliest wrong step for the operator.
That debugging loop (open the failed run's trace before reprompting, fix
the earliest wrong prompt/tool/context step, then judge by evaluation across many runs;
kem-mode `observability-trace`, from the Nov 24 / Dec 9 / Dec 13 reels in `SOURCES.md`) happens
in the stock UI, by the operator or agent, aided — not automated — by the alignment and
score records.

Diff alignment semantics (`diff --trace A --trace B [--skill NAME]`): steps are the
`GENERATION` and `TOOL` rows only, taken in start order and keyed by `(type, name)`. A
missing `GENERATION` name defaults to `opencode.generation`; a missing `TOOL` name
defaults to `unknown`. Tool inputs are **not** compared — `equal` means key-equal only
(same type and name), so differing tool payloads do not diverge. Alignment runs
`difflib.SequenceMatcher` (`autojunk=False`) over the two key sequences and translates its
opcodes in walk order to `equal`/`diverge`/`insert`/`delete` entries, so shared steps
after an inserted or deleted step resynchronise to `equal` again. The output `basis`
field states this: `keyFields` (`type`, `name`), `toolInputsCompared` (false),
`resynchronisation` (true), and `missingNameDefaults`. `firstDivergence` is `null` when
every entry is key-equal — that means key-equal, not identical runs.

Diff scope and durations: with `--skill`, `diff` uses the **first** matching episode only;
the span is inferred anchor-to-next-anchor-or-turn-end and includes trailing same-turn
work after the skill step. `scoped_rows` semantics are unchanged by the `episodes`-only
injected attribution (`anchorKind: skill-injected-turn`): `diff` still scopes to anchor
spans only, so injected is not invoked there either. `scope.firstEpisodeOnly` and
`scope.spanBasis` disclose this, and `scope.episodesFoundPerTrace` gives the per-trace
episode totals. Without `--skill`
the scope is the whole trace. Each `traces[]` entry carries `durationMs` and
`durationBasis`: `root` (whole-trace diff: root start/end), `scoped-rows` (`--skill` diff:
max end minus min start over the scoped rows), `root-fallback` (scoped rows lacked usable
timestamps, so the root duration is used), or `unavailable` (that side was not scoped —
for example the absent-skill side — so `durationMs` is `None` and the error envelope's
`alignment` is `null`; a side scoped before the failure keeps its own basis/duration).
Missing token usage is unknown (`None`), not zero: a side with no `GENERATION` steps, or
with any `GENERATION` step lacking a token count, has `deltas.tokens` `None` for that
side (and a `None` delta when either side is `None`).

Evaluate (`evaluate --skill NAME --trace ID [--observation ID] [--force]`): the explicit
invoker. It loads `eval-registry.json` beside the skill, whose entries are an argv list
(never a shell), a `cwd` that must resolve under the repo root, and a `timeoutSeconds`
bound (validated 1–900, default 300). An unknown skill — or a missing/malformed/escaping
registry — exits 3 and records no score. Exit 0 maps to value `1.0`; a non-zero exit
(timeout included) maps to `0.0` with `detail` `exit <n>` or `timeout`, recorded with
provenance (below). A runner raising `OSError` (e.g. a missing binary) maps to `0.0`
with `detail` `runner-error: <Class>: <msg>` (secret-redacted, capped) and renders the
comment exit as `error`. A duplicate score for the same trace/skill/name/observation is
refused unless `--force` allows it. The provenance comment is
`check: <argv> (exit <n>|timeout|error, <seconds>s, commit <short-sha>[+dirty]) :: <bounded redacted tail>`:
argv, exit, timeout, or error, measured duration, git commit (`+dirty` when dirty;
`unknown` if git fails or the injected `git_sha` callable raises or returns a
non-string or empty/whitespace-only value), and a bounded, secret-redacted output
tail. The comment is capped at 1000 chars: the tail is cut first, and if the prefix
alone exceeds 1000, argv is truncated so the exit/duration/commit suffix stays intact
with the total at most 1000, unless the suffix alone exceeds the 1000-char cap, in which
case the sha/suffix itself is truncated.
The check runs **today's** code, not episode-time code; the recorded commit is the honesty
mechanism. A recorded `0.0` is a successful recording whose `check.value`/`check.detail`
carries the failure — the CLI exit is `0` when the recording itself succeeds.

Scoring is a separate, caller-supplied record: `record_score` itself still never runs a
check or assigns a value — for `score` the operator/agent supplies the result of the
skill's own verification (tests, exit
codes, clear criteria; never a self-grade), and for `evaluate` the explicit invoker above
supplies the exit-mapped value. It POSTs the score to Langfuse
(`POST /api/public/scores`, for UI visibility) and appends it to the local ledger
(`scores.jsonl` in the deployment root, mode 0600). Because this deployment runs Langfuse in
events_only mode, the public score-read endpoints return 404 and scores do not appear in
Observations API v2, so the ledger is the CLI's source of truth: `episodes` attaches ledger
scores to episodes by traceId (trace-scoped, every episode of the trace carries them) and
aggregates `scoreSummary` per score name (count/mean/min/max, deduplicated by score id;
the summary drops argv/commit provenance — the full comment survives on each episode's
scores and in the ledger). If
the POST fails, nothing is ledgered. Reads (`episodes`/`last`) never trigger `evaluate`:
still no auto-eval on reads, and reads stay side-effect free.

## Proof path

`verify` generates or accepts a URL-safe nonce, normalizes an ISO-8601 `since` bound, runs one
real `opencode run` prompt, and polls `verify_observations` once per second for up to 30
seconds. It returns immediately on `ok=true`; timeout exits 1 with the last proof preserved.
The deployment query uses
`GET /api/public/v2/observations` with `fields=core,basic,io,trace_context,usage`,
`parseIoAsJson=false` (`true` returns HTTP 400 in v4), bounded timestamps, environment/user
filters, and cursor pagination. Raw I/O is parsed locally.
It groups by `traceId` and requires:

1. root observation `opencode.turn` whose raw input contains the nonce;
2. a child observation with `type=GENERATION`.

No legacy `/api/public/traces` request is permitted. A real T3 delegate through the OpenCode
provider needs its own nonce and the same proof in the same project.

## Privacy and operational limits

The plugin stores prompts, assistant messages, reasoning, and tool inputs/outputs in local
Langfuse. Loopback is a network boundary, not a data-classification guarantee. Disable
tracing for sensitive sessions. There is no tailnet exposure and no custom UI/capture path.

Pi (`@langfuse/pi-observability-plugin`) and Antigravity (`agy-observe`) write directly to
the same local Langfuse project and are queried read-side via `--harness {opencode,pi,agy,all}`
(`diff` accepts any root in `ALL_TURN_NAMES`). `agy-observe` enriches generations and tool
spans from the turn's `transcriptPath` JSONL slice (tokens, thinking, assistant output, tool
output, exit code). v1 makes no promise of complete T3 subagent-tree parity.


---

## Agent Rules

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
