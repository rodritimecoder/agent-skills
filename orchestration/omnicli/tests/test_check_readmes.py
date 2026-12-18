#!/usr/bin/env python3
"""Fixture tests for check_readmes.py — every mutation runs in a tmp tree."""

import getpass
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECKER = Path(__file__).resolve().parent / "check_readmes.py"
DOMAINS = ("academic", "engineering", "glitch-cat", "hardware", "multimodal", "orchestration")


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class TestCheckReadmes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for domain in DOMAINS:
            write(self.root / domain / "README.md", f"# {domain}\n\nDomain landing page.\n")
        self.skill = self.root / "academic" / "canvas-cli"
        write(
            self.skill / "SKILL.md",
            "---\nname: canvas-cli\ndescription: demo\n---\n# canvas-cli\n",
        )
        write(self.skill / "README.md", "# canvas-cli — demo skill\n\nSee [SKILL.md](./SKILL.md).\n")
        write(
            self.root / "academic" / "README.md",
            "# academic\n\n| Skill |\n| :--- |\n| **[`canvas-cli`](./canvas-cli)** | demo |\n",
        )

    def run_checker(self, *extra):
        return subprocess.run(
            [sys.executable, str(CHECKER), "--root", str(self.root), *extra],
            capture_output=True,
            text=True,
        )

    def test_clean_tree_passes(self):
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK readmes:", proc.stdout)
        self.assertIn("1 skills", proc.stdout)

    def test_missing_skill_readme_fails(self):
        (self.skill / "README.md").unlink()
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL missing-skill-readme academic/canvas-cli", proc.stdout)

    def test_missing_domain_table_row_fails(self):
        write(self.root / "academic" / "README.md", "# academic\n\nNo table.\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL missing-domain-table-row academic/canvas-cli", proc.stdout)

    def test_missing_domain_readme_fails(self):
        (self.root / "hardware" / "README.md").unlink()
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL missing-domain-readme hardware", proc.stdout)

    def test_broken_relative_link_fails(self):
        (self.skill / "README.md").write_text("# canvas-cli\n\nSee [nope](./does-not-exist.md).\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL broken-relative-link", proc.stdout)

    def test_absolute_link_target_fails(self):
        (self.skill / "README.md").write_text("# canvas-cli\n\nSee [x](/etc/hostname).\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL broken-relative-link", proc.stdout)

    def test_absolute_local_paths_fail(self):
        user = getpass.getuser()
        bad_lines = [
            f"Run it from /home/{user}/src/my-agent-skills/academic/canvas-cli.",
            f"Notes live in /run/media/{user}/AI/creator-vault now.",
            "CLI=~/.gemini/config/skills/canvas-cli/scripts/canvas_cli.py",
            "Skills are copied to ~/.pi/agent/skills.",
        ]
        for bad_line in bad_lines:
            with self.subTest(bad_line=bad_line):
                (self.skill / "README.md").write_text(f"# canvas-cli\n\n{bad_line}\n")
                proc = self.run_checker()
                self.assertEqual(proc.returncode, 1, proc.stdout)
                self.assertIn("FAIL absolute-local-path", proc.stdout)

    def test_missing_h1_fails(self):
        (self.skill / "README.md").write_text("canvas-cli landing, no heading\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL missing-h1", proc.stdout)

    def test_h1_too_long_fails(self):
        (self.skill / "README.md").write_text("# " + "x" * 200 + "\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL h1-too-long", proc.stdout)

    def test_depth4_skill_detected(self):
        deep = self.root / "glitch-cat" / "kem-pi" / "skills" / "guard-hooks-pi"
        write(deep / "SKILL.md", "---\nname: guard-hooks-pi\ndescription: demo\n---\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("missing-skill-readme glitch-cat/kem-pi/skills/guard-hooks-pi", proc.stdout)

    def test_nested_archived_readme_exempt(self):
        user = getpass.getuser()
        write(
            self.root / "launchers" / "archived" / "jpt-4b" / "README.md",
            f"# jpt-4b — archived\n\nOld path /home/{user}/somewhere.\n",
        )
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_symlinked_skill_not_double_counted(self):
        (self.root / "canvas-cli-link").symlink_to(self.skill, target_is_directory=True)
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("1 skills", proc.stdout)

    def test_respelled_derived_path_fails(self):
        (self.skill / "README.md").write_text(
            "# canvas-cli\n\nCopied to $HOME/.pi/agent/skills for Pi.\n"
        )
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL absolute-local-path", proc.stdout)

    def test_broken_reference_link_fails(self):
        (self.skill / "README.md").write_text(
            "# canvas-cli\n\nSee [the docs][docs].\n\n[docs]: ./missing.md\n"
        )
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL broken-relative-link", proc.stdout)

    def test_broken_html_link_fails(self):
        (self.skill / "README.md").write_text(
            '# canvas-cli\n\nSee <a href="./missing.html">x</a>.\n'
        )
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL broken-relative-link", proc.stdout)

    def test_empty_angle_target_fails(self):
        (self.skill / "README.md").write_text("# canvas-cli\n\nSee [x](<>).\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL broken-relative-link", proc.stdout)

    def test_empty_inline_target_fails(self):
        (self.skill / "README.md").write_text("# canvas-cli\n\nSee [x]().\n")
        proc = self.run_checker()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL broken-relative-link", proc.stdout)

    def test_observe_warns_and_exits_zero(self):
        (self.skill / "README.md").unlink()
        proc = self.run_checker("--observe")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("WARN missing-skill-readme", proc.stdout)
        self.assertIn("OBSERVE:", proc.stdout)


if __name__ == "__main__":
    unittest.main()
