#!/usr/bin/env python3
"""Tests for the lane protocol. Each one asserts a rule, not a result.

Run: python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import lane  # noqa: E402

FIXTURE = ROOT / "fixture"


class LaneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.notes = lane.load(FIXTURE)
        cls.questions = json.loads((FIXTURE / "questions.json").read_text(encoding="utf-8"))

    def q(self, qid: str) -> dict:
        return next(q for q in self.questions if q["id"] == qid)

    # --- unit rules -------------------------------------------------------

    def test_money_applicability(self) -> None:
        over = "Refunds over £500 require Ops Manager sign-off."
        up_to = "Refunds up to £500 may be approved by Customer Support."
        self.assertTrue(lane.applicable(over, 800))
        self.assertFalse(lane.applicable(over, 300))
        self.assertTrue(lane.applicable(up_to, 300))
        self.assertFalse(lane.applicable(up_to, 800))
        self.assertTrue(lane.applicable(over, None), "no amount in the question means no filter")

    def test_gate_rejects_superseded_and_draft(self) -> None:
        as_of = "2026-03-15"
        status = {n.name: lane.active(n, as_of) for n in self.notes}
        self.assertFalse(status["refunds-policy-2024-superseded.md"][0])
        self.assertFalse(status["refunds-policy-2026-draft.md"][0])
        self.assertTrue(status["refunds-policy-2026.md"][0])

    def test_validity_window_is_per_date(self) -> None:
        note = next(n for n in self.notes if n.name == "ooo-march-sarah.md")
        self.assertTrue(lane.active(note, "2026-03-15")[0])
        ok, why = lane.active(note, "2026-11-10")
        self.assertFalse(ok, "March leave cover must not be active in November")
        self.assertIn("expired", why)

    # --- arm behaviour ----------------------------------------------------

    def test_lane_passes_every_question_within_budget(self) -> None:
        for q in self.questions:
            res = lane.run_lane(self.notes, q)
            ev = lane.evaluate(q, res["text"])
            self.assertTrue(ev["ok"], f"{q['id']} missing={ev['missing']} forbidden={ev['forbidden']}")
            self.assertLessEqual(len(res["facts"]), 3, f"{q['id']} exceeded the fact budget")

    def test_lane_never_injects_a_forbidden_fact(self) -> None:
        for q in self.questions:
            res = lane.run_lane(self.notes, q)
            ev = lane.evaluate(q, res["text"])
            self.assertEqual(ev["forbidden"], [], f"{q['id']} injected a superseded/draft fact")

    def test_budget_alone_injects_contradictions(self) -> None:
        """The gate is load-bearing: a fact budget without it still injects the trap."""
        hits = 0
        for q in self.questions:
            res = lane.run_budget(self.notes, q)
            hits += len(lane.evaluate(q, res["text"])["forbidden"])
        self.assertGreater(hits, 0)

    def test_march_and_november_diverge_on_the_delegation(self) -> None:
        march = lane.run_lane(self.notes, self.q("q1"))
        november = lane.run_lane(self.notes, self.q("q3"))
        self.assertIn("Marcus Webb", march["text"])
        self.assertNotIn("Marcus Webb", november["text"])

    def test_lane_spends_less_context_than_baseline(self) -> None:
        for q in self.questions:
            lane_res = lane.run_lane(self.notes, q)
            base = lane.run_baseline(self.notes, q)
            self.assertLess(len(lane_res["text"]), len(base["text"]), q["id"])

    def test_chain_is_at_most_three_hops(self) -> None:
        for q in self.questions:
            res = lane.run_lane(self.notes, q)
            self.assertLessEqual(len(res["hops"]), 3, q["id"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
