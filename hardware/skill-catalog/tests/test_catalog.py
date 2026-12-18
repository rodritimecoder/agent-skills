"""Tests for the static skill-catalog builder.

All filesystem writes stay inside a TemporaryDirectory. Exercises the minimal
frontmatter parser, directory exclusions, deterministic sort, one-home-per-name
dedupe, the 1024-char truncation bound, and JSONL output shape.
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build_catalog


def _skill(frontmatter: str) -> str:
    """Wrap a frontmatter body in the delimiters plus a minimal body."""
    return f"---\n{frontmatter}\n---\nbody\n"


def _skill_at(root: Path, rel_dir: str, content: str) -> None:
    d = root / rel_dir
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(content, encoding="utf-8")


class TestFrontmatterParser(unittest.TestCase):
    def test_folded_description(self):
        fields = build_catalog.parse_frontmatter([
            "name: alpha",
            "description: >",
            "  Use this when you need",
            "  to search the catalog.",
            "",
            "  Second paragraph here.",
        ])
        self.assertEqual(fields["name"], "alpha")
        self.assertEqual(
            fields["description"],
            "Use this when you need to search the catalog.\nSecond paragraph here.",
        )

    def test_literal_description_preserves_newlines(self):
        fields = build_catalog.parse_frontmatter([
            "name: beta",
            "description: |",
            "  Line one.",
            "  Line two.",
        ])
        self.assertEqual(fields["description"], "Line one.\nLine two.")

    def test_quoted_scalar_preserves_case_and_punctuation(self):
        fields = build_catalog.parse_frontmatter([
            "name: gamma",
            'description: "Keep Case & Punctuation!"',
        ])
        self.assertEqual(fields["description"], "Keep Case & Punctuation!")


class TestCatalogBuild(unittest.TestCase):
    def test_excludes_generated_and_hidden_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _skill_at(root, "real-skill", _skill("name: real-skill\ndescription: real\n"))
            _skill_at(root, "surface/shadow", _skill("name: shadow\ndescription: x\n"))
            _skill_at(root, ".apiv/wip", _skill("name: wip\ndescription: x\n"))
            _skill_at(root, "archived/old", _skill("name: old\ndescription: x\n"))
            _skill_at(root, "node_modules/pkg", _skill("name: pkg\ndescription: x\n"))
            _skill_at(root, ".venv/pkg", _skill("name: venvpkg\ndescription: x\n"))
            names = [e["name"] for e in build_catalog.build_catalog(root)]
            self.assertEqual(names, ["real-skill"])

    def test_stable_sort_by_name(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in ("zeta", "alpha", "mike"):
                _skill_at(root, f"sk-{name}", _skill(f"name: {name}\ndescription: {name} desc\n"))
            entries = build_catalog.build_catalog(root)
            self.assertEqual([e["name"] for e in entries], ["alpha", "mike", "zeta"])

    def test_one_home_per_name_dedupe(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _skill_at(root, "a/first", _skill("name: dup\ndescription: first home\n"))
            _skill_at(root, "b/second", _skill("name: dup\ndescription: second home\n"))
            entries = build_catalog.build_catalog(root)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["name"], "dup")

    def test_description_truncated_to_1024(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _skill_at(root, "long", _skill(f"name: long\ndescription: {'x' * 5000}\n"))
            entries = build_catalog.build_catalog(root)
            self.assertEqual(len(entries[0]["description"]), build_catalog.DESCRIPTION_LIMIT)
            self.assertLessEqual(len(entries[0]["description"]), 1024)

    def test_generated_file_is_valid_jsonl(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out = Path(td) / "out" / "skills.jsonl"
            _skill_at(root, "one", _skill("name: one\ndescription: first\n"))
            _skill_at(root, "two", _skill("name: two\ndescription: |\n  Multi.\n  Line.\n"))
            entries = build_catalog.build_catalog(root)
            build_catalog.write_catalog(entries, out)
            lines = out.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            for line in lines:
                obj = json.loads(line)
                self.assertEqual(set(obj.keys()), {"name", "description", "path"})
                self.assertTrue(obj["name"])
                self.assertTrue(obj["path"].endswith("SKILL.md"))

    def test_main_json_output(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out = Path(td) / "out" / "skills.jsonl"
            _skill_at(root, "one", _skill("name: one\ndescription: first\n"))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = build_catalog.main(
                    ["--skills-root", str(root), "--out", str(out), "--json"]
                )
            self.assertEqual(rc, 0)
            summary = json.loads(buf.getvalue().strip())
            self.assertEqual(summary["skills"], 1)
            self.assertEqual(summary["out"], str(out))
            self.assertEqual(summary["bytes"], out.stat().st_size)


if __name__ == "__main__":
    unittest.main()
