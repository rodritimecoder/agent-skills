---
name: okf-architect

description: >
  Create, update, migrate, repair, or validate an Open Knowledge Format (OKF) v0.3 bundle,
  including recording a verification, and answer questions from an OKF bundle reporting the
  provenance, trust tier, freshness, and attestation status of every concept used. Use when the
  user asks to write, generate, bootstrap, enrich, migrate, repair, or validate OKF documents or
  a knowledge bundle; to document tables, datasets, metrics, APIs, or playbooks in OKF; to add
  provenance, trust, lifecycle, or attested-computation fields; to check a bundle for OKF
  conformance; or to ask what a metric, table, policy, or procedure means according to a bundle,
  which concepts are stale, deprecated, or unverified, or for a value an Attested Computation
  defines. Repair or recording a verification is generate mode; answer-only is consume mode and
  does not write.

license: Apache-2.0

compatibility: "Requires Python 3.9+ and PyYAML (pip install pyyaml). No network access needed."
allowed-tools: "Bash(okf:*) Bash(okf-architect:*) Bash(python3:*) Read Write"
---

# OKF Architect (`okf-architect`)

Build, maintain, and answer from **Open Knowledge Format (OKF v0.3)** bundles. This skill is a
pure upstream mirror folded into one local skill: upstream `okf-generate` + `okf-consume` at the
pinned commit in [`UPSTREAM.md`](./UPSTREAM.md). The specification is mirrored verbatim in
[`references/SPEC.md`](./references/SPEC.md) (v0.3).

An OKF bundle is a directory tree of Markdown files with YAML frontmatter. A concept is a
Markdown file whose frontmatter has a non-empty `type`; a file without frontmatter or `type`
(such as a `README.md`) is not a concept. A non-`.md` file is an asset. The names `index.md`
and `log.md` are reserved at every level.

## Mode router

- **Generate mode** — create, update, migrate, repair, validate, or record a verification. May write.
- **Consume mode** — answer questions from a bundle. Read-only: do not write. If the task turns
  out to need create/change/repair/migrate/verify, stop and use generate mode instead.

## Step map

- [P] Choose mode; find bundle root; list readable sources (generate) or relevant concepts (consume)
- [P] Write or repair concepts and `index.md`/`log.md` (generate only)
- [D] Validate with `scripts/validate.py` (generate) / scan with `scripts/scan.py` (consume)
- [H] Record a `human:<id>` verification only when that person confirmed the content and stated their id

## Available scripts

Both upstream scripts need Python 3.9+ and PyYAML; without PyYAML they exit 2 with an install hint.

- `scripts/validate.py` — upstream verbatim: conformance check (`--json`, `--strict`, `--now`).
- `scripts/scan.py` — upstream verbatim: list concepts with trust/status/freshness
  (`--type`, `--tag`, `--grep`, `--current`, `--stale`, `--deprecated`, `--unverified`, `--json`, `--now`).
- `scripts/viz.py` — local CLI (not upstream): renders a bundle as a self-contained graph
  viewer for human exploration; `--out` sets the output path, `--name` the display title.
- `scripts/viewer/` — upstream generator mirrored (`document.py`, `generator.py`); the renderer
  (`scripts/viewer/templates/viz.html`, `scripts/viewer/static/viz.js`, `scripts/viewer/static/viz.css`) is a local deviation (canvas force
  simulation, Obsidian-dark palette, no network) — see `UPSTREAM.md`. The default output is
  `<bundle>/viz.html`, a generated asset that does not affect validation.
- `scripts/okf_architect.py` — local shim (see `UPSTREAM.md`): dispatches `validate`/`scan`/`viz`
  to the siblings above and propagates their exit codes. Installed names `okf` and
  `okf-architect` both point at this shim.

```bash
okf validate <bundle> [--json] [--strict] [--now DATETIME]
okf scan <bundle> [--json] [--type|--tag|--grep|--current|--stale|--deprecated|--unverified] [--now]
okf viz <bundle> [--out PATH] [--name NAME]
python3 scripts/viz.py <bundle>
python3 scripts/okf_architect.py validate <bundle>
python3 scripts/validate.py <bundle>
python3 scripts/scan.py <bundle>
```

References: [`references/frontmatter.md`](./references/frontmatter.md) (every field + syntax),
[`references/templates.md`](./references/templates.md) (a template per document type),
[`references/attested-computations.md`](./references/attested-computations.md),
[`references/migration.md`](./references/migration.md) (v0.1/v0.2 → v0.3),
[`references/trust.md`](./references/trust.md) (exact trust, freshness, conflict, path, value rules).

## Shared honesty rules

1. **Write only what a source supports.** Do not invent columns, partitions, URLs, owners,
   numbers, policies, or review dates. If a fact has no source, omit it or ask the user.
2. **Record provenance.** List the sources of each concept in `sources`; attach each specific
   claim to its source with a footnote whose label is the source `id`.
3. **Record authorship honestly.** Set `generated.by` to your own actor, `<tool>/<model>`; in
   this skill's examples `<tool>` is `okf-architect/v0.3`-style, e.g. `okf-architect/v0.3`.
4. **Do not claim a verification that did not occur.** Do not add a `verified` entry to content
   that you generated in this run. Add a `human:<id>` entry only when that person confirmed the
   content, asked you to record it, and stated their id. Never infer an id from the machine.
   Without an id, record no verification and say why.
5. **Never write the computation of an Attested Computation.** Copy it exactly from a sanctioned
   source, cite that source. If none exists, describe the metric without one and report the gap.
6. **Keep what you do not own.** When you update a file, keep its unknown keys, its `verified`
   history, and text that a person wrote. Do not rewrite values that you did not change.

Trust tiers: no current `verified` event ⇒ *unverified*; current events from non-`human:`
actors only ⇒ *machine-confirmed*; a current `human:` event ⇒ *human-reviewed*. An event is
current when its `at` is ≥ `generated.at`, or `generated` is absent.

## Generate mode

### 1. Set the scope

1. Find or choose the bundle root. If it exists, read its root `index.md` and `log.md` first and
   note its `okf_version`.
2. List the sources you can read (schema metadata, docs, runbooks, user notes); tell the user
   which sources you cannot read. If scope is unclear, ask which assets/topics to include.

### 2. Plan the tree

1. One concept per file; the concept ID is the file path without `.md`.
2. Group by kind (`datasets/`, `tables/`, `metrics/`, `computations/`, `policies/`,
   `playbooks/`, `references/`); reuse directory names the bundle already has.
3. Stable lowercase file names; never two paths differing only by case; never name a concept
   `index.md` or `log.md`. If you plan more than 10 files, show the planned tree first.

### 3. Write each concept

Start with a line exactly `---`, end frontmatter with the next `---` line. Set `type` (reuse
names the bundle already uses), a one-sentence `description`, `resource` for described assets,
`tags` as a YAML list. Write `generated.at`/`verified[].at` as RFC 3339 date-times with offset
(quote timestamps, actors, and number/boolean-looking values; never repeat a key — see
`references/frontmatter.md`). Body: one to three opening paragraphs (what it is, grain/scope,
use, caveats), then `# Schema` / `# Examples` / `# Computation` where they apply.

```yaml
---
type: Metric
title: Gross margin
description: Gross margin for a period.
tags: [sales, orders]
generated:
  by: okf-architect/v0.3
  at: "2026-06-30T14:00:00Z"
sources:
  - id: margin-policy
    resource: /policies/margin-standard.md
    title: Margin standard
---

# Gross margin

Body text. A specific claim carries a footnote whose label is a `sources[].id`.
```

### 4. Link concepts and write paths

Link to other concepts with standard Markdown links, once per section, not from headings or
code; body links relative to the file (e.g. `../tables/orders.md`). Path fields (`resource`,
`sources[].resource`, `computation`, `executor.resource`, `attester.resource`,
`superseded_by`) take a leading `/` (bundle-root-relative). Percent-encode spaces. Link only to
concepts that exist or that you create in this run.

### 5. Record provenance, trust, and lifecycle

Each `sources` entry needs a stable `id`, `resource`, and `title`; add `author`,
`usage_count` (with `usage_window`), or `last_modified` only with real values. Set
`generated` on each concept you create or change in meaning (format-only fixes keep it). Write
actors as `<producer>/<version>` or `<scheme>:<id>` (`human:`/`team:`/`process:`); only
`human:` gives human-reviewed. Omit `status` for normal content (missing = `stable`);
`status: draft` if incomplete/needs owner review; `status: deprecated` keeps the file and its
`verified` history, with `superseded_by` and the reason in the body. On move/rename keep
`generated`/`verified` and leave a deprecated stub at the old path. Set `stale_after` only
when a source has a known review/refresh cycle — do not guess a date.

### 6. Write an attested computation

Only with a sanctioned computation (honesty rule 5): its own concept with
`type: Attested Computation` (usually `computations/`), `runtime`, parameters, computation
block, executor, and attester per `references/attested-computations.md`; link it from each
concept that uses its value.

### 7. Write index and log files

Update `index.md` in each changed directory: entries `* [Title](path) - description` copied
from frontmatter, grouped under headings; no frontmatter below the root. Root `index.md`
frontmatter: `okf_version: "0.3"`, `title`, one-sentence `description`, `license` when known
(keep existing frontmatter when regenerating). `log.md`: no frontmatter, `## YYYY-MM-DD`
headings, newest date first.

### 8. Validate

Run `python3 scripts/validate.py <bundle-root>` (or `okf validate <bundle>`). Fix each error;
fix each warning or tell the user why you kept it (W120 is correct only for documentation such
as a `README.md`). Read info findings (stale concepts, verifications older than content). If
you cannot run the script, check SPEC §11.1 by hand.

### 9. Report

Files created/changed; concepts marked `draft`/`deprecated`; concepts needing a new
verification; facts you could not source; the validation result.

**Update an existing bundle:** change only what sources support, keep other content and its
exact form; update `generated.at` only for a change in meaning; keep each `verified` entry and
tell the user when a meaning change needs a new verification.
**Migrate an older bundle:** follow `references/migration.md`.

## Consume mode

### 1. Find the bundle root

Look for an `index.md` with frontmatter marking the root; read its `okf_version`, `title`, and
`description` to choose among bundles. Without one, use the top directory whose `.md` files
have frontmatter `type`. If `okf_version` is not `0.3`, apply the older-bundle fallbacks in
`references/migration.md` / SPEC §12.1 (see "Read an older bundle" in upstream consume rules).

### 2. Find the relevant concepts

Do not read the whole bundle at once. Run `python3 scripts/scan.py <bundle-root>` (filters
above) and/or read root then relevant directory `index.md` files. Open only needed concepts;
also grep the same topic to find conflicts.

**Visualize.** Render a bundle for human exploration with `okf viz <bundle>`. The graph is a
view over concepts and their links: answers still come from scan plus reading the concepts, so
the viewer is not a source of truth. Edges come from body Markdown links only — `sources`/
path fields and footnotes do not create edges. `--name` defaults to the bundle directory name
(not the root index `title:`). Consume mode is read-only: visualizing someone else's bundle
requires `--out` outside the bundle (the default writes `<bundle>/viz.html`).

### 3. Read each concept

Concept = `.md` with non-empty frontmatter `type`; skip `index.md`, `log.md`, files without
frontmatter/`type`, and dot-paths. Read frontmatter (`type`, `title`, `description`,
`resource`, `tags`, trust/lifecycle), then body (`# Schema`, `# Examples`, `Computation`).
Follow relevant links; resolve links/path fields per `references/trust.md` paths — never read
outside the bundle root from the local file system. A missing link target is missing knowledge,
not an error.

### 4. Judge trust and freshness

Trust tier from current verification events only (shared rules above); if every event is older
than `generated.at`, say it was verified only before its last change. Status: missing =
`stable`; `draft` say so; `deprecated` do not present as current — follow `superseded_by` (or
links/body) and say you did; any other value is not current — show the raw value. Freshness:
stale when now ≥ `stale_after` (a date alone means 00:00 UTC that day); an unparseable
`stale_after` is stale and malformed. Stale means "check again", not "false". Weigh source
credibility signals (`author`, `usage_count`/`usage_window` by order of magnitude,
`last_modified`) as facts, not scores.

### 5. Resolve conflicts

Prefer, in order: current status (`stable`/`draft`); higher trust tier; not stale; later
`generated.at`. Tell the user about the conflict and your choice.

### 6. Get a value from an attested computation

Load `runtime`, `parameters`, `executor`, `attester`; the computation is the file `computation`
names, else the first fenced block under a `Computation` heading — if neither, say it is not
attestable. Supply declared parameter values only; do not change the computation or write your
own query/executor. Execute `executor.resource` exactly as given, collect its receipt fields,
run the attester code at `attester.resource` on receipt + value (never imitate it), and gate per
`references/trust.md`: attestation failure ⇒ do not show the value in any form, show the reason;
no `runtime`/`attester` ⇒ never call it attested; stale computation ⇒ warn before showing.
If you cannot execute, show the computation with parameters bound and say it did not run and is
not attested. `verified` and attestation answer different questions — report both.

### 7. Answer

Answer first, then list, using these terms exactly:

- **Concepts used:** each ID with trust tier (`unverified`, `machine-confirmed`,
  `human-reviewed`), status, and freshness; plus `attested`/`not attested` when a value came
  from an Attested Computation (that describes this run).
- **Citations:** for each supporting footnote `[^id]`, the `title` and `resource` of the
  `sources` entry with that `id`.
- **Gaps:** parts of the question the bundle does not cover. Label general knowledge as such.
