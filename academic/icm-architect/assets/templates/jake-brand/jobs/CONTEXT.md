# jobs - one record per client job

One job: hold each job as its own folder record so status is readable from disk.

## Inputs
- Reference (every run): `brief-template.md` in this folder.
- Working (this job): the job folder being worked on.

## Process
1. Copy `brief-template.md` to `jobs/<job>/brief.md` and fill it with the owner.
2. Do the work with `brand/` and `knowledge/` loaded only as the brief names.
3. Record the outcome and date in the brief when done.

## Outputs
- `jobs/<job>/` — brief, drafts, final output.

## Check
A person reads the finished job record and confirms the output in it is the version that was sent.
