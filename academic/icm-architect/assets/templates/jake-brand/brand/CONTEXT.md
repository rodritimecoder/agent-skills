# brand - rules, logos, fonts, assets, voice

One job: constrain every brand answer to the real assets and rules in this folder.

## Inputs
- Reference (every run): files in this folder, named by the question being answered.
- Working (this job): `../jobs/<job>/brief.md`

Do NOT load: other jobs, the whole asset tree, knowledge sources unrelated to the question.

## Process
1. Read this contract, then only the named rule or asset file.
2. Answer or draft using the exact logo, font, colours and voice found here.
3. If a needed asset or rule is missing, stop and say which.

## Outputs
- Drafts and renders land in the current job folder, named in its brief.

## Check
A person compares the output against the named brand rules and injects opinion where best is relative (layout, emphasis, tone) before anything is sent.
