# {name} - cohort workspace map

Identity: one folder running a cohort for {name}. Point any file-reading model at this folder and ask where things stand; this file routes only.

## Where things live

- `learners/` - one record per learner, copied from `learners/record-template.md`; `learners.csv` is the same roster as a sheet.
- `sessions/` - one folder per session, copied from `sessions/session-template/`.
- `ops/` - sending drafts to everyone: folder owns recipients, a connector makes drafts, a person reads before send.

## Where to go for task X

- Who is this learner / where does everyone stand -> read `learners/CONTEXT.md`, then the records named.
- Prepare or debrief a session -> read `sessions/CONTEXT.md`, then that session's folder.
- Send material to the cohort -> read `ops/CONTEXT.md` first. Never auto-send.

## Rules

- Load only the records the question needs; never load the whole cohort.
- Status lives in the records themselves. Unknown stays unknown.
