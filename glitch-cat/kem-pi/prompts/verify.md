---
description: Prove the change before committing — run the check, then stamp the commit
argument-hint: "[the check command, e.g. npm test]"
---

Verify the work you just did, then commit it with proof.

1. If no check command was given, find the project's own: `package.json` scripts, `Makefile`,
   `pytest.ini`, `justfile`, or the last `Verified-by:` in `git log -5 --format=%B`.
2. Run it. Read the output. If it fails, fix the cause — do not weaken the test.
3. Commit with the exact command you ran as a trailer:

```
git commit -m "<type>(<scope>): <what changed>

Verified-by: <the check command>"
```

4. If the check cannot run in this environment, say so in the message and leave the trailer off —
   the guard will refuse the commit, which is the correct outcome. Do not invent a passing check.

Report one line: what ran, what it returned, and the commit hash.
