# Provenance

## Kem source record

- **Title:** Agent Observability: Traces, Debugging, and Evaluation
- **Creator:** `kem_glitch`
- **Reel ID:** `DgIQsbqNxdf`
- **Reel URL:** <https://www.instagram.com/reel/DgIQsbqNxdf/>
- **Upload date:** 2026-11-24
- **Mined date:** 2026-11-25
- **Vault path:** `/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-24_video_by_kem_glitch_DgIQsbqNxdf/`
- **Notes:** `/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-24_video_by_kem_glitch_DgIQsbqNxdf/notes.md`
- **Transcript:** `/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-24_video_by_kem_glitch_DgIQsbqNxdf/transcript.md`
- **Duration:** 02:41

The mined transcript has one timestamp marker, `[00:00]`, for this short reel. Every quote
below is copied verbatim from that transcript and the provenance table in `notes.md`; none is
paraphrased. The tests compare these strings with both vault files when the vault is mounted.

## Shown in the source

| Observability principle | Verbatim quote | Timestamp |
| :-- | :-- | :--: |
| Agent failures are commonly slow, expensive, opaque, or inconsistent. | "If you work with AI agents, you've probably run into one of four problems." | [00:00] |
| Re-running a probabilistic agent does not reconstruct the failed path. | "Give an agent the same prompt twice and it can take a different path each time, so running it again won't show you what went wrong the first time." | [00:00] |
| A trace follows one request through ordered model and tool steps. | "It follows one request from start to finish, every step in order, each time the model thought and each tool it used, and it answers all four problems." | [00:00] |
| Timelines, token counts, and failure markers expose latency, cost, and errors. | "The timeline shows where the time went. Every step shows its tokens, so you can see where the cost went. Anything that failed is marked red, so you can see exactly where it broke." | [00:00] |
| Observability explains an execution; evaluation establishes reliability. | "So observability shows you what happened and an evaluation tells you whether it's working." | [00:00] |
| Open-source tracing is a practical starting point. | "Or use something like LangFuse, which is free and open source and turns every session into a trace like this one." | [00:00] |

## Shown in later restatements

The Nov 24 doctrine recurs in two later reels, mined into the creator vault. Quotes are verbatim
from those transcripts; Kem does not name Langfuse in the Dec 13 reel.

| Restatement | Verbatim quote | Timestamp |
| :-- | :-- | :--: |
| Advanced deployment (2026-12-09, `DguyuIaA-hN`) | "For advanced, run LangFuse, which is free and open source in a docker container on your own machine." | [00:24] |
| Observability vs evaluation (2026-12-09, `DguyuIaA-hN`) | "The traces show you what happened, which is observability, and evaluation tells you whether your fixes are working." | [00:48] |
| Trace every run in a scripted workflow (2026-12-13, `Dg5J76ytJ6S`) | "you trace every run so you can see exactly what it did, and you evaluate it against what good looks like" | [00:39] |

Transcript paths:
`/run/media/rodri/AI/creator-vault/kem_glitch/2026-12-09_video_by_kem_glitch_DguyuIaA-hN/transcript.md` and
`/run/media/rodri/AI/creator-vault/kem_glitch/2026-12-13_video_by_kem_glitch_Dg5J76ytJ6S/transcript.md`.

On 2026-12-13 these recurrences promoted the vault's `candidate:observability-trace` to the
kem-mode principle `observability-trace` (operator-approved); see kem-mode `SOURCES.md`.

## Modeled in this implementation

The following are design choices made for `kem-observe`; they are **not verbatim** narration
and are not attributed to the reel as implementation instructions:

| Modeled choice | Why it follows the observability principle |
| :-- | :-- |
| Local Langfuse v4.85.0 with persistent volumes | Keep real traces inspectable without sending session telemetry to a cloud service |
| Official OpenCode plugin pinned at 0.7.0 | Capture actual turns, generations, tools, retries, reasoning, timing, tokens, and cost instead of reimplementing capture |
| Stock Langfuse UI | Inspect the trace tree and waterfall in the system that owns the data |
| Observations API v2 nonce proof | Turn "a trace appeared" into a deterministic root-plus-generation check |
| Private env/credential ownership and loopback ports | Protect local trace data and the secrets that guard its backing services |
| Reversible enable/disable with config preservation | Let the operator stop capture without destroying unrelated configuration or evidence |
| Trace-first debugging guidance (SKILL/README) | The CLI does capture/proof/rollup plus explicit read-side alignment (`diff`, below); locating the semantically wrong step and judging fixes across runs stays with the operator/agent in the stock UI, per the Nov 24 / Dec 9 / Dec 13 doctrine above |
| Read-side skill-episode segmentation (`episodes`) | Segment existing turn observations at skill anchors (explicit `skill` tool, inferred `SKILL.md` read, labelled whole-turn fallback) so Kem's “every run becomes a trace” can be rolled up per skill, with `firstError` (where it broke) and a cross-run `episodeSummary` (inconsistency across runs); segmentation is modeled inference |
| Alignment inference (`diff`) | Shown: step sequences in traces (ordered model and tool steps). Modeled: `(type, name)` key equality + `SequenceMatcher` opcodes mapped to `equal`/`diverge`/`insert`/`delete` (resynchronising after inserts/deletes) + missing-name defaults (`GENERATION` → `opencode.generation`, `TOOL` → `unknown`); tool inputs are not compared, so `firstDivergence` null means key-equal, not identical runs. Alignment is inference over existing observations, never new capture |
| Registry-check provenance (`evaluate`) | Shown: recorded score comments / ledger entries. Modeled: exit→value mapping by the explicit `evaluate` invoker (exit 0 → `1.0`, non-zero exit, timeout, or runner error → `0.0`) recorded with a provenance comment carrying argv, exit/timeout/error, duration, git commit (`+dirty` when dirty, `unknown` on git failure), and a bounded redacted tail; the check runs today's code, not episode-time code |
| Caller-supplied trace scores (`score` + ledger) | Record external check results (skill's own tests/verify/exit codes, never a self-grade) as Langfuse scores for UI visibility and in a local `scores.jsonl` ledger, because this events_only deployment exposes no score-read API; `episodes` aggregates ledger scores per name. `record_score` assigns no values itself — `evaluate` (above) is the explicit invoker that supplies the exit-mapped value, and reads never run checks |
| T3-through-OpenCode inheritance proof | Test the real provider path rather than assuming a delegate is traced |
| Later Agy/Antigravity adapter roadmap | Keep v1 narrow while leaving an explicit path for another harness |

The reel supplies the observability principles, not the Compose topology, versions, API
parameters, ownership rules, or CLI contract. Those come from the official sources below and
the signed implementation plan.

## Official implementation guidance

These sources are separate from Kem's reel. They define the implementation, not a new Kem
principle.

| Component | Pin / requirement | Official source |
| :-- | :-- | :-- |
| Langfuse OpenCode integration | OpenCode V2 global `plugins`; official credentials file | <https://langfuse.com/integrations/developer-tools/opencode> |
| OpenCode observability plugin | `@langfuse/opencode-observability-plugin@0.7.0`; configurable trace tags | <https://github.com/langfuse/opencode-observability-plugin/releases/tag/v0.7.0> |
| Langfuse server | `4.85.0`; Podman Compose; no AI Gateway | <https://langfuse.com/self-hosting/deployment/docker-compose> |
| Headless initialization | Org/project/API keys; `LANGFUSE_INIT_*` values unquoted in Compose | <https://langfuse.com/self-hosting/administration/headless-initialization> |
| First-signup access | Default org/project IDs and `VIEWER` roles | <https://langfuse.com/self-hosting/administration/automated-access-provisioning> |
| v4 API compatibility | Observations API v2; deprecated trace read APIs removed | <https://langfuse.com/self-hosting/versioning> |
| Health/readiness | Web `/api/public/health`, `/api/public/ready`; worker `/api/health` | <https://langfuse.com/self-hosting/configuration/health-readiness-endpoints> |
| Trace structure | One unit of work per trace; generations and meaningful input/output | <https://langfuse.com/docs/observability/best-practices> |
| OpenCode plugin loading | V2 `plugins` array and object options | <https://opencode.ai/docs/build/plugins> |
| OpenCode config | Global `~/.config/opencode/opencode.json(c)`; JSON/JSONC preservation | <https://opencode.ai/docs/config> |

Operational minimum: **OpenCode >=2.0.4**, Python 3.10+, Node >=22, and Podman Compose.
The verification query is `GET /api/public/v2/observations` with
`fields=core,basic,io,trace_context,usage`, `parseIoAsJson=false` (`true` returns HTTP 400 in
v4), bounded timestamps, environment/user filters, and cursor pagination. Raw I/O is parsed
locally. No legacy `/api/public/traces` call is part of this implementation.
