# README Maintenance — keeping the docs honest after new work

The loop that keeps [README.md](README.md) fully current. Run it after any
work that changes the repo's *structure* (new shelf/dir, mode, artifact,
gate) and before committing. A clean run is the control proving docs match
disk — if `./readme-check` is clean, README needs no edit at all.

## The loop

1. Run `./readme-check` at the repo root. It diffs the README face (plus
   INDEX and the agent pointers) against disk and prints one drift per fix.
2. Work the printed findings top to bottom. Each names the file that is
   lying and where the truth lives on disk.
3. Re-run until clean — never edit the checker to make a real drift
   disappear; fix the doc (or the disk) it names.
4. Commit with the work that caused the drift, and push.

## Never

- Never hand-edit a generated index (`INDEX.md`, `_index.md`); regenerate it
  with its script.
- Never fix drift by weakening `./readme-check` — add a check only when a new
  structural truth appears, with a mutated fixture proving it can fail.
- Never put per-record changelogs in README or AGENTS.md; the index is the
  per-record log, README/AGENTS are the stable face.
