# knowledge - company facts and sources

One job: answer factual questions from sources in this folder, with the source named.

## Inputs
- Reference (every run): fact files in this folder.
- Working (this job): `../jobs/<job>/brief.md`

## Process
1. Find the fact file the question points at; read only that file.
2. State facts with their source file named. Unknown stays unknown.

## Outputs
- Answers in chat, or fact notes copied into the current job folder.

## Check
A person spot-checks claims against the named source; a claim with no source does not ship.
