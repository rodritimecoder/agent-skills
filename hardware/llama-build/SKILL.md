---
name: llama-build
description: "Keep the upstream llama.cpp checkout and its llama-server binaries current, remember model-specific patches, and map every build, fork and prebuilt dist to the launcher or rig macro that serves it. Use when the user wants to update llama.cpp, rebuild llama-server, check is my llama build stale / which binary the rig is using, ask where a build lives or which fork produced a binary, or record a patch for a model. Reports checkout HEAD, drift vs origin/master, every build tree's commit/build, and which binary the llama-swap rig resolves to — then rebuilds a tree only from a clean checkout with --ff-only. Read-only by default; never force, reset, commit, switch branches, or flip the rig config."
allowed-tools: "Bash(git:*) Bash(cmake:*) Bash(python3:*) Read"
---

# llama-build — upstream llama.cpp & llama-server builds

Intent first: *why call this?* Because the rig must run a `llama-server` built
from the current upstream commit — a stale binary silently loses fixes, and a
broken binary (missing shared libs) leaves slots dead for no visible reason.
This skill is the safety surface for that problem. It is **read-only unless you
ask it to change something**, and even then it refuses to clobber local work.

The CLI lives at [scripts/llama_build.py](scripts/llama_build.py). Add `--json`
(before or after the subcommand) for clean machine-readable output on stdout;
progress and errors always go to stderr. Exit codes are distinct — see below.

## Step map (D/P/H)

- [D] Status/map checkout and builds — `scripts/llama_build.py`
- [P] Judge stale/broken/drift from status output
- [D] Update/rebuild ff-only tree — `scripts/llama_build.py`
- [H] Clean checkout; approve rebuild and rig flip

## Available scripts

- **`scripts/llama_build.py`** — Inspect, update, and patch-track the upstream
  llama.cpp checkout and its build trees (`status`, `map`, `update`, `patch`).
  Run from this skill directory: `python3 scripts/llama_build.py --json status`.

## Discovery & workflow (omnicli codemode)

Drive this skill via omnicli Code Mode: one `codemode{code}` plan (QuickJS-WASM) calling known tools as `await tools.*`.
Discover in-plan with `searchTools(q)` / `api(...)` and read contracts with `describeTool(name)` / `describeNamespace(name)`.
See `orchestration/omnicli/SKILL.md`.

## Exit codes

The script uses distinct codes for different failure types so an agent can react
without parsing stderr. The same table is printed by `llama_build.py --help`.

| Code | Meaning |
| :--- | :--- |
| 0 | success |
| 2 | invalid arguments (bad CLI input or a refused/unsafe request; argparse also uses 2) |
| 3 | not found (checkout, build tree, patch file, or `CONTEXT.md` markers missing) |
| 4 | auth/permission (cannot read or write a required file) |
| 5 | external command failure (git/cmake command or binary `--version` probe failed) |

## Commands

### `status [--fetch]`

The main safety surface. Reports:

- **checkout HEAD** and branch, plus **drift vs `origin/master`** (ahead/behind).
  It does **not** fetch unless you pass `--fetch`; without a local
  `origin/master` it tells you to re-run with `--fetch` instead of guessing.
- **every `*/bin/llama-server` build tree** with the commit and build number
  from its `--version`, whether it matches HEAD, and flags for `stale` (different
  commit) and `broken` (won't execute — e.g. a missing `libhipblas.so.3`).
- **which binary the rig config resolves to** (`server_upstream_vulkan` in
  `hardware/model-layer/config/llama-swap.yaml`) and whether *that one* is
  current. It reports the rig path but never edits it.

When stale/broken builds exist, they are listed explicitly; `clean` is true only
when the rig binary is current, no tree is stale or broken, and drift is 0/0.

```sh
python3 scripts/llama_build.py status
python3 scripts/llama_build.py --json status
python3 scripts/llama_build.py status --fetch        # refresh origin/master first
```

### `update [--dry-run] [--fetch] [--tree NAME] [--jobs N]`

- **Aborts if the checkout is dirty** with an actionable "commit or stash first"
  message — it never force-resets or clobbers local work. This check runs
  *before* any fetch or pull.
- Optionally fetches, runs `git pull --ff-only` (fast-forward only — never force,
  never reset, never commit, never switch branches), then rebuilds the chosen
  tree with `cmake --build <tree> --parallel N`.
- Default tree is `build-vulkan`; `--jobs` defaults to the CPU count.
- **Verifies** the rebuilt binary's `--version` commit equals checkout HEAD and
  emits `before_commit`, `after_commit`, `binary`, and `verified` as structured
  JSON. A mismatch is a non-zero exit.
- `--dry-run` prints the exact commands (stderr and, with `--json`, the `commands`
  field) without executing anything.

```sh
python3 scripts/llama_build.py update --dry-run
python3 scripts/llama_build.py update --fetch --tree build-vulkan --jobs 8
python3 scripts/llama_build.py --json update
```

### `map [--json] [--render] [--check]`

The answer to *where do my builds live and which one serves this slot?* It
scans the declared roots (`MAP_ROOTS`, never the whole disk), resolves every
`llama-server` to its nearest checkout, probes `--version`, and joins it with
the launchers in `sh/` and `launchers/` plus the `macros:` block of
`llama-swap.yaml`. Output is the same object with or without `--json`: builds
(commit, backend, provenance `upstream`/`fork`/`dist`/`source`), consumers
(each launcher and rig macro with its target), `drift`, `dead` (target missing),
`unwired` (no consumer) and `orphans`.

`--render` rewrites only the generated block in [CONTEXT.md](CONTEXT.md);
`--check` exits non-zero (5) when that block no longer matches the machine.
Neither touches a build or the rig config.

```sh
python3 scripts/llama_build.py map
python3 scripts/llama_build.py map --render
python3 scripts/llama_build.py --json map --check
```

### `patch record` / `patch list`

- `patch record --model NAME --patch FILE --symptom TEXT` stores a copy of the
  patch under [patches/](patches/) and appends an entry to
  [patches/ledger.json](patches/ledger.json) with model, symptom, base commit,
  UTC date, and status `applied`.
- `patch list` runs `git apply --check` on each recorded patch against current
  HEAD and reports `still-applies` vs `superseded` (and `missing` files). It does
  not mutate the ledger. See [patches/README.md](patches/README.md) for the
  format and why model + symptom are recorded.

Two patches are recorded in `ledger.json`, both currently `superseded` against HEAD per `patch list`:
`nemotron-3.5-rerank-8b-8f06d408.patch` (model `nemotron-3.5-rerank-8b`) and
`navidc-ocr-11ee4f54.patch` (model `navidc-ocr`). A third patch file,
`nemotron-3.5-rerank-native-rerank.patch`, exists in `patches/` but is unledgered (not in `ledger.json`).

```sh
python3 scripts/llama_build.py patch record \
  --model qwen3.6-35b --patch /path/to/fix.patch \
  --symptom "MTP draft head crashed on mmproj load"
python3 scripts/llama_build.py --json patch list
```

## Tree semantics

Trees are sibling CMake build directories in the checkout
(`/run/media/rodri/AI/llama.cpp`). The live set changes; this is the shape, not
a promise — run `status` and `map` for the current truth.

- `build-vulkan` — the rig macro (`server_upstream_vulkan`) and `llama-router`
  point here; `update` rebuilds it by default.
- `build-rocm10` — HIP build of the same checkout, used by
  `luffy-hermes-mtp-vulkan.sh`. It needs
  `LD_LIBRARY_PATH=/opt/rocm/core-10.0/lib`; without it `--version` fails with
  `libhipblas.so.3`, which is *not* a broken build.
- `build` — old tree still used by `bge-small.sh` and `lighton-ocr.sh`.
- `build-rocm`, `build-rocm-head` — superseded; no consumer.
- Forks live beside the checkout (`llama-raon.cpp`, `llama.cpp-sensenova-loop`,
  `ROCmFPX*`) with their own `build-*` trees; [CONTEXT.md](CONTEXT.md) has the
  full location tree and the generated binary map.

A build is **current** when its `--version` commit equals *its own* checkout's
HEAD. Upstream freshness is separate: `status --fetch` compares that HEAD to
`origin/master`. This skill never auto-flips the rig config; the
`server_upstream_vulkan` macro is a deliberate, separate edit.

## Rules

- `status` is the first thing to run before debugging "why is this model slow /
  broken / missing a fix".
- An update needs a clean checkout; if the user has local work, stop and let
  them commit or stash it. No force / reset / branch switches.
- The **rig config, slot roster, and port assignments are owned by
  `model-layer`** — this skill only reads the config path and reports it. Do not
  come here to add models, aliases, or ports; go to `model-layer` / `ports.py`.
- Patches are recorded with the model and symptom so future rebuilds can tell
  whether upstream fixed them; keep ledger and patch files in sync via the CLI.
