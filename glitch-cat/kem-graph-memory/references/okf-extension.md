# OKF v0.3 extension — `x-kem-graph`

`x-kem-graph` is a conformant OKF extension key (SPEC §4.1: unknown keys are allowed at every level; extensions should use the `x-<producer>-<name>` form). It adds the bits OKF core leaves to prose: aliases, typed relations and, through core OKF fields, supersession and staleness.

## Concept frontmatter

| Field | Source | Effect in `kem-graph-memory` |
| :--- | :--- | :--- |
| `type` (required) | OKF core | Entity type |
| `title` | OKF core | Entity name (fallback: filename stem) |
| `description` | OKF core | Condition-bearing note shown under `where:` |
| `status` | OKF core | `stable`/missing/blank and `draft` are current; `deprecated` and unknown statuses are excluded |
| `superseded_by` | OKF core | Path field followed from a deprecated concept to the active one; missing/cyclic/URL/fragment targets are skipped with warnings |
| `stale_after` | OKF core | Stored with the entity; recall labels it `stale — check again` when now ≥ timestamp; malformed values count as stale |
| `x-kem-graph.aliases` | Extension | List of strings; seeded alongside entity names on recall |
| `x-kem-graph.relations` | Extension | List of `{predicate, target}`; target is a bundle path (leading `/` root-relative or relative to the file) |

Body Markdown links to other concepts become untyped `references` relations; links inside fenced code are ignored. Reserved `index.md`/`log.md`, dot-paths, non-concept Markdown (no `type`), and symlinks resolving outside the bundle are skipped.

## Example

```yaml
---
type: POLICY
title: Refund approvals
description: Refunds over £500 require approval by the Ops Manager.
status: stable
stale_after: "2027-01-01T00:00:00Z"
x-kem-graph:
  aliases: [refund, refunds]
  relations:
    - predicate: approved_by
      target: /roles/ops-manager.md
---
```

A deprecated concept kept for history:

```yaml
---
type: POLICY
title: Refund approvals (2024)
description: Legacy rule superseded in 2024.
status: deprecated
superseded_by: /policies/refund-policy.md
x-kem-graph:
  aliases: [legacy policy]
  relations:
    - predicate: approved_by
      target: /roles/ops-manager.md
---
```

The deprecated concept is **not inserted**. Active concepts whose relations or links target it resolve through `superseded_by` to the active replacement. Its own relations/aliases never enter the graph.

## Projection rules

1. Scan the bundle in sorted path order; parse frontmatter; skip non-concepts and reserved names.
2. Classify concepts: current (`stable`, `draft`, blank/missing), `deprecated`, or other/unknown (inactive).
3. Resolve every inactive concept through `superseded_by` chains with cycle detection; collect warnings for bad targets.
4. Insert active concepts as `entities(id=uuid5(type:normalised_title), name, type, description, source_doc, stale_after)`.
5. Insert aliases and relations; resolve targets and deprecated endpoints to active entity IDs; warnings for missing targets; deduplicate identical edges.
6. Recall seeds on names and aliases, walks the recursive CTE up to `--hops`, returns `--top-k` triples plus entity conditions and stale warnings.

## Rules

- Keep the predicate vocabulary small and closed; conditions belong in `description`.
- The model never does the traversal; `recall`/`hook` code does.
- Do not "patch" a stale or superseded fact in the prompt. Fix the source concept, add `superseded_by`, or re-verify and update.
- Never treat stale as false or fresh: the recall output labels it for re-check.
