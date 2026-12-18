# Upstream sync

Base: [open-knowledge-format/open-knowledge-format](https://github.com/open-knowledge-format/open-knowledge-format) commit `dfef2d1572aba0f9a1b7d305f6cf02836b62cce1` (Apache-2.0).
Synced: 2026-12-12. SPEC v0.3.

Upstream files below are copied verbatim (Apache headers kept; verify with `diff` against upstream
at the pinned commit). Everything in "Local files" is local and must be re-applied (or deliberately
dropped) after the next upstream sync. There is no other local content in this skill.

## Verbatim upstream files

| Path | Copied from (upstream repo, @ `dfef…`) |
|---|---|
| `scripts/validate.py` | `skills/okf-generate/scripts/validate.py` |
| `scripts/scan.py` | `skills/okf-consume/scripts/scan.py` |
| `references/SPEC.md` | `SPEC.md` |
| `references/frontmatter.md` | `skills/okf-generate/references/frontmatter.md` |
| `references/templates.md` | `skills/okf-generate/references/templates.md` |
| `references/attested-computations.md` | `skills/okf-generate/references/attested-computations.md` |
| `references/migration.md` | `skills/okf-generate/references/migration.md` |
| `references/trust.md` | `skills/okf-consume/references/trust.md` |
| `tests/fixtures/acme_retail/**` | `bundles/acme_retail/**` |

## Local files

| Path | What it is |
|---|---|
| `scripts/okf_architect.py` | Local shim (≤~80 lines): dispatches `validate`/`scan`/`viz` to the verbatim siblings and `scripts/viz.py` respectively via `Path(__file__).resolve().parent`, propagates exit codes verbatim; top-level `--help` exits 0 listing only validate/scan/viz; unknown, bogus-flag, and every dropped command/alias exit exactly 2. Installed names `okf` and `okf-architect` both target this shim. |
| `SKILL.md` | Folded generate+consume skill: upstream `okf-generate` and `okf-consume` condensed into one mode-router skill under the preserved `okf-architect` name; honesty rules kept verbatim where load-bearing; both `Bash(okf:*)` and `Bash(okf-architect:*)` retained in `allowed-tools`. |
| `tests/test_okf_v03.py` | Differential vs upstream fixture, mutations M1–M5, and shim dispatch tests (fixed `--now`, path-scrubbed JSON). |
| `README.md` | Rewritten landing face linking `SKILL.md`. |
| `UPSTREAM.md` | This file. |

## Deliberately dropped (v0.2 local templates, removed in CP2)

These are the OLD local v0.2 templates, distinct from the mirrored `scripts/viewer/` tree
described under "Viewer provenance" below.

- `templates/` (entire tree, all 34 files):
  - `templates/attested_computation_template.md`
  - `templates/concept_template.md`
  - `templates/cornell_portal_template.html`
  - `templates/d3.min.js`
  - `templates/study_workspace_template.html`
  - `templates/viz/index.html`
  - `templates/viz/data/worked_solutions_db.json`
  - `templates/viz/components/academic_drawer.html`
  - `templates/viz/components/anki_modal.html`
  - `templates/viz/components/cornell_modal.html`
  - `templates/viz/components/digup_modal.html`
  - `templates/viz/components/header_hud.html`
  - `templates/viz/components/kanban_board.html`
  - `templates/viz/components/legend_bar.html`
  - `templates/viz/components/pdf_modal.html`
  - `templates/viz/components/video_drawer.html`
  - `templates/viz/css/academic_drawer.css`
  - `templates/viz/css/anki_modal.css`
  - `templates/viz/css/base.css`
  - `templates/viz/css/cornell_paper.css`
  - `templates/viz/css/digup_modal.css`
  - `templates/viz/css/graph.css`
  - `templates/viz/css/kanban.css`
  - `templates/viz/css/pdf_modal.css`
  - `templates/viz/css/video_drawer.css`
  - `templates/viz/js/academic_drawer.js`
  - `templates/viz/js/anki_engine.js`
  - `templates/viz/js/app_init.js`
  - `templates/viz/js/cornell_renderer.js`
  - `templates/viz/js/data_store.js`
  - `templates/viz/js/digup_search.js`
  - `templates/viz/js/graph_engine.js`
  - `templates/viz/js/kanban_board.js`
  - `templates/viz/js/video_player.js`
- `references/RFC_CORNELL_VIEWER.md`
- Dropped CLI commands in the old `scripts/okf_architect.py`: `compile-tree` (aliases `tree`,
  `curriculum`), `audit`, `scaffold`, `index`, `normalize` — now exit 2 via the shim; no code
  paths remain. `viz` is no longer dropped: it is dispatched to `scripts/viz.py` (see below).
  The `graph` alias stays dropped and exits 2.
- The old v0.2 `references/SPEC.md` was replaced by upstream v0.3 verbatim.

## Viewer provenance

Upstream viewer generator and document builder are mirrored from the
same pinned commit `dfef2d1…` (Apache-2.0), under upstream `src/reference_agent/viewer/`
(generator, template, static assets) and `src/reference_agent/bundle/document.py`. Rows
below follow the same "verbatim vs local" split as the tables above.

| Path | What it is |
|---|---|
| `scripts/viewer/document.py` | Upstream verbatim: builds the viewer document model. |
| `scripts/viewer/generator.py` | Upstream verbatim except the `viewer.document` import line, rewritten for the local package layout. |
| `scripts/viewer/templates/viz.html` | REPLACED locally (CP2): renderer shell, no CDN scripts, canvas host. Mirrored verbatim at CP1. |
| `scripts/viewer/static/viz.js` | REPLACED locally (CP2): own canvas continuous force renderer. Mirrored verbatim at CP1. |
| `scripts/viewer/static/viz.css` | REPLACED locally (CP2): Obsidian-dark palette. Mirrored verbatim at CP1. |
| `scripts/viz.py` | LOCAL CLI, not upstream: parses `viz` flags, invokes the generator, writes `<bundle>/viz.html` (or `--out`). |

Local deviations, stated plainly:

- **Generator import line** — the only change to `generator.py` is the `viewer.document` import,
  adapted to this skill's package layout.
- **Renderer replacement** — `viz.js`/`viz.css`/`viz.html` are a labelled LOCAL deviation: an
  own canvas continuous force simulation (repulsion/spring/center/collision, always running)
  with an Obsidian-dark palette (`#1e1e1e` bg, `#a882ff` accent), not upstream's Cytoscape graph;
  the generator's pinned data format is unchanged. The generated HTML is fully self-contained:
  it loads nothing from the network.
- **CDN removal** — upstream loads Cytoscape and `marked` from a CDN; the local renderer loads
  nothing (both replaced locally, above and in the Markdown subset renderer inside `viz.js`).
- **Node color/size** — upstream's generator computes `color` (type palette) and `size` (body
  length) into the data; the local renderer ignores those fields and derives radius from link
  degree and color from its own type palette + accent rules.

Verified-runtime note: both upstream scripts require PyYAML and exit 2 with an install hint when
it is absent; `SKILL.md` `compatibility:` states this (local deviation from the old zero-dependency
claim).
