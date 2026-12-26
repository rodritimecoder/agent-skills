# Kem Observe — Agent Rules

Read [`CONTEXT.md`](./CONTEXT.md) for architecture, boundaries, and the full route, mutation,
verification, and provenance rules; read [`README.md`](./README.md) for the front door.

- Use `kem-observe` for local Langfuse/OpenCode lifecycle work; never add a custom viewer,
  capture plugin, trace store, or tailnet exposure.
- Mutation, secrets, verification, context-ledger, and provenance rules are normative in
  `CONTEXT.md` § Agent Rules.
- Never print secrets; keep the context ledger body-free and read-only from the reader side.
