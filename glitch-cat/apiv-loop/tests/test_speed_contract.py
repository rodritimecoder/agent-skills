import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from apiv_plan import parse_plan, validate_dag


def read(rel: str) -> str:
    return (SKILL / rel).read_text(encoding="utf-8")


LOADED_DOCS = (
    "SKILL.md",
    "references/align-and-plan.md",
    "references/run-and-verify.md",
    "references/ambition.md",
    "references/chunking.md",
    "assets/plan-template.md",
)


class LoopContract(unittest.TestCase):
    def test_skill_fits_jit_loader_budget(self) -> None:
        size = len(read("SKILL.md").strip())
        self.assertLessEqual(size, 10000, f"SKILL.md {size} chars exceeds JIT loader budget")

    def test_one_loop_with_direct_exit_and_escalation_knobs(self) -> None:
        skill = read("SKILL.md")
        for token in ("Direct (no APIV)", "one session", "fresh lead", "Enumeration", "Parallelism"):
            self.assertIn(token, skill)
        for rel in ("SKILL.md", "references/align-and-plan.md", "references/run-and-verify.md", "assets/plan-template.md"):
            text = read(rel)
            for retired in ("APIV Lite", "Standard APIV", "Extended APIV"):
                self.assertNotIn(retired, text, f"retired route name {retired!r} in {rel}")

    def test_observability_and_host_adapter_mechanics_stay_out_of_loop_docs(self) -> None:
        for rel in LOADED_DOCS:
            text = read(rel)
            for leaked in ("stacked-base", "kem-observe", "Langfuse", "trace-evaluate"):
                self.assertNotIn(leaked, text, f"{leaked!r} leaked into {rel}")
        rv = read("references/run-and-verify.md")
        self.assertIn("../kem-mode/harnesses/", rv)

    def test_template_parses_as_engine_plan_and_placeholder_check_fails_closed(self) -> None:
        template = read("assets/plan-template.md")
        plan = parse_plan(template)
        self.assertEqual(plan.slug, "<slug>")
        self.assertEqual([cp.num for cp in plan.checkpoints], [1])
        self.assertEqual(plan.checkpoints[0].tasks[0].id, "1.1")
        report = validate_dag(plan)
        self.assertFalse(report["valid"])
        self.assertTrue(any("missing backticked Check" in e for e in report["errors"]))

    def test_core_invariants_survive(self) -> None:
        skill = read("SKILL.md")
        for rule in ("Verified-by:", "3 rounds", "risk-weighted", "one-line breaking mutations", "real-entry smoke"):
            self.assertIn(rule, skill)
        rv = read("references/run-and-verify.md")
        for rule in ("timeout -k", "full log", "3 rounds", "Verified-by:", "byte-identical"):
            self.assertIn(rule, rv)

    def test_parallel_only_ceremony_is_conditional(self) -> None:
        skill = read("SKILL.md")
        self.assertIn("Reviewer | none", skill)
        self.assertIn("never for `<~200-line`", skill)
        self.assertIn("fresh-context plan review", skill)
        self.assertIn("seeded-defect", read("references/align-and-plan.md"))

    def test_engine_validation_commands_documented(self) -> None:
        skill = read("SKILL.md")
        self.assertIn("scripts/apiv_engine.py", skill)
        for subcmd in ("dag", "chunk", "pack", "verify", "run"):
            self.assertIn(subcmd, skill)
            self.assertIn(subcmd, read("references/run-and-verify.md"))
        self.assertFalse((SKILL / "scripts" / "apiv_persist.py").exists())

    def test_sources_records_simplification(self) -> None:
        sources = read("SOURCES.md")
        self.assertIn("2026-12-15 simplification", sources)


if __name__ == "__main__":
    unittest.main()
