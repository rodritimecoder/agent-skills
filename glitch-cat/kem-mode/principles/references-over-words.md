# References Over Words

**Apply when:** Asking a model to design visual interfaces, illustrations, motion, or creative styling — lead with real images, mood boards, and rendered artifacts instead of prose descriptions.

**Rule:** Stop describing visual quality in words; give the model concrete visual references and a rendered style/component artifact before it builds, and prefer code-rendered graphics with references over hand-typed SVG coordinates.

**Why:** Design skills written purely in prose fail because words cannot carry visual semantics, spacing, feel, or style. Models default to SVG coordinate-typing without visual grounding, which breaks down on expressive illustration and motion.

**In practice:**
- Collect real reference images or a single-style mood board before writing UI/design code; mixing styles confuses the model.
- Walk the model through what you like in each reference so alignment anchors on visible traits, not adjectives.
- Turn the references into concrete tokens, states, and a rendered style sheet (`design-pack`) the model reads before implementing.
- Credit and respect original creative work — take inspiration, never lift designs verbatim.

**Kem:** *"Your job is to give the model the tools to understand what good looks like. And when it comes to design, words will never cut it. Let me say that again. Words will never cut it."* — Design Pack Workflow [00:22]

**Kem:** *"So step one has to be references. Find real images to build on, maybe make a mood board."* — [00:38]

**Kem:** *"Models generally reach for SVG, which is basically drawing by typing in coordinates, and it often just looks awful because it doesn't really understand visual semantics."* — Astra 6.3 Design Benchmarks [00:19]
