# The Screen Is the Harness

**Apply when:** Designing or customizing the operator interface over an agent CLI, or reviewing motion/interactive behavior that static frames hide.

**Rule:** Separate the agent engine from the screen: read the engine's headless event stream to build a surface that fits your workflow, handle permissions and presentation redaction in the screen/hooks layer, and feed motion or live interaction back directly when stills cannot show felt behavior.

**Why:** What you stare at shapes how clearly you think, and engines that emit structured events (`stream-json`) let your UI draw diffs, usage, and permission cards without changing the engine. For interactive UI, still frames miss pacing and scroll feel — the surface itself is part of the harness.

**In practice:**
- Inspect the engine's headless structured event stream first (on-slide conceptual events: `init`, `text`, `tool_use`, `tool_result`, `can_use_tool`, `result`; verify the actual wire schema such as `system/init`, nested blocks, and SDK `canUseTool` callbacks before parsing) before building custom wrappers.
- Route permission prompts and display-side redaction (such as masking PII at render while keeping the model's context intact) through your screen and hooks layer.
- Respect provider licence terms: ship the screen, not someone else's login or shared subscription.
- When evaluating animation, scroll, or timing, capture video or drive the live screen directly instead of judging isolated screenshots.

**Kem:** *"This is me typing into cloud code [Claude Code] on a screen I designed myself running on my own subscription."* — Design Your Own Screen for Claude Code [00:00]

**Kem:** *"You run it in headless with dash P and ask for stream Json and it stops drawing its own screen and prints events instead. One line of data for every single thing that happens."* — [00:50]

**Kem:** *"A model can read every word on it, but it sees a set of still frames, so it has no idea how this feels when you scroll."* — Astra 6.3 Design Benchmarks [01:05]
