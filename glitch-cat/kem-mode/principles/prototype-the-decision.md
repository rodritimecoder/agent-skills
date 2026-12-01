# Prototype the Decision

**Apply when:** Unsure which way to go on reversible work — build a throwaway spike to prove the choice instead of asking.

**Rule:** When a decision is reversible and the answer is discoverable, do not spend a human round trip on it. Build the smallest thing that settles it, show what it proved, and pick on the evidence. Ask only when the question is what or why, or when the action cannot be undone.

**Why:** An agent that stalls on "should I do X?" spends the human's attention on a question it could answer itself, and a guess spends it on a coin flip. A spike turns an opinion into evidence, and evidence is what a reviewer can check. The same licence is dangerous on intent: a prototype can tell you what works, never what the user wants.

**In practice:**
- Keep the spike throwaway: it exists to answer one question, and its output is evidence, not code to ship.
- Build the smallest version that discriminates — two or three candidates, not a rewrite of the feature.
- Show the result, not the effort: what it proved, what it ruled out, and which option the evidence supports.
- Escalate instead of prototyping when the change is irreversible (a migration, a public API, a deletion), when the question is what the user wants, or when the spike would cost more than asking.
- If the spike contradicts the plan, write the finding into the plan before building further.

**Kem:** *"this can begin before anything's even built, where an agent can prove a decision with a quick prototype instead of guessing."* — The Verification Stack [00:20]
