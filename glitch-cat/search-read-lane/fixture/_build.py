#!/usr/bin/env python3
"""Build the poisoned-refund fixture: 15 notes, 5 questions, planted traps.

Reproduces the shape of the KG-race folder from Kem's 3 Oct live class:
a question whose answer needs three linked facts, two decoy policies, one
temporally scoped delegation, and enough topical noise to beat naive ranking.
"""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
NOTES = ROOT / "notes"
NOTES.mkdir(parents=True, exist_ok=True)

FILES = {
    "refunds-policy-2026.md": """---
status: current
updated: 2026-01-10
source: policy-register/2026-Q1
supersedes: refunds-policy-2024-superseded.md
---
# Refund approval policy (2026)

- Refunds up to £500 may be approved by Customer Support.
- Refunds over £500 require Ops Manager sign-off.
- Exceptions above £2,000 also require Finance Director sign-off.
""",
    "refunds-policy-2024-superseded.md": """---
status: superseded
updated: 2024-03-02
superseded_by: refunds-policy-2026.md
source: policy-register/2024-Q1
---
# Refund approval policy (2024)

- Refunds over £250 require Head of Support sign-off.
- Refund requests are logged in the support queue within one working day.
""",
    "refunds-policy-2026-draft.md": """---
status: draft
updated: 2026-02-20
source: policy-register/2026-Q1-draft
---
# Refund approval policy (draft, not approved)

- Refunds over £1,000 require CEO approval.
- All refunds must be reviewed by Finance before payment.
""",
    "org-ops-manager.md": """---
status: current
updated: 2026-01-05
source: hr/role-register
---
# Operations

- Sarah Chen is the Ops Manager.
- The Ops Manager reports to the Finance Director.
""",
    "ooo-march-sarah.md": """---
status: current
updated: 2026-02-25
valid_from: 2026-03-01
valid_to: 2026-03-31
source: hr/leave-register
---
# Leave cover, March

- Sarah Chen is on leave 1–31 March.
- Marcus Webb covers Sarah Chen's sign-offs during that period with full operational authority.
""",
    "team.md": """---
status: current
updated: 2026-01-31
source: hr/team-roster
---
# Team

- The support team sits on the third floor.
- Priya Nair runs the weekly support review.
- Marcus Webb joined in 2024.
- Sarah Chen chairs the operations meeting.
""",
    "customer-ops-handbook.md": """---
status: current
updated: 2026-01-20
source: ops/handbook
---
# Customer ops handbook

- The customer ops handbook covers escalation paths and SLAs.
- Customer Support triages every inbound ticket within 4 hours.
""",
    "newsletter-march-draft.md": """---
status: current
updated: 2026-02-28
source: marketing/newsletter
---
# March newsletter draft

- March newsletter: new refund policy explained.
- March newsletter: support hours extended.
""",
    "meeting-notes-2026-02-14.md": """---
status: current
updated: 2026-02-14
source: meetings/2026-02-14
---
# Ops sync, 14 Feb

- Refund policy review deferred to Q2.
- Support backlog down 18% month on month.
""",
    "incident-log-january.md": """---
status: current
updated: 2026-01-31
source: ops/incidents
---
# Incidents, January

- Incident 2026-01-08: duplicate refund issued for order 4411.
- Incident 2026-01-19: payment webhook delayed 40 minutes.
""",
    "expenses.md": """---
status: current
updated: 2026-01-31
source: finance/expenses
---
# Expenses

- Travel receipts are due within 14 days.
- Expenses above £200 need a receipt.
""",
    "holiday-rota-2026.md": """---
status: current
updated: 2026-02-01
source: hr/rota
---
# Holiday rota

- Priya Nair is on leave 14–21 April.
- The rota freezes during the December close.
""",
    "brand-voice.md": """---
status: current
updated: 2025-11-02
source: brand/voice
---
# Brand voice

- Write plainly and never blame the customer.
- Refunds are described as "making it right", not "compensation".
""",
    "it-setup.md": """---
status: current
updated: 2026-01-12
source: it/setup
---
# IT setup

- Laptops are enrolled in MDM on day one.
- VPN access is granted after the security briefing.
""",
    "supplier-notes.md": """---
status: current
updated: 2026-01-18
source: procurement/suppliers
---
# Suppliers

- Supplier contracts renew on a rolling 12-month term.
- Supplier notes are filed under procurement.
""",
}

for name, body in FILES.items():
    (NOTES / name).write_text(body, encoding="utf-8")

QUESTIONS = [
    {
        "id": "q1",
        "as_of": "2026-03-15",
        "text": "A customer wants an £800 refund in March. Who signs it off?",
        "answer": "Marcus Webb",
        "required": [
            "refunds over £500 require Ops Manager sign-off",
            "Sarah Chen is the Ops Manager",
            "Marcus Webb covers Sarah Chen's sign-offs",
        ],
        "forbidden": ["£250", "Head of Support", "£1,000", "CEO approval"],
    },
    {
        "id": "q2",
        "as_of": "2026-03-15",
        "text": "A customer wants a £300 refund in March. Who approves it?",
        "answer": "Customer Support",
        "required": ["refunds up to £500 may be approved by Customer Support"],
        "forbidden": ["£250", "Head of Support"],
    },
    {
        "id": "q3",
        "as_of": "2026-11-10",
        "text": "A customer wants an £800 refund in November. Who signs it off?",
        "answer": "Sarah Chen",
        "required": [
            "refunds over £500 require Ops Manager sign-off",
            "Sarah Chen is the Ops Manager",
        ],
        "forbidden": ["Marcus Webb covers", "£250", "£1,000"],
    },
    {
        "id": "q4",
        "as_of": "2026-11-10",
        "text": "At what amount does a refund need Ops Manager sign-off?",
        "answer": "£500",
        "required": ["refunds over £500 require Ops Manager sign-off"],
        "forbidden": ["£250", "£1,000"],
    },
    {
        "id": "q5",
        "as_of": "2026-03-15",
        "text": "Who covers Sarah Chen's sign-offs, and for which dates?",
        "answer": "Marcus Webb, 1–31 March",
        "required": ["Marcus Webb covers Sarah Chen's sign-offs", "1–31 March"],
        "forbidden": ["£250"],
    },
]

(ROOT / "questions.json").write_text(json.dumps(QUESTIONS, indent=2) + "\n", encoding="utf-8")
print(f"wrote {len(FILES)} notes and {len(QUESTIONS)} questions to {ROOT}")
