"""Control probes for the guard-hooks added-comment gate (`check-comments`).

Run: python3 glitch-cat/guard-hooks/tests/test_comments.py -v
The blocked case is the gate; the allowed cases are negative controls —
a gate that rejects SPDX headers, tool directives or documented exports is
not a gate either. Every probe drives the compiled binary through a saved
patch (--diff), so no git index is touched.
"""

import json
import os
import shutil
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


def one_file_diff(
    added_lines: list[str],
    path: str = "src/app.ts",
    context_before: list[str] | None = None,
    context_after: list[str] | None = None,
) -> str:
    """Build a minimal unified diff that adds `added_lines` to `path`.

    `context_before` / `context_after` emit unchanged (Context) lines around
    the added block; the hunk header then counts both streams. With no context
    the diff keeps the new-file shape every existing probe expects.
    """
    before = list(context_before or [])
    after = list(context_after or [])
    body = "".join(f" {line}\n" for line in before)
    body += "".join(f"+{line}\n" for line in added_lines)
    body += "".join(f" {line}\n" for line in after)

    if not before and not after:
        header = (
            f"diff --git a/{path} b/{path}\n"
            "new file mode 100644\n"
            "index 0000000..1111111\n"
            "--- /dev/null\n"
            f"+++ b/{path}\n"
            f"@@ -0,0 +1,{len(added_lines)} @@\n"
        )
    else:
        old_count = len(before) + len(after)
        new_count = old_count + len(added_lines)
        header = (
            f"diff --git a/{path} b/{path}\n"
            "index 1111111..2222222 100644\n"
            f"--- a/{path}\n"
            f"+++ b/{path}\n"
            f"@@ -1,{old_count} +1,{new_count} @@\n"
        )

    return header + body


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

    def test_python_keyword_only_marker_is_allowed(self):
        patch = one_file_diff(
            ["def f(", "    *,", "    a: int,", "):"], path="src/app.py"
        )
        self.assertEqual(run_patch(patch), 0, "gate rejected a bare *, marker")

    def test_python_star_args_are_allowed(self):
        patch = one_file_diff(
            ["def f(", "    *args: int,", "):"], path="src/app.py"
        )
        self.assertEqual(run_patch(patch), 0, "gate rejected a *args parameter")

    def test_star_arithmetic_continuation_is_allowed(self):
        patch = one_file_diff(["total = (a", "* b)"], path="src/app.py")
        self.assertEqual(
            run_patch(patch), 0, "gate rejected a line beginning with * as code"
        )

    def test_block_comment_narrative_is_rejected(self):
        patch = one_file_diff(["/* narrative */"], path="src/app.ts")
        self.assertEqual(run_patch(patch), 1, "gate failed to reject /* narrative */")

    def test_star_continuation_inside_block_is_rejected(self):
        patch = one_file_diff(
            ["/* narrative", " * continuation", " */"], path="src/app.ts"
        )
        self.assertEqual(
            run_patch(patch), 1, "gate failed to reject a * line inside a block"
        )

    def test_narrative_doc_block_without_public_sibling_is_rejected(self):
        patch = one_file_diff(
            ["/**", " * Narrative prose.", " */", "const x = 1;"], path="src/app.ts"
        )
        self.assertEqual(
            run_patch(patch), 1, "gate failed to reject a dangling /** block"
        )

    def test_doc_block_above_export_is_allowed(self):
        patch = one_file_diff(
            [
                "/**",
                " * Returns the answer.",
                " */",
                "export function answer(): number {",
                "  return 42;",
                "}",
            ],
            path="src/app.ts",
        )
        self.assertEqual(run_patch(patch), 0, "gate wrongly rejected a documented export")

    def test_star_added_inside_context_opener_block_is_rejected(self):
        patch = one_file_diff(
            [" * more narrative"],
            path="src/app.ts",
            context_before=["/** narrative opener"],
            context_after=[" */"],
        )
        self.assertEqual(
            run_patch(patch),
            1,
            "gate missed a * line added inside a block opened by a Context line",
        )

    def test_rust_attribute_is_allowed(self):
        patch = one_file_diff(
            ["#[serde(default)]", "#![allow(dead_code)]", "pub x: bool,"],
            path="src/main.rs",
        )
        self.assertEqual(run_patch(patch), 0, "gate wrongly rejected a Rust attribute")


class CommentGateContract(unittest.TestCase):
    HOOK = Path(__file__).resolve().parent.parent / "hooks" / "pre-commit"
    SKILL = Path(__file__).resolve().parent.parent / "SKILL.md"

    def test_runtime_summary_states_enforced_rule(self):
        patch = one_file_diff(["// fixed the bug", "export const x = 1;"])
        with tempfile.TemporaryDirectory() as tmp:
            diff_path = Path(tmp) / "sample.patch"
            diff_path.write_text(patch, encoding="utf-8")
            out = subprocess.run(
                [str(BIN), "check-comments", "--diff", str(diff_path)],
                capture_output=True,
                text=True,
            )
        self.assertEqual(out.returncode, 1, "narrative comment did not fail")
        summary = out.stdout.lower()
        for phrase in ("keep-list", "tool directive", "public", "exported definition"):
            self.assertIn(phrase, summary, f"summary omits the enforced rule: {phrase}")
        self.assertNotIn("explains why", summary, "summary still promises a why test")

        hook_text = self.HOOK.read_text(encoding="utf-8")
        why_block = hook_text.split("<<'WHY'", 1)[1].split("\nWHY", 1)[0]
        self.assertIn("keep-list", why_block, "WHY block omits the enforced rule")
        self.assertNotIn("explains why", why_block)
        self.assertNotIn("explain why", why_block)

        skill_text = self.SKILL.read_text(encoding="utf-8")
        start = skill_text.index("## 🧹 Comment gate")
        end = skill_text.index("### Scope it to code", start)
        section = skill_text[start:end]
        self.assertIn("keep-list", section, "SKILL contract omits the enforced rule")
        self.assertNotIn("explains why", section)
        self.assertNotIn("explain why", section)


class PreCommitRatchetContract(unittest.TestCase):
    HOOK = Path(__file__).resolve().parent.parent / "hooks" / "pre-commit"
    CENSUS = Path(__file__).resolve().parents[2] / "kem-no-comments" / "scripts" / "comment_census.py"

    def _make_repo(self, tmp: Path) -> Path:
        repo = tmp / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True, capture_output=True)
        (repo / "app.py").write_text("# SPDX-License-Identifier: MIT\nx = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=str(repo), check=True, capture_output=True)
        return repo

    def _write_baseline(self, repo: Path, total: int, counts: dict[str, int] | None = None) -> None:
        payload_counts = counts if counts is not None else ({"app.py": total} if total else {})
        (repo / ".kem-no-comments-baseline.json").write_text(
            json.dumps({"counts": payload_counts, "total": total}),
            encoding="utf-8",
        )

    def _run_hook(self, repo: Path, *, with_cli: bool, cwd: Path | None = None) -> subprocess.CompletedProcess:
        shim_dir = repo.parent / "shim-bin"
        shim_dir.mkdir(exist_ok=True)
        for name in ("git", "python3", "cat"):
            target = shutil.which(name)
            self.assertIsNotNone(target, f"{name} must be on PATH")
            link = shim_dir / name
            if not link.exists():
                os.symlink(target, link)
        guard_link = shim_dir / "guard-hooks"
        if not guard_link.exists():
            os.symlink(BIN, guard_link)
        if with_cli:
            census_link = shim_dir / "comment-census"
            if not census_link.exists():
                os.symlink(self.CENSUS, census_link)
        env = dict(os.environ)
        env["PATH"] = f"{shim_dir}:/usr/bin:/bin"
        return subprocess.run(
            ["bash", str(self.HOOK)],
            cwd=str(cwd or repo),
            env=env,
            capture_output=True,
            text=True,
        )

    def test_hook_passes_when_ratchet_baseline_not_exceeded(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._make_repo(Path(tmp))
            self._write_baseline(repo, 1)
            proc = self._run_hook(repo, with_cli=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_hook_fails_when_census_grows_via_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._make_repo(Path(tmp))
            self._write_baseline(repo, 0)
            proc = self._run_hook(repo, with_cli=True)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("ratchet only goes down", proc.stderr)

    def test_hook_fails_when_census_grows_via_repo_local_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._make_repo(Path(tmp))
            script = repo / "glitch-cat" / "kem-no-comments" / "scripts" / "comment_census.py"
            script.parent.mkdir(parents=True)
            shutil.copyfile(self.CENSUS, script)
            self._write_baseline(repo, 0)
            proc = self._run_hook(repo, with_cli=False)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("ratchet only goes down", proc.stderr)

    def test_hook_fails_closed_when_census_tool_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._make_repo(Path(tmp))
            self._write_baseline(repo, 0)
            proc = self._run_hook(repo, with_cli=False)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("comment-census is not installed", proc.stderr)

    def test_hook_runs_ratchet_from_subdirectory(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._make_repo(Path(tmp))
            sub = repo / "src"
            sub.mkdir()
            (sub / "lib.py").write_text("# SPDX-License-Identifier: MIT\ny = 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "src/lib.py"], cwd=str(repo), check=True, capture_output=True)
            self._write_baseline(repo, 1, {"app.py": 1})
            proc = self._run_hook(repo, with_cli=True, cwd=sub)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("ratchet only goes down", proc.stderr)

    def test_hook_skips_ratchet_without_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._make_repo(Path(tmp))
            proc = self._run_hook(repo, with_cli=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
