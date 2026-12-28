#!/usr/bin/env python3
"""Fixture tests for scripts/audit.py — mutations run in tmp trees."""

from __future__ import annotations

import getpass
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AUDIT = Path(__file__).resolve().parents[1] / "scripts" / "audit.py"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def build_clean_repo(root: Path) -> None:
    write(root / "AGENTS.md", "\n".join([
        "# Demo",
        "",
        "## Where Things Live",
        "",
        "| Path | Purpose |",
        "|---|---|",
        "| `src/` | code |",
        "| `CONTEXT.md` | schema contract |",
        "",
        "## Route by Task",
        "",
        "| Docs drift | Run `./readme-check` |",
        "",
    ]))
    write(root / "GEMINI.md", "@AGENTS.md\n")
    write(root / "README.md", "# Demo\n\nFront door. See [agents](./AGENTS.md).\n")
    write(root / "CONTEXT.md", "# Demo Operational Contract\n\nSchema here.\n")
    write(root / "readme-check.json", json.dumps({"scan_files": ["README.md"]}))
    write(root / ".gitignore", ".apiv/\n")
    write(root / "src" / "main.py", "print('hi')\n")


class AuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        build_clean_repo(self.root)

    def run_audit(self, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(AUDIT), str(self.root), *extra],
            capture_output=True, text=True,
        )

    def findings(self, *extra: str):
        proc = self.run_audit("--json", *extra)
        return proc.returncode, {(f["check"], f["severity"]) for f in json.loads(proc.stdout)["findings"]}

    def test_clean_repo_passes(self) -> None:
        proc = self.run_audit()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK", proc.stdout)

    def test_ghost_router_path_is_error(self) -> None:
        agents = self.root / "AGENTS.md"
        agents.write_text(
            agents.read_text(encoding="utf-8").replace(
                "| `src/` | code |",
                "| `ghost_shelf/` | removed |\n| `src/` | code |",
            ),
            encoding="utf-8",
        )
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertIn(("router-path", "error"), found)

    def test_pointer_copy_is_error(self) -> None:
        write(self.root / "CLAUDE.md", "# Copy\n\n" + ("filler line of duplicated routing prose\n" * 20))
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertIn(("pointer-copy", "error"), found)

    def test_abs_path_is_error(self) -> None:
        user = getpass.getuser()
        write(self.root / "README.md", f"# Demo\n\nClone from /home/{user}/demo to start.\n")
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertIn(("abs-path", "error"), found)

    def test_abs_path_opt_out_is_respected(self) -> None:
        user = getpass.getuser()
        write(self.root / "README.md", f"# Demo\n\nRooted at /run/media/{user}/AI/demo.\n")
        write(self.root / "readme-check.json", json.dumps({
            "abs_patterns_mode": "replace", "abs_path_patterns": [],
        }))
        code, found = self.findings()
        self.assertEqual(code, 0)
        self.assertNotIn(("abs-path", "error"), found)

    def test_duplicate_owner_warns(self) -> None:
        write(self.root / "README.md", "# Demo\n\nREADME is the stable contract for this repo.\n")
        code, found = self.findings()
        self.assertEqual(code, 0)
        self.assertIn(("duplicate-owner", "warn"), found)

    def test_missing_router_is_error_and_observe_calms_it(self) -> None:
        (self.root / "AGENTS.md").unlink()
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertIn(("router-missing", "error"), found)
        proc = self.run_audit("--observe")
        self.assertEqual(proc.returncode, 0)

    def test_broken_readme_link_is_error(self) -> None:
        write(self.root / "README.md", "# Demo\n\nSee [gone](./nope.md).\n")
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertIn(("readme-link", "error"), found)

    def test_nested_readme_drift_caught_via_readme_gate(self) -> None:
        write(self.root / "sub" / "README.md", "# Sub\n\nSee [missing](./ghost.md).\n")
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertIn(("readme-gate", "error"), found)

    def test_omitted_active_skill_warns(self) -> None:
        write(self.root / "dom" / "alpha" / "SKILL.md", "---\nname: alpha\ndescription: a\n---\n")
        write(self.root / "dom" / "beta" / "SKILL.md", "---\nname: beta\ndescription: b\n---\n")
        write(self.root / "README.md", "# Demo\n\nIncludes `alpha`.\n")
        code, found = self.findings()
        self.assertEqual(code, 0)
        self.assertIn(("readme-skill-omitted", "warn"), found)

    def test_stale_readme_tree_entry_warns_and_clean_when_file_restored(self) -> None:
        write(
            self.root / "sub" / "README.md",
            "# Sub\n\n```\nsub/\n├── scripts/\n│   └── ghost.py\n```\n",
        )
        code, found = self.findings()
        self.assertEqual(code, 0)
        self.assertIn(("readme-tree-stale", "warn"), found)
        write(self.root / "sub" / "scripts" / "ghost.py", "print('hi')\n")
        code, found = self.findings()
        self.assertEqual(code, 0)
        self.assertNotIn(("readme-tree-stale", "warn"), found)

    def test_missing_hooks_warn_only_inside_git_repo(self) -> None:
        code, found = self.findings()
        self.assertEqual(code, 0)
        self.assertNotIn(("hook-pre-commit-missing", "warn"), found)
        (self.root / ".git" / "hooks").mkdir(parents=True)
        code, found = self.findings()
        self.assertEqual(code, 0)
        self.assertIn(("hook-pre-commit-missing", "warn"), found)
        self.assertIn(("hook-pre-push-missing", "warn"), found)
        write(self.root / ".git" / "hooks" / "pre-commit", "#!/usr/bin/env bash\n")
        write(self.root / ".git" / "hooks" / "pre-push", "#!/usr/bin/env bash\n")
        code, found = self.findings()
        self.assertEqual(code, 0)
        self.assertNotIn(("hook-pre-commit-missing", "warn"), found)
        self.assertNotIn(("hook-pre-push-missing", "warn"), found)

    def test_satellite_bundle_broken_readme_and_dangling_surface_caught(self) -> None:
        with tempfile.TemporaryDirectory() as btmp:
            broot = Path(btmp)
            write(broot / "README.md", "# Public\n\nSee [dead](glitch-cat/gone/SKILL.md).\n")
            (broot / "surface").mkdir()
            (broot / "surface" / "ghost").symlink_to("../glitch-cat/ghost")
            write(
                self.root / "skills-bundles.json",
                json.dumps({"pub": {"repo_path": str(broot), "skills": "all-active"}}),
            )
            code, found = self.findings()
            self.assertEqual(code, 1)
            self.assertIn(("bundle-readme-link", "error"), found)
            self.assertIn(("bundle-surface-dangling", "error"), found)

    def test_profile_ignore_suppresses_only_named_checks(self) -> None:
        user = getpass.getuser()
        write(self.root / "README.md", f"# Demo\n\nClone from /home/{user}/demo. See [gone](./nope.md).\n")
        write(self.root / "repo-doctor.json", json.dumps({
            "ignore": [{"check": "abs-path", "reason": "machine-specific checkout"}],
        }))
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertNotIn(("abs-path", "error"), found)
        self.assertIn(("readme-link", "error"), found)

    def test_profile_ignore_three_tier_precedence(self) -> None:
        user = getpass.getuser()
        write(self.root / "README.md", f"# Demo\n\nClone from /home/{user}/demo. See [gone](./nope.md).\n")
        write(self.root / "CLAUDE.md", "copy\n" * 20)
        write(self.root / "repo-fixup.json", json.dumps({
            "ignore": [{"check": "abs-path", "reason": "legacy repo-fixup config"}],
        }))
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertNotIn(("abs-path", "error"), found)
        self.assertIn(("readme-link", "error"), found)
        self.assertIn(("pointer-copy", "error"), found)

        write(self.root / "kem-icm.json", json.dumps({
            "ignore": [{"check": "readme-link", "reason": "legacy kem-icm config"}],
        }))
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertIn(("abs-path", "error"), found)
        self.assertNotIn(("readme-link", "error"), found)
        self.assertIn(("pointer-copy", "error"), found)

        write(self.root / "repo-doctor.json", json.dumps({
            "ignore": [{"check": "pointer-copy", "reason": "preferred repo-doctor config"}],
        }))
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertIn(("abs-path", "error"), found)
        self.assertIn(("readme-link", "error"), found)
        self.assertNotIn(("pointer-copy", "error"), found)

    def test_profile_ignore_requires_a_reason(self) -> None:
        user = getpass.getuser()
        write(self.root / "README.md", f"# Demo\n\nClone from /home/{user}/demo.\n")
        write(self.root / "repo-doctor.json", json.dumps({
            "ignore": [{"check": "abs-path"}],
        }))
        code, found = self.findings()
        self.assertEqual(code, 1)
        self.assertIn(("abs-path", "error"), found)


if __name__ == "__main__":
    unittest.main()
