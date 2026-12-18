# Upstream draft: name OpenCode traces at ingestion

**Target:** `langfuse/opencode-observability-plugin` 0.7.0
**Problem:** the plugin sets `session.id`, tags, user, and environment, but never sets
`langfuse.trace.name`. Langfuse renders `trace.name || trace.id`, so every trace is the raw
32-hex ID and the traces list is unreadable. Langfuse cannot rename a trace after ingestion,
so this has to happen when the root span starts.

**Scope:** one attribute on the app-root `opencode.turn` span. Child sessions keep the parent
trace name; the root of each trace (including a T3 delegate's own trace) names itself.

## Source change

In `src/langfuse.ts`, inside `traceFormattedUserMessage`, the `startTurn` block
(`startSpan("opencode.turn")`, around line 661 on 0.7.0):

```diff
       const span = this.traceState.tracer.startSpan("opencode.turn", { attributes: {
         "langfuse.observation.type": "agent",
         "langfuse.internal.is_app_root": !parentSpan,
         "session.id": input.sessionID,
+        ...(parentSpan ? {} : { "langfuse.trace.name": formatTraceName(formattedMessage) }),
         "langfuse.observation.input": JSON.stringify([formattedMessage]),
         "langfuse.observation.metadata": JSON.stringify({
           messageID: input.messageID,
           agent: input.agent,
           providerID: input.model?.providerID,
           modelID: input.model?.modelID,
           parentSessionID
         })
       } }, context.active());
```

Helper, near the other formatting helpers:

```ts
const TRACE_NAME_LIMIT = 60;

function formatTraceName(message: { content: unknown }): string {
  const content = message.content;
  const text =
    typeof content === "string"
      ? content
      : Array.isArray(content)
        ? content
            .map((part) =>
              part && typeof part === "object" && typeof (part as { text?: unknown }).text === "string"
                ? (part as { text: string }).text
                : "",
            )
            .join(" ")
        : "";
  const normalized = text.replace(/\s+/g, " ").trim();
  return (normalized || "opencode turn").slice(0, TRACE_NAME_LIMIT);
}
```

The same attribute can be added in `makeAppRootSpanProcessor` (`src/langfuse.ts:2027`),
which already marks app roots and has the span's `langfuse.observation.input` attribute.
The `startSpan` site is safer: it is the one place that already knows `parentSpan`, whereas
the processor runs before the plugin applies the child-session `is_app_root = false`
correction.

## Why only the app root

`parentSpan` is set for a session with `parentSessionID` (a T3 delegate or nested session).
Writing the attribute there would name the parent trace after the child's prompt. The guard
keeps the parent's name and lets every separate top-level trace name itself.

## Tests

1. A turn with `"audit the observe skill"` produces `langfuse.trace.name = "audit the observe skill"`.
2. A 200-character prompt is truncated to 60 characters with whitespace collapsed.
3. A child session (`parentSpan` present) does not emit `langfuse.trace.name`.
4. A non-text or empty content array falls back to `"opencode turn"`.
5. Integration: one real turn appears in the Langfuse traces list with the prompt label, and
   the detail heading renders `<name>: <trace-id>`.

## Optional follow-up

Tool spans are named only `input.tool` (`shell`, `read`, `edit`), so a waterfall with several
shell calls is ambiguous. A second upstream change could name them
`tool:<name> · <first 40 chars of the command/path>`, but that is a readability change, not a
correctness one.
