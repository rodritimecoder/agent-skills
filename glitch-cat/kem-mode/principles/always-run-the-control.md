# Always Run the Control

**Apply when:** Claiming your agent system beats a simple baseline, where one model call runs the same jobs first.

**Rule:** Before claiming a multi-agent system wins, run the simplest version on the exact same worktree and jobs: one model call, or one session. No control, no claim.

**Why:** On simple jobs a single call can beat a whole team in a fraction of the tokens, and if you never run the control you never learn whether your agents were decoration.

**In practice:**
- Run a single model call on the exact same worktree and jobs as the control before claiming a multi-agent system beats it.
- Run the simplest version side by side with your system on those same jobs.
- Report the control's number next to yours, even when yours wins.

**Kem:** *"Always run the simplest version on s- alongside a single quarter of the model because on simple jobs, it can beat out a whole team in a fraction of the tokens."* — Demystifying Orchestration [02:28] *(ASR: `s-` = cut-off; `a single quarter` = a single call)*
