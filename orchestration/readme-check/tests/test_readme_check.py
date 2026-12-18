#!/usr/bin/env python3
"""Fixture tests for the generic readme checker — mutations run in tmp trees."""

import getpass
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECKER = Path(__file__).resolve().parent.parent / "readme_check.py"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class PlainProfile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = write(
            self.root / "readme-check.json",
            json.dumps(
                {
                    "scan_files": ["README.md", "INDEX.md"],
                    "require_root_readme": True,
                }
            ),
        )
        write(self.root / "README.md", "# demo\n\nSee [index](./INDEX.md).\n")
        write(self.root / "INDEX.md", "# index\n\nEntry.\n")

    def run_checker(self, *extra):
        return subprocess.run(
            [sys.executable, str(CHECKER), "--config", str(self.config), *extra],
            capture_output=True,
            text=True,
        )

    def test_clean_plain_tree_passes(self):
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK readmes:", proc.stdout)

    def test_missing_root_readme_fails(self):
        (self.root / "README.md").unlink()
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL missing-root-readme", proc.stdout)

    def test_user_absolute_path_fails(self):
        user = getpass.getuser()
        write(self.root / "README.md", f"# demo\n\nRun from /home/{user}/demo.\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("FAIL absolute-local-path", proc.stdout)

    def test_broken_link_in_extra_scan_file_fails(self):
        write(self.root / "INDEX.md", "# index\n\nSee [x](./missing.md).\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL broken-relative-link INDEX.md", proc.stdout)

    def test_json_mode_reports_findings(self):
        write(self.root / "README.md", "# demo\n\nSee [x](./missing.md).\n")
        proc = self.run_checker("--json")
        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["findings"][0]["code"], "broken-relative-link")


class SkillsProfile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = write(
            self.root / "readme-check.json",
            json.dumps(
                {
                    "require_root_readme": True,
                    "skills": {
                        "enabled": True,
                        "domains": ["tools"],
                        "domain_table_mode": "two_way",
                        "require_marker_link": True,
                        "root_domain_mention": True,
                        "non_skill_row_allowlist": ["notes"],
                    },
                }
            ),
        )
        write(
            self.root / "README.md",
            "# demo\n\nThe `tools/` domain holds the skills.\n",
        )
        write(
            self.root / "tools" / "README.md",
            "# tools\n\n| Skill |\n| :--- |\n"
            "| **[`widget`](./widget/)** | demo |\n"
            "| [`notes`](./notes/) | not a skill |\n",
        )
        self.skill = self.root / "tools" / "widget"
        write(self.skill / "SKILL.md", "---\nname: widget\ndescription: demo\n---\n")
        write(self.skill / "README.md", "# widget — demo\n\nSee [SKILL.md](./SKILL.md).\n")
        write(self.root / "tools" / "notes" / "GUIDE.md", "# notes\n")

    def run_checker(self, *extra):
        return subprocess.run(
            [sys.executable, str(CHECKER), "--config", str(self.config), *extra],
            capture_output=True,
            text=True,
        )

    def test_clean_skills_tree_passes(self):
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("1 skills", proc.stdout)

    def test_missing_marker_link_fails(self):
        write(self.skill / "README.md", "# widget — demo\n\nNo link to the contract.\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL skill-readme-missing-marker-link", proc.stdout)

    def test_stale_domain_row_fails(self):
        write(
            self.root / "tools" / "README.md",
            "# tools\n\n| **[`widget`](./widget/)** | demo |\n| [`notes`](./notes/) | x |\n| [`ghost`](./ghost/) | y |\n",
        )
        write(self.root / "tools" / "ghost" / "GUIDE.md", "# ghost\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("FAIL stale-domain-table-row", proc.stdout)
        self.assertNotIn("./notes exists", proc.stdout)

    def test_missing_root_domain_mention_fails(self):
        write(self.root / "README.md", "# demo\n\nNothing about domains.\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL missing-root-domain-mention", proc.stdout)

    def test_observe_warns_and_exits_zero(self):
        (self.skill / "README.md").unlink()
        proc = self.run_checker("--observe")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("WARN missing-skill-readme", proc.stdout)


if __name__ == "__main__":
    unittest.main()
