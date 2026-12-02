"""Every kem-mode principle must be reachable from references/routing.md,
and SKILL.md must stay within its activation byte budget.

Run: python3 glitch-cat/kem-mode/tests/test_routing_coverage.py -v
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GLITCH = ROOT / "glitch-cat"
KEM_MODE = GLITCH / "kem-mode"
SKILL_MD = KEM_MODE / "SKILL.md"
ROUTING_MD = KEM_MODE / "references" / "routing.md"
PRINCIPLES = KEM_MODE / "principles"

KEM_MODE_SKILL_MAX_BYTES = 9500
# Post-merge baseline (38 -> 29). Deliberate, not drift: lowering it needs a new decision.
KEM_MODE_PRINCIPLE_BASELINE = 29
TOKEN_RE = re.compile(r"`([^`]+)`")


def load_principle_slugs() -> set[str]:
    return {p.stem for p in PRINCIPLES.glob("*.md") if p.name != "INDEX.md"}


def load_sibling_skills() -> set[str]:
    # every sibling skill except kem-mode itself: a self-reference in the routing
    # table must not count as a route
    return {
        p.parent.name
        for p in GLITCH.glob("*/SKILL.md")
        if p.parent.name != "kem-mode"
    }


def parse_routed_tokens(markdown: str) -> set[str]:
    """Extract backticked tokens from the Load first / Then columns of the table."""
    table_lines = [line for line in markdown.splitlines() if line.lstrip().startswith("|")]
    if len(table_lines) < 3:
        return set()
    tokens: set[str] = set()
    for line in table_lines[2:]:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        for col in cells[1:3]:
            tokens.update(TOKEN_RE.findall(col))
    return tokens


def find_unrouted(principles: set[str], routed: set[str]) -> set[str]:
    return principles - routed


def find_unknown(routed: set[str], principles: set[str], skills: set[str]) -> set[str]:
    return routed - principles - skills


def exceeds_byte_budget(content: bytes, limit: int = KEM_MODE_SKILL_MAX_BYTES) -> bool:
    return len(content) > limit


class RoutingCoverageTest(unittest.TestCase):
    """Enforce principle reachability, slug validity, and SKILL.md byte budget."""

    def test_every_principle_is_routed(self) -> None:
        self.assertTrue(ROUTING_MD.is_file(), f"missing {ROUTING_MD}")
        principles = load_principle_slugs()
        # Intentional 38 -> 29 merge, final. Any further shrink still trips this guard.
        self.assertGreaterEqual(
            len(principles),
            KEM_MODE_PRINCIPLE_BASELINE,
            f"unexpected principle corpus shrink: expected the intentional post-merge "
            f"baseline of {KEM_MODE_PRINCIPLE_BASELINE} principle files, found "
            f"{len(principles)}. A principle vanished without a routing decision; if the "
            f"deletion is intentional, lower KEM_MODE_PRINCIPLE_BASELINE in the same change",
        )
        routed = parse_routed_tokens(ROUTING_MD.read_text(encoding="utf-8"))
        missing = sorted(find_unrouted(principles, routed))
        self.assertFalse(
            missing,
            f"principles missing from {ROUTING_MD.relative_to(ROOT)}: {missing}",
        )

    def test_routing_has_no_unknown_slugs(self) -> None:
        principles = load_principle_slugs()
        skills = load_sibling_skills()
        routed = parse_routed_tokens(ROUTING_MD.read_text(encoding="utf-8"))
        unknown = sorted(find_unknown(routed, principles, skills))
        self.assertFalse(
            unknown,
            f"unknown slugs in {ROUTING_MD.relative_to(ROOT)}: {unknown}",
        )

    def test_skill_md_fits_byte_budget(self) -> None:
        raw = SKILL_MD.read_bytes()
        self.assertFalse(
            exceeds_byte_budget(raw),
            f"{SKILL_MD.relative_to(ROOT)} is {len(raw)} bytes > {KEM_MODE_SKILL_MAX_BYTES} byte budget",
        )

    def test_skill_md_preserves_contract_and_router_pointers(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        for required in (
            "### The operating contract",
            "1. **Name the job and the actor.**",
            "2. **Tag the steps.**",
            "3. **Decide what good looks like.**",
            "4. **Fix the harness first.**",
            "5. **State the done-check.**",
            "6. **Cite the principle.**",
            "### Kem skills — trigger table",
            "### Principle routing & catalogue",
            'readResource("kem-mode", "references/routing.md")',
            'readResource("kem-mode", "principles/INDEX.md")',
            "### Non-negotiables",
        ):
            self.assertIn(required, text, f"SKILL.md missing required block: {required}")
        for forbidden in (
            "### Routing by task shape",
            "### The 29 principles",
            "### Catalogue",
        ):
            self.assertNotIn(forbidden, text, f"SKILL.md must not re-inline: {forbidden}")

    # --- in-memory negative controls against the real helpers -------------

    def test_negative_control_missing_route_fails(self) -> None:
        principles = load_principle_slugs()
        original = ROUTING_MD.read_text(encoding="utf-8")
        slug = "cite-what-you-claim"  # live, routed exactly once
        self.assertEqual(
            original.count(f"`{slug}`"),
            1,
            f"control needs a live slug routed exactly once in {ROUTING_MD.name}",
        )
        mutated = original.replace(f"`{slug}`", "")
        self.assertNotEqual(original, mutated, "control mutation was a no-op; slug is not routed")
        missing = find_unrouted(principles, parse_routed_tokens(mutated))
        self.assertEqual(missing, {slug})

    def test_negative_control_unknown_slug_fails(self) -> None:
        principles = load_principle_slugs()
        skills = load_sibling_skills()
        mutated = ROUTING_MD.read_text(encoding="utf-8").replace(
            "`code-decides`", "`code-desides`", 1
        )
        unknown = find_unknown(parse_routed_tokens(mutated), principles, skills)
        self.assertEqual(unknown, {"code-desides"})

    def test_negative_control_inlined_matrix_fails_budget(self) -> None:
        bloated = SKILL_MD.read_bytes() + ROUTING_MD.read_bytes()
        self.assertTrue(exceeds_byte_budget(bloated))


if __name__ == "__main__":
    unittest.main()
