# Stack Commands (`references/stack-commands.md`)

Verification Stack subcommands added beyond the original Oct 2026 browser-only gate (`DgXrTEBAGWv`, `DgkilgfATtA`, `DgVK_JVtzDU`).

---

## 1. Immutable Exam & Flake Gate (`run --from-ref --runs`)

When a builder edits code and `.verify/pass.json` in the same branch, passing the modified exam proves nothing (`hold-out-the-tests`, `DgkilgfATtA`).

```bash
verify-app run --pass .verify/pass.json --from-ref origin/main --runs 3 --json
```

- **`--from-ref <git-ref>`**: Reads `pass.json` straight from `git show <ref>:<rel_path>`. Fails closed (`exit 3`) if the ref or file does not exist there — never falls back to the working tree. Records `pass_source` (`ref`, `path`, `blob_sha`) in `verify.json`.
- **`--runs N`**: Repeats the full gate `N` times. If some runs pass and some fail (`0 < passes < N`), sets `verdict: "flaky"`, adds `"flake"` to `failed`, and exits `1` (`FLAKY: FIX OR DELETE`).
- **`--allow-remote`**: Target URLs (`api.url`, `http.url`, `states.storybook`) are locked to loopback (`localhost`, `127.0.0.1`, `::1`, `*.localhost`, `file://`) by default so a generated check never drives production unasked. Pass `--allow-remote` explicitly to target a staging/live URL.
- **Attestation trailer**: Every passing `verify.json` emits `attestation.trailer`, e.g. `Verified-by: verify-app run --pass origin/main:.verify/pass.json @4c6a41d9`, ready for git commit messages checked by `guard-hooks check-stamp`.

---

## 2. Differential Oracle (`diff`)

Implements `the-old-system-is-the-oracle` for rewrites and migrations:

```bash
verify-app diff \
  --old-cmd "python3 legacy_api.py" \
  --new-cmd "./target/release/new_api" \
  --inputs tests/diff_cases.json \
  --normalize '\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z' \
  --ignore-json-key request_id \
  --allowlist tests/diff_allowlist.json \
  --json
```

- **`--inputs FILE`**: JSON list of cases (`{"id": "...", "args": [...], "stdin": "..."}` or bare strings).
- **`--normalize REGEX` / `--ignore-json-key KEY`**: Strips non-semantic noise before comparing.
- **Structural localization**: Compares exit codes first; if both outputs parse as JSON, walks the structure to pinpoint the exact dotted path (`$.items[2].emoji`) of the first divergence. Otherwise reports the first differing stdout line (`line:N`).
- **`--allowlist FILE`**: Optional JSON object `{case_id: "intended reason"}`. Every divergence outside the allowlist exits `1`.

---

## 3. Diff-Triggered Selection (`affected`)

Implements `CHECKS FIRED BY THE DIFF`:

```bash
verify-app affected --repo . --base origin/main --json
```

- Reads changed paths from `--files ...`, `--staged`, or `git diff --name-only <base>` + untracked files.
- Matches them against `"watch": ["src/cart/**"]` globs in `.verify/*.json` passes AND ``Source: `<path>` `` citations inside `verify-*/features/*.md`.
- Exits `0` when coverage is matched (or no files changed) and `4` (`unconfigured`) when changed files match no pass or feature page.

---

## 4. Incident Replay (`replay` — Check the Checkers)

Implements `CHECK THE CHECKERS` (`DgXrTEBAGWv` [02:02]):

```bash
verify-app replay --incidents .verify/incidents.json --min-recall 1.0 --json
```

Each entry in `.verify/incidents.json` is either:
- A fault-injection replay (`{"id": "...", "file": "...", "find": "...", "replace": "...", "pass": "..."` or `"cmd": "..."` `}`), which mutates, asserts `exit 1` (red), restores byte-exact, and asserts green; or
- A standalone check command against a broken fixture (`{"id": "...", "command": "..."}`), which counts as caught only when it exits `1`.

Exits `0` only if `total > 0` and `caught / total >= --min-recall`.

---

## 5. Eight-Stage Stack Audit (`audit`)

Implements Kem's closing audit (`DgXrTEBAGWv` [02:23]):

```bash
verify-app audit .
```

Inspects the repository across all 8 stages: `plan`, `build`, `run`, `before_review`, `commit`, `review`, `live`, `learn`. Reports whether each stage is checked by deterministic code / separate reviewer or left to `nothing` / `self_only`, and exits `4` while any stage remains a `gap`.

---

## 6. Repo Skill Upkeep (`maintain`)

Implements `pstack`'s `maintain-verification-skill` structural hygiene & drift check:

```bash
verify-app maintain .
```

Verifies:
1. A single project-local `verify-*` skill exists (returns `blocked` / exit `4` if 0 or ambiguous).
2. `SKILL.md` contains the exact 6 H2 headings (`Launch`, `Doctor`, `Drive`, `Evidence`, `Cleanup`, `Helpers`).
3. `features/README.md` links match `features/*.md` bidirectionally (no dead links, no orphaned files).
4. Each feature file obeys the 4-H2 contract and every cited `Source:` file still exists on disk.
5. No newly added routes, endpoints, or CLI commands are missing from the feature map.

Exits `0` when `clean`, `1` on `drift`, `4` when `blocked`.
