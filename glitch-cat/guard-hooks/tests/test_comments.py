"""Control probes for the guard-hooks added-comment gate (`check-comments`).

Run: python3 glitch-cat/guard-hooks/tests/test_comments.py -v
The blocked case is the gate; the allowed cases are negative controls —
a gate that rejects SPDX headers, tool directives or documented exports is
not a gate either. Every probe drives the compiled binary through a saved
patch (--diff), so no git index is touched.
"""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin" / "guard-hooks"


def run_patch(patch: str) -> int:
    """Write `patch` to a tempdir file and run `check-comments --diff`."""
    with tempfile.TemporaryDirectory() as tmp:
        diff_path = Path(tmp) / "sample.patch"
        diff_path.write_text(patch, encoding="utf-8")
        return subprocess.run(
            [str(BIN), "check-comments", "--diff", str(diff_path)],
            capture_output=True,
            text=True,
        ).returncode


def one_file_diff(added_lines: list[str], path: str = "src/app.ts") -> str:
    """Build a minimal unified diff that adds `added_lines` to a new file."""
    body = "".join(f"+{line}\n" for line in added_lines)
    return (
        f"diff --git a/{path} b/{path}\n"
        "new file mode 100644\n"
        "index 0000000..1111111\n"
        f"--- /dev/null\n"
        f"+++ b/{path}\n"
        f"@@ -0,0 +1,{len(added_lines)} @@\n"
        f"{body}"
    )


class CommentGate(unittest.TestCase):
    def test_narrative_comment_is_rejected(self):
        patch = one_file_diff(["// fixed the bug", "export const x = 1;"])
        self.assertEqual(run_patch(patch), 1, "gate failed to reject // fixed the bug")

    def test_spdx_header_is_allowed(self):
        patch = one_file_diff(["// SPDX-License-Identifier: MIT", "export const x = 1;"])
        self.assertEqual(run_patch(patch), 0, "gate wrongly rejected an SPDX header")

    def test_type_ignore_directive_is_allowed(self):
        patch = one_file_diff(["import os  # type: ignore"])
        self.assertEqual(run_patch(patch), 0, "gate wrongly rejected a type directive")

    def test_hash_type_directive_on_its_own_line_is_allowed(self):
        patch = one_file_diff(["# type: ignore", "value = 1"])
        self.assertEqual(run_patch(patch), 0, "gate wrongly rejected a # type: line")

    def test_doc_comment_above_export_is_allowed(self):
        patch = one_file_diff(["/// Returns the answer.", "export const x = 1;"])
        self.assertEqual(run_patch(patch), 0, "gate wrongly rejected a documented export")

    def test_doc_comment_without_public_sibling_is_rejected(self):
        patch = one_file_diff(["/// old note", "const x = 1;"])
        self.assertEqual(run_patch(patch), 1, "gate failed to reject a dangling doc comment")

    def test_deletion_only_diff_is_allowed(self):
        patch = (
            "diff --git a/src/app.ts b/src/app.ts\n"
            "index 1111111..2222222 100644\n"
            "--- a/src/app.ts\n"
            "+++ b/src/app.ts\n"
            "@@ -1,3 +1,1 @@\n"
            " const keep = true;\n"
            "-// this comment is being removed\n"
            "-const gone = 1;\n"
        )
        self.assertEqual(run_patch(patch), 0, "gate wrongly rejected a deletion-only diff")

    def test_markdown_heading_is_not_a_comment(self):
        patch = one_file_diff(["## Provenance", "Some prose."], path="notes.md")
        self.assertEqual(
            run_patch(patch), 0, "gate counted a markdown heading as a code comment"
        )

    def test_yaml_directive_is_not_a_comment(self):
        patch = one_file_diff(["# deploy target", "key: 1"], path="deploy.yml")
        self.assertEqual(
            run_patch(patch), 0, "gate counted a YAML line as a code comment"
        )

    def test_prose_only_diff_reports_zero_added_lines(self):
        patch = one_file_diff(["# Heading", "text"], path="README.md")
        with tempfile.TemporaryDirectory() as tmp:
            diff_path = Path(tmp) / "sample.patch"
            diff_path.write_text(patch, encoding="utf-8")
            out = subprocess.run(
                [str(BIN), "check-comments", "--diff", str(diff_path), "--json"],
                capture_output=True,
                text=True,
            )
        self.assertEqual(out.returncode, 0)
        report = json.loads(out.stdout)
        self.assertEqual(report["added_lines"], 0, "prose lines were counted as code")
        self.assertEqual(report["files_checked"], 0, "prose file was counted as judged")

    def test_dockerfile_is_still_gated(self):
        patch = one_file_diff(["# build stage", "FROM alpine"], path="Dockerfile")
        self.assertEqual(
            run_patch(patch), 1, "extension filter wrongly exempted a Dockerfile comment"
        )

    def test_empty_patch_is_allowed(self):
        self.assertEqual(run_patch(""), 0, "gate wrongly rejected an empty patch")


if __name__ == "__main__":
    unittest.main(verbosity=2)
