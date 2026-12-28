# Align Before Planning

**Apply when:** Starting a non-trivial build, plan, or spec — make the model restate your goal and problem in its own words before you move to planning or write code.

**Rule:** Do not open planning until the model can play back your goal, expectations, and the problem being solved in its own words — then capture the agreed state in one plan file and hand execution to a fresh session.

**Why:** AI turns unstated assumptions into code. A one-sentence restatement surfaces misunderstandings before anything is built, while keeping planning in the aligned session and executing in a fresh session keeps the plan file as the single source of truth.

**In practice:**
- Ask the model: *"Restate in your own words what you think the user's goals are and what problem they're trying to solve."*
- Alternatively, interview interactively (`grill-me` style) or draft the outcome summary first until intent matches.
- Watch for sycophancy: models are eager to agree and easy to lead, so alignment gives false security if you steer too hard — probe assumptions and ask what could be wrong.
- Once aligned, write the agreed goal, acceptance criteria, and slices into one plan file; clear context before execution so a fresh lead reads the file, not chat history.

**Kem:** *"Restate in your own words what you think the user's goals are and what problem they're trying to solve."* — Heart to Heart About Alignment and Intent [00:18]

**Kem:** *"Once the model can tell you your goal and what you expect in its own words, that's when you move to planning."* — [01:40]

**Kem:** *"Once you're aligned, you run the planning skill in the same session and it turns everything you've agreed into one plan file. That file is where the state is kept."* — Simple Multi-Agent Orchestration [00:00]
