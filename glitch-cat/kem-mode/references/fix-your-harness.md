# Fix-your-harness pipeline (`skill_fix.py`)


Source: Kem's Dec 9 reel `DguyuIaA-hN` ("three things today" × beginner/advanced = six moves),
doctrine in archived `eval-pipeline` ([D]/[P]/[H] tags + serialized step artifacts). The script
audits a `SKILL.md` against all six tiers and applies only operator/agent-decided fixes; it never
decides tags or prunes by itself. Per-skill state lives in gitignored `.skill-fix-state.json`
beside the skill (machine-local round ledger).

| Tier | Move | Check |
|---|---|---|
| 1B | Tag every step (beginner) | steps tagged [D]/[P]/[H]; [D] steps resolve to bundled scripts; unreferenced scripts listed |
| 1A | Trace it (advanced) | read-only `kem-observe status` + `last --since <window>` proof, session-matched; never `kem-observe verify` |
| 2B | Verify for real (beginner) | skill's own gates run (verify-app pass file or pass-2 script checks), stamped report |
| 2A | Fresh judge (advanced) | per-SDLC-stage `checked_by` from `verify-app audit`, skill-scoped (blocking: plan/verify/review; agent/self = fail anywhere, in-scope nothing = gap, out-of-scope stages reported only) — or a sha-pinned fresh verdict packet `.skill-fix-fresh.json` beside the skill `{checker_session, builder_session, sha256, verdict}` with checker != builder (`audit --fresh-verdict` overrides the path) |
| 3B | Prune (beginner) | stale path/principle/script references (read-only) |
| 3A | Promote to hooks (advanced) | `hook_audit`: zero conflicts among retained instruction lines |

```bash
python3 glitch-cat/kem-skill-fix/scripts/skill_fix.py audit <SKILL.md> --json [--strict-tiers] [--since <ISO-8601>]
python3 glitch-cat/kem-skill-fix/scripts/skill_fix.py apply <SKILL.md> --decisions <json> [--write --checker-session <id != builder>]
python3 glitch-cat/kem-skill-fix/scripts/skill_fix.py state <SKILL.md>     # compact handover from the ledger, never chat history
```

Method: baseline the skill as-is → name each step JUDGEMENT vs NO JUDGEMENT → move ONE costliest
no-judgement step into a script inside the skill folder → re-run the same control → keep only if
numbers moved and nothing regressed → next one. Worked example: design-pack 3D fitting
(`multimodal/design-pack/references/video-to-js.md`, Fitting discipline) — audit 6/6 tiers
pass: 2A via skill-scoped `checked_by` plus a sha-pinned fresh verdict packet from a
session-distinct judge (`multimodal/design-pack/REVIEW.md`).
