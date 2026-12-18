# ops - send to everyone, with a person in the loop

One job: create drafts to the cohort through the harness connector (Gmail MCP), never through a custom sending agent.

## Inputs
- Reference (every run): `../learners.csv` (folder owns the recipient list)
- Working (this send): the file or note to attach, named by the owner.

## Process
1. Confirm the recipient rule with the owner ("everyone" means the roster in the sheet).
2. Create one draft per recipient via the connector; attach the named file. Do not send.
3. Stop and hand the drafts to the owner.

## Outputs
- Unsent drafts in the mailbox, addressed from the roster.

## Check
A person reads every draft, injects opinion on wording and examples, and sends. Nothing in this folder sends by itself.
