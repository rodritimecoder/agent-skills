# Red Is Red

**Apply when:** Watching a check come back red, where you hold red as red and no model may relabel it old or not-mine.

**Rule:** A failing check is a fact about the work now. No model may relabel it "old", "pre-existing", or "not mine" to get past it.

**Why:** The moment a red check can be argued away, the gate is an opinion again and the builder's summary replaces the evidence.

**In practice:**
- Red is red: no model may relabel a failing check as "old", "pre-existing", or "not mine" — if a check is noisy, fix it in code.
- It applies the moment a check has gone red and a model argues it is not the model's fault.
- If the failure truly predates your change, hold it red anyway: fix it, or get the human to accept it in the open, never by relabelling.

**Kem:** *"His own records show it in one job a lint check came back red. The builder called the errors old and marked it ready, and the code reviewer never linted that file. The human approved a summary that didn't mention it, and in the other approved with no human at all."* — Software Factory Reaction [01:27]
