"""Every kem-mode principle must be reachable from references/routing.md,
traceable to a sourced row in SOURCES.md, and SKILL.md must stay within its
activation byte budget.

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
README_MD = KEM_MODE / "README.md"
ROUTING_MD = KEM_MODE / "references" / "routing.md"
PRINCIPLES = KEM_MODE / "principles"
SOURCES = KEM_MODE / "SOURCES.md"

KEM_MODE_SKILL_MAX_BYTES = 9500
KEM_MODE_PRINCIPLE_BASELINE = 36
TOKEN_RE = re.compile(r"`([^`]+)`")
SLUG_CELL_RE = re.compile(r"^`([^`]+)`$")
KEM_QUOTE_RE = re.compile(r"^\*\*Kem:\*\*\s*\*?\"", re.MULTILINE)
REEL_RE = re.compile(r"^D[A-Za-z0-9_-]{8,}$|^\*unidentified\*$")
PROSE_PRINCIPLES_RE = re.compile(r"(\d+) (?:steering )?principles")
PROSE_ROUTES_RE = re.compile(r"(\d+)/(\d+) routes")
PROSE_COVERAGE_RE = re.compile(r"all (\d+) have")
PROSE_MATRIX_ROWS_RE = re.compile(r"(\d+)-row")
TABLE_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")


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


def load_source_reels(markdown: str) -> dict[str, str]:
    """Map principle slug -> reel id from the first SOURCES.md row naming it.

    Only the `| `slug` | title | `reel` | time | entry |` shape counts: the reel
    cell must be a shortcode or the recorded `*unidentified*` exception, so a
    sub-table row (whose third cell is a timestamp) cannot satisfy provenance.
    """
    reels: dict[str, str] = {}
    for line in markdown.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        match = SLUG_CELL_RE.match(cells[0])
        if not match or not REEL_RE.match(cells[2].strip("` ").strip()):
            continue
        reels.setdefault(match.group(1), cells[2].strip("` ").strip())
    return reels


def principles_without_provenance(markdown: str) -> list[str]:
    reels = load_source_reels(markdown)
    return sorted(slug for slug in load_principle_slugs() if not reels.get(slug))


def principle_files_without_kem_quote() -> list[str]:
    return sorted(
        path.stem
        for path in PRINCIPLES.glob("*.md")
        if path.name != "INDEX.md"
        and not KEM_QUOTE_RE.search(path.read_text(encoding="utf-8"))
    )


def principle_heading_drift() -> list[str]:
    """Principle files whose H1 omits a word of their slug."""
    drifted = []
    for path in sorted(PRINCIPLES.glob("*.md")):
        if path.name == "INDEX.md":
            continue
        heading = next(
            (line[2:] for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("# ")),
            "",
        )
        squashed = "".join(ch for ch in heading.lower() if ch.isalnum())
        if any(part not in squashed for part in path.stem.split("-")):
            drifted.append(path.stem)
    return drifted


def exceeds_byte_budget(content: bytes, limit: int = KEM_MODE_SKILL_MAX_BYTES) -> bool:
    return len(content) > limit


def live_principle_count() -> int:
    """Principles on disk, INDEX.md excluded (it is a catalogue, not a principle)."""
    return len(load_principle_slugs())


def is_table_separator_row(line: str) -> bool:
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return bool(cells) and all(
        cell and TABLE_SEPARATOR_CELL_RE.match(cell) for cell in cells
    )


def count_routing_data_rows(markdown: str) -> int:
    """Data rows in the routing table, with its header and `| :--- |` row excluded."""
    table_lines = [line for line in markdown.splitlines() if line.lstrip().startswith("|")]
    if not table_lines:
        return 0
    return sum(1 for line in table_lines[1:] if not is_table_separator_row(line))


def markdown_section(markdown: str, heading: str) -> str:
    """Text from `heading` up to the next `## ` heading, both parsed by content."""
    lines = markdown.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == heading), None)
    if start is None:
        return ""
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    return "\n".join(lines[start:end])


def prose_count_violations(
    filename: str,
    text: str,
    principles: int,
    routing_rows: int,
    required: tuple[str, ...] = (),
) -> list[str]:
    """One failure line per stated count that disagrees with the live value on disk.

    Every match of every family is compared, so one stale number anywhere in the
    prose fails. A family named in `required` that matches nothing is itself a
    violation: deleting the sentence must not silently retire the check.
    """
    families = {
        "principles": (PROSE_PRINCIPLES_RE, principles),
        "routes": (PROSE_ROUTES_RE, principles),
        "coverage": (PROSE_COVERAGE_RE, principles),
        "matrix width": (PROSE_MATRIX_ROWS_RE, routing_rows),
    }
    violations: list[str] = []
    for family, (pattern, live) in families.items():
        matches = list(pattern.finditer(text))
        if not matches and family in required:
            violations.append(
                f"{filename}: no {family} count found; that phrase must stay in the prose"
            )
        for match in matches:
            stated = [int(group) for group in match.groups() if group is not None]
            if any(number != live for number in stated):
                violations.append(
                    f"{filename}: '{match.group(0)}' states "
                    f"{'/'.join(str(number) for number in stated)}, "
                    f"live {family} count on disk is {live}"
                )
    return violations


class RoutingCoverageTest(unittest.TestCase):
    """Enforce principle reachability, slug validity, and SKILL.md byte budget."""

    def test_every_principle_is_routed(self) -> None:
        self.assertTrue(ROUTING_MD.is_file(), f"missing {ROUTING_MD}")
        principles = load_principle_slugs()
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

    def test_principle_heading_matches_slug(self) -> None:
        drifted = principle_heading_drift()
        self.assertFalse(drifted, f"principle H1s that do not contain their slug's words: {drifted}")

    def test_routing_has_no_unknown_slugs(self) -> None:
        principles = load_principle_slugs()
        skills = load_sibling_skills()
        routed = parse_routed_tokens(ROUTING_MD.read_text(encoding="utf-8"))
        unknown = sorted(find_unknown(routed, principles, skills))
        self.assertFalse(
            unknown,
            f"unknown slugs in {ROUTING_MD.relative_to(ROOT)}: {unknown}",
        )

    def test_prose_counts_match_disk(self) -> None:
        principles = live_principle_count()
        routing_rows = count_routing_data_rows(ROUTING_MD.read_text(encoding="utf-8"))
        violations = prose_count_violations(
            SKILL_MD.name,
            SKILL_MD.read_text(encoding="utf-8"),
            principles=principles,
            routing_rows=routing_rows,
            required=("principles",),
        )
        violations += prose_count_violations(
            README_MD.name,
            README_MD.read_text(encoding="utf-8"),
            principles=principles,
            routing_rows=routing_rows,
            required=("principles", "routes", "coverage", "matrix width"),
        )
        self.assertFalse(
            violations,
            "stated prose counts disagree with disk:\n" + "\n".join(violations),
        )

    def test_readme_names_every_principle(self) -> None:
        section = markdown_section(
            README_MD.read_text(encoding="utf-8"), "## The principles"
        )
        self.assertTrue(section, "README.md must keep a `## The principles` section")
        named = {
            token
            for token in TOKEN_RE.findall(section)
            if re.fullmatch(r"[a-z][a-z0-9-]+", token)
        }
        principles = load_principle_slugs()
        missing = sorted(principles - named)
        extra = sorted(named - principles)
        self.assertFalse(
            missing or extra,
            f"{README_MD.name} `## The principles` must name exactly the "
            f"{len(principles)} principle files on disk; "
            f"missing={missing} extra={extra}",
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
            "### Catalogue",
        ):
            self.assertNotIn(forbidden, text, f"SKILL.md must not re-inline: {forbidden}")
        self.assertNotRegex(
            text,
            r"(?m)^### The \d+ principles$",
            "SKILL.md must not re-inline a principle catalogue heading",
        )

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

    def test_negative_control_prose_count_drift_is_detected(self) -> None:
        original = README_MD.read_text(encoding="utf-8")
        stated = PROSE_ROUTES_RE.search(original)
        if stated is None:
            self.fail("control needs a live 'N/N routes' in README.md to drift")
        number = int(stated.group(1))
        stale = number - 3
        mutated = original.replace(stated.group(0), f"{stale}/{stale} routes")
        self.assertNotEqual(
            original, mutated, "control needs a live 'N/N routes' in README.md to drift"
        )
        violations = prose_count_violations(
            README_MD.name,
            mutated,
            principles=live_principle_count(),
            routing_rows=count_routing_data_rows(ROUTING_MD.read_text(encoding="utf-8")),
            required=("principles", "routes", "coverage", "matrix width"),
        )
        self.assertTrue(
            any(f"{stale}/{stale} routes" in violation for violation in violations),
            f"drifted route count went unreported: {violations}",
        )

    def test_sources_row_count_matches_table(self) -> None:
        section = markdown_section(SOURCES.read_text(encoding="utf-8"), "## Talks mined")
        self.assertTrue(section, "SOURCES.md must keep a `## Talks mined` section")
        table_lines = [
            line for line in section.splitlines() if line.lstrip().startswith("|")
        ]
        self.assertGreaterEqual(len(table_lines), 2, "Talks-mined table is missing")
        data_rows = [
            line for line in table_lines[1:] if not is_table_separator_row(line)
        ]
        stated = re.search(r"\((\d+) rows", section)
        self.assertIsNotNone(
            stated,
            "SOURCES.md `## Talks mined` intro must state its row count as `(N rows, …)`",
        )
        self.assertEqual(
            int(stated.group(1)),
            len(data_rows),
            f"SOURCES.md states {stated.group(1)} rows but the Talks-mined table "
            f"has {len(data_rows)} data rows",
        )

    def test_every_principle_has_a_sourced_row(self) -> None:
        self.assertTrue(SOURCES.is_file(), f"missing {SOURCES}")
        missing = principles_without_provenance(SOURCES.read_text(encoding="utf-8"))
        self.assertFalse(
            missing,
            f"principles with no sourced row in {SOURCES.relative_to(ROOT)} "
            f"(add `| `slug` | reel title | `shortcode` | MM:SS | vault entry |`): {missing}",
        )

    def test_every_principle_carries_a_kem_quote(self) -> None:
        missing = principle_files_without_kem_quote()
        self.assertFalse(
            missing,
            f"principles with no `**Kem:** \"…\" — Reel [MM:SS]` line: {missing}",
        )

    def test_negative_control_dropped_source_row_is_detected(self) -> None:
        slug = "no-code-comments"
        original = SOURCES.read_text(encoding="utf-8")
        kept = [
            line
            for line in original.splitlines()
            if not line.strip().startswith(f"| `{slug}` |")
        ]
        self.assertNotEqual(
            len(kept), len(original.splitlines()), "control needs a live sourced row to drop"
        )
        self.assertIn(slug, principles_without_provenance("\n".join(kept)))

    def test_negative_control_unidentified_reel_is_not_a_shortcode(self) -> None:
        fake = "| `no-code-comments` | some sub-table | 01:53 | entry |"
        self.assertEqual(load_source_reels(fake), {})


if __name__ == "__main__":
    unittest.main()
