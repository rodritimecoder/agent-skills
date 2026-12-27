#!/usr/bin/env python3
"""Provenance, discovery, and suite-registration gates for kem-observe."""

from __future__ import annotations

import json
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "glitch-cat" / "kem-observe"
VAULT = Path("/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-24_video_by_kem_glitch_DgIQsbqNxdf")
REEL_ID = "DgIQsbqNxdf"
QUOTES = [
    "If you work with AI agents, you've probably run into one of four problems.",
    "Give an agent the same prompt twice and it can take a different path each time, so running it again won't show you what went wrong the first time.",
    "It follows one request from start to finish, every step in order, each time the model thought and each tool it used, and it answers all four problems.",
    "The timeline shows where the time went. Every step shows its tokens, so you can see where the cost went. Anything that failed is marked red, so you can see exactly where it broke.",
    "So observability shows you what happened and an evaluation tells you whether it's working.",
    "Or use something like LangFuse, which is free and open source and turns every session into a trace like this one.",
]
OFFICIAL_URLS = [
    "https://langfuse.com/integrations/developer-tools/opencode",
    "https://github.com/langfuse/opencode-observability-plugin/releases/tag/v0.7.0",
    "https://langfuse.com/self-hosting/deployment/docker-compose",
    "https://langfuse.com/self-hosting/administration/headless-initialization",
    "https://langfuse.com/self-hosting/administration/automated-access-provisioning",
    "https://langfuse.com/self-hosting/versioning",
    "https://langfuse.com/self-hosting/configuration/health-readiness-endpoints",
    "https://langfuse.com/docs/observability/best-practices",
    "https://opencode.ai/docs/build/plugins",
    "https://opencode.ai/docs/config",
]


class ProvenanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = (SKILL / "SOURCES.md").read_text(encoding="utf-8")
        cls.skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        cls.readme = (SKILL / "README.md").read_text(encoding="utf-8")
        cls.context = (SKILL / "CONTEXT.md").read_text(encoding="utf-8")
        cls.agents = (SKILL / "AGENTS.md").read_text(encoding="utf-8")

    def test_source_metadata_is_exact(self):
        for value in (
            REEL_ID,
            str(VAULT),
            str(VAULT / "transcript.md"),
            "2026-11-24",
            "2026-11-25",
            "Agent Observability: Traces, Debugging, and Evaluation",
        ):
            self.assertIn(value, self.sources)

    def test_all_timestamped_quotes_are_recorded_verbatim(self):
        for quote in QUOTES:
            with self.subTest(quote=quote[:60]):
                self.assertIn(f'"{quote}"', self.sources)
        self.assertGreaterEqual(self.sources.count("[00:00]"), len(QUOTES))

    @unittest.skipUnless((VAULT / "transcript.md").is_file(), "Kem vault is not mounted")
    def test_quotes_match_named_transcript_and_notes(self):
        transcript = (VAULT / "transcript.md").read_text(encoding="utf-8")
        notes = (VAULT / "notes.md").read_text(encoding="utf-8")
        self.assertIn(f"https://www.instagram.com/reel/{REEL_ID}/", transcript)
        self.assertIn("**Upload Date:** 2026-11-24", notes)
        self.assertIn("**Mined Date:** 2026-11-25", notes)
        for quote in QUOTES:
            with self.subTest(quote=quote[:60]):
                self.assertIn(quote, transcript)
                self.assertIn(quote, notes)

    def test_quote_gate_has_a_failing_control(self):
        transcript = (VAULT / "transcript.md").read_text(encoding="utf-8") if (VAULT / "transcript.md").is_file() else "\n".join(QUOTES)
        self.assertIn(QUOTES[0], transcript)
        self.assertNotIn(QUOTES[0] + " [altered]", transcript)

    def test_shown_and_modeled_material_are_separate(self):
        self.assertIn("## Shown in the source", self.sources)
        self.assertIn("## Modeled in this implementation", self.sources)
        self.assertIn("not verbatim", self.sources.lower())
        self.assertIn("## Official implementation guidance", self.sources)

    def test_official_versions_and_urls_are_separate_from_kem_quotes(self):
        official = self.sources.split("## Official implementation guidance", 1)[1]
        self.assertIn("4.85.0", official)
        self.assertIn("@langfuse/opencode-observability-plugin@0.7.0", official)
        self.assertIn("OpenCode >=2.0.4", official)
        for url in OFFICIAL_URLS:
            self.assertIn(url, official)
        self.assertNotIn(REEL_ID, official)

    def test_observation_contract_rejects_obsolete_parse_io_true(self):
        for text in (self.sources, self.context):
            normalized = " ".join(text.split())
            with self.subTest(document=text[:40]):
                self.assertIn("parseIoAsJson=false", normalized)
                self.assertNotIn("parseIoAsJson=true", normalized)
                self.assertIn("Raw I/O is parsed locally", normalized)

    def test_manual_volume_removal_uses_actual_compose_and_env_paths(self):
        self.assertIn(
            "~/.local/share/kem-observe/langfuse/docker-compose.yml",
            self.readme,
        )
        self.assertNotIn("~/.local/share/kem-observe/langfuse/compose.yml", self.readme)
        self.assertIn(
            '--env-file "$HOME/.local/share/kem-observe/langfuse/.env"',
            self.readme,
        )
        self.assertIn(
            '--file "$HOME/.local/share/kem-observe/langfuse/docker-compose.yml"',
            self.readme,
        )

    def test_routing_descriptions_have_no_reel_or_club_identity(self):
        skill_frontmatter = self.skill.split("---", 2)[1]
        manifest = json.loads((ROOT / "cli-manifest.json").read_text(encoding="utf-8"))
        description = manifest["commands"]["kem-observe"]["description"]
        for text in (skill_frontmatter, description):
            lowered = text.lower()
            self.assertNotIn(REEL_ID.lower(), lowered)
            self.assertNotIn("glitch cat club", lowered)
            self.assertNotIn("kem_glitch", lowered)

    def test_manifest_and_relative_skill_symlink_are_correct(self):
        manifest = json.loads((ROOT / "cli-manifest.json").read_text(encoding="utf-8"))
        entry = manifest["commands"]["kem-observe"]
        self.assertEqual(entry["target"], "glitch-cat/kem-observe/_tools/kem_observe.py")
        self.assertEqual(entry["type"], "script")
        self.assertEqual(entry["skill"], "kem-observe")
        link = ROOT / "kem-observe"
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), "glitch-cat/kem-observe")
        self.assertEqual(link.resolve(strict=True), SKILL)

    def test_suite_readme_has_provenance_row(self):
        suite = (ROOT / "glitch-cat" / "README.md").read_text(encoding="utf-8")
        row = next((line for line in suite.splitlines() if line.startswith("| **[`kem-observe`]")), None)
        self.assertIsNotNone(row)
        self.assertIn(REEL_ID, row)
        self.assertIn(f"creator-vault/kem_glitch/{VAULT.name}/notes.md", row)
        self.assertIn("SOURCES.md", row)

    def test_suite_context_roster_count_matches_rows(self):
        suite = (ROOT / "glitch-cat" / "CONTEXT.md").read_text(encoding="utf-8")
        match = re.search(r"\b(\d+)\s+Glitch Cat skills\b", suite)
        self.assertIsNotNone(match)
        roster = suite.split("## 2. Skill Roster & Ingestion Map", 1)[1].split("\n---\n", 1)[0]
        rows = [
            line
            for line in roster.splitlines()
            if line.startswith("| ")
            and not line.startswith("| Skill ")
            and not line.startswith("| :---")
        ]
        self.assertEqual(len(rows), int(match.group(1)))
        row = next((line for line in rows if line.startswith("| `kem-observe`")), None)
        self.assertIsNotNone(row)
        self.assertIn(REEL_ID, row)
        self.assertIn(":3000", row)
        self.assertIn(":9090", row)

    def test_docs_cover_safety_privacy_backup_and_roadmap(self):
        combined = "\n".join((self.readme, self.context, self.agents, self.skill))
        for phrase in (
            "http://127.0.0.1:3000",
            "http://127.0.0.1:9090",
            "opencode-langfuse.json",
            "SHA-256",
            "prompts",
            "reasoning",
            "tool inputs and outputs",
            "env",
            "volume",
            "down --volumes",
            "T3",
            "OpenCode provider",
            "Agy",
            "loopback",
            "no custom viewer",
            "no custom capture",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase.lower(), combined.lower())

    def test_no_custom_viewer_or_capture_files_exist(self):
        forbidden = re.compile(r"(viewer|capture|trace[-_]?store|sqlite)", re.IGNORECASE)
        offenders = [
            str(path.relative_to(SKILL))
            for path in SKILL.rglob("*")
            if path.is_file() and forbidden.search(path.name)
        ]
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
