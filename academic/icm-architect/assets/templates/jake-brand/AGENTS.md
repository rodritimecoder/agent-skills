# {name} - brand workspace map

Identity: brand library and job records for {name}. One folder, pointed at any model that reads files, is the brand agent. This file routes only; it never holds content.

## Where things live

- `brand/` - rules, logos, fonts, assets, voice. Start here for anything brand.
- `knowledge/` - company facts and sources. Start here for what is true.
- `jobs/` - one record per client job, copied from `jobs/brief-template.md`. Start here for a specific job.

## Where to go for task X

- Design, deck, proposal, voice or layout question -> read `brand/CONTEXT.md`, then only the brand file it names.
- Factual question about the company -> read `knowledge/CONTEXT.md`, then the source it names.
- Work on a named job -> read `jobs/CONTEXT.md`, then that job's folder only.

## Rules

- Load only what the question needs; never load the whole workspace.
- Unknown stays unknown: report a gap instead of inventing brand facts.
- A person approves client-facing output before it leaves the folder.
