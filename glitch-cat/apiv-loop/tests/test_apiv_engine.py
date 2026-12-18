#!/usr/bin/env python3
"""Unit and end-to-end tests for apiv_plan, apiv_verify, and apiv_engine."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from apiv_engine import main as engine_main, parse_score
from apiv_plan import audit_chunks, pack_task_brief, parse_plan, update_progress_table, validate_dag
from apiv_verify import check_scope_drift, run_bounded, run_mutations_concurrent


def _init_git_repo(root: Path, files: dict[str, str]) -> str:
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Test User"], check=True)
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(content).lstrip(), encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "chore: seed"], check=True)
    return subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()


def _md(raw: str) -> str:
    return (
        textwrap.dedent(raw)
        .replace("[H3] ", "### ")
        .replace("[H2] ", "## ")
        .replace("[H1] ", "# ")
        .replace("[C1]", "<!--")
        .replace("[C2]", "-->")
    )


class ApivPlanTests(unittest.TestCase):
    def test_parse_plan_ignores_fences_and_comments_and_extracts_dag_and_mutations(self) -> None:
        plan_md = _md(
            """
            [H1] APIV Plan — Sample
            - **Slug:** `sample`
            - **Status:** `PLAN_REVIEWED`

            [C1] [H2] 3. Tasks
            [H3] Checkpoint 99
            - **Task 99.1**
              - **FILES:** `fake.py`
            [C2]

            [H2] Alignment
            - **What we are building:** Demo
            - **What we are NOT building:** Bloat

            [H2] Run shape
            - **Execution:** `fresh-lead` — 3 parallel modules
            - **Parallelism:** `3`

            [H2] 2. Read first
            - `src/base.py:2-4` — pinned types
            ```markdown
            [H3] Checkpoint 88
            - **Task 88.1**
              - **FILES:** `inside_fence.py`
            ```

            [H2] 3. Tasks
            [H3] Checkpoint 1 — Core
            - **Task 1.1** · `depends_on: []`
              - **TASK:** Build `src/a.py`
              - **FILES:** `src/a.py`, `tests/test_a.py`
              - **COPY FROM:** `src/base.py:1-5`
              - **PITFALLS:** Keep fast
              - **BAR:** `python3 -B -m unittest tests/test_a.py`

            [H3] Checkpoint 2 — Addon
            - **Task 2.1** · `depends_on: [CP1-smoke]`
              - **TASK:** Build `src/b.py`
              - **FILES:** `src/b.py`
              - **BAR:** `python3 -B -m unittest tests/test_a.py`

            [H2] 4. Checkpoints
            - **Checkpoint 1:** Core · Check: `python3 -B -m unittest tests/test_a.py` · Smoke: `python3 -B -c "print('ok')"`
            - **Checkpoint 2:** Addon · Check: `python3 -B -m unittest tests/test_a.py`

            [H2] 6. Proof
            | AC | Proof | Mutation |
            | :--- | :--- | :--- |
            | AC-1 | mocked · `python3 -B -m unittest tests/test_a.py` | `src/a.py` :: `return a + b` -> `return a - b` |

            [H2] Progress
            - **Next checkpoint:** `Checkpoint 1`
            | CP | dispatched | integrated | verified | committed | SHA | Verified-by | Metric |
            | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
            """
        )
        plan = parse_plan(plan_md)
        self.assertEqual(plan.slug, "sample")
        self.assertEqual(plan.status, "PLAN_REVIEWED")
        self.assertEqual([c.num for c in plan.checkpoints], [1, 2])
        self.assertEqual(plan.checkpoints[0].smoke_cmd, "python3 -B -c \"print('ok')\"")
        self.assertEqual(plan.checkpoints[1].tasks[0].depends_on, ["CP1-smoke"])
        self.assertEqual(len(plan.mutations), 1)
        self.assertEqual(plan.mutations[0].path, "src/a.py")
        self.assertEqual(plan.mutations[0].find, "return a + b")
        self.assertEqual(plan.mutations[0].replace, "return a - b")
        self.assertEqual(plan.mutations[0].test_cmd, "python3 -B -m unittest tests/test_a.py")

    def test_validate_dag_rejects_cycles_and_concurrent_file_overlap(self) -> None:
        overlap_md = _md(
            """
            [H1] APIV Plan — Overlap
            [H2] Run shape
            - **Execution:** `fresh-lead`
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/shared.py`, `src/a.py`
            [H3] Checkpoint 2
            - **Task 2.1** · `depends_on: []`
              - **FILES:** `src/shared.py`, `src/b.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Check: `python3 -B -m unittest tests/test_a.py`
            - **Checkpoint 2:** Check: `python3 -B -m unittest tests/test_b.py`
            """
        )
        r_overlap = validate_dag(parse_plan(overlap_md))
        self.assertFalse(r_overlap["valid"])
        self.assertTrue(any("concurrent file overlap" in e and "src/shared.py" in e for e in r_overlap["errors"]))

        cycle_md = _md(
            """
            [H1] APIV Plan — Cycle
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: [2.1]`
              - **FILES:** `src/a.py`
            [H3] Checkpoint 2
            - **Task 2.1** · `depends_on: [1.1]`
              - **FILES:** `src/b.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Check: `python3 -B -m unittest tests/test_a.py`
            - **Checkpoint 2:** Check: `python3 -B -m unittest tests/test_b.py`
            """
        )
        r_cycle = validate_dag(parse_plan(cycle_md))
        self.assertFalse(r_cycle["valid"])
        self.assertTrue(any("cycle" in e for e in r_cycle["errors"]))

    def test_validate_dag_flags_serial_fresh_lead_plan(self) -> None:
        serial_md = _md(
            """
            [H1] APIV Plan — Serial Fresh Lead
            [H2] Run shape
            - **Execution:** `fresh-lead`
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `home.ts`
            - **Task 1.2** (serial — waits on 1.1)
              - **FILES:** `state.ts`
            [H3] Checkpoint 2
            - **Task 2.1** · `depends_on: [1.2]`
              - **FILES:** `holdouts.ts`
            - **Task 2.2** · `depends_on: [2.1]`
              - **FILES:** `settle.ts`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Check: `node --test`
            - **Checkpoint 2:** Check: `node --test`
            Rule for every checkpoint: build one at a time.
            """
        )
        report = validate_dag(parse_plan(serial_md))
        self.assertTrue(report["valid"])
        self.assertEqual(report["max_parallel_width"], 1)
        self.assertEqual(report["recommended_route"], "one-session")
        self.assertTrue(any("one-session avoids the fresh-lead overhead" in w for w in report["warnings"]))

    def test_validate_dag_flags_one_session_parallel_tasks(self) -> None:
        one_parallel_md = _md(
            """
            [H1] APIV Plan — One-Session Parallel
            [H2] Run shape
            - **Execution:** `one-session`
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            - **Task 1.2** · `depends_on: []`
              - **FILES:** `src/b.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Check: `python3 -B -m unittest tests/test_a.py tests/test_b.py`
            """
        )
        report = validate_dag(parse_plan(one_parallel_md))
        self.assertTrue(report["valid"])
        self.assertEqual(report["max_parallel_width"], 2)
        self.assertEqual(report["checkpoint_count"], 1)
        self.assertEqual(report["recommended_route"], "one-session")
        self.assertTrue(any("parallel DAG" in w and "substantial" in w for w in report["warnings"]))

    def test_validate_dag_allows_one_session_serial_single_checkpoint(self) -> None:
        one_serial_md = _md(
            """
            [H1] APIV Plan — One-Session Serial
            [H2] Run shape
            - **Execution:** `one-session`
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            - **Task 1.2** · `depends_on: [1.1]`
              - **FILES:** `src/b.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Check: `python3 -B -m unittest tests/test_a.py tests/test_b.py`
            """
        )
        report = validate_dag(parse_plan(one_serial_md))
        self.assertTrue(report["valid"])
        self.assertEqual(report["max_parallel_width"], 1)
        self.assertEqual(report["checkpoint_count"], 1)
        self.assertEqual(report["recommended_route"], "one-session")
        self.assertFalse(any("parallel DAG" in w for w in report["warnings"]))

    def test_validate_dag_allows_one_session_multiple_checkpoints(self) -> None:
        one_two_cp_md = _md(
            """
            [H1] APIV Plan — One-Session Two Checkpoints
            [H2] Run shape
            - **Execution:** `one-session`
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            [H3] Checkpoint 2
            - **Task 2.1** · `depends_on: [1.1]`
              - **FILES:** `src/b.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Check: `python3 -B -m unittest tests/test_a.py`
            - **Checkpoint 2:** Check: `python3 -B -m unittest tests/test_b.py`
            """
        )
        report = validate_dag(parse_plan(one_two_cp_md))
        self.assertTrue(report["valid"])
        self.assertEqual(report["max_parallel_width"], 1)
        self.assertEqual(report["checkpoint_count"], 2)
        self.assertEqual(report["recommended_route"], "one-session")
        self.assertFalse(any("fresh-lead" in w or "parallel DAG" in w for w in report["warnings"]))

    def test_validate_dag_parses_only_leading_execution_token(self) -> None:
        one_md = _md(
            """
            [H1] APIV Plan — One-Session Rationale
            [H2] Run shape
            - **Execution:** `one-session` — fits half context (no fresh-lead needed)
            - **Parallelism:** `0`
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            [H3] Checkpoint 2
            - **Task 2.1** · `depends_on: [1.1]`
              - **FILES:** `src/b.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Check: `true`
            - **Checkpoint 2:** Check: `true`
            """
        )
        report = validate_dag(parse_plan(one_md))
        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(report["recommended_route"], "one-session")
        self.assertFalse(any("fresh-lead" in w or "parallel DAG" in w for w in report["warnings"]))

        fresh_md = _md(
            """
            [H1] APIV Plan — Fresh-Lead Rationale
            [H2] Run shape
            - **Execution:** `fresh-lead` — exceeds one-session context
            - **Parallelism:** `2`
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            - **Task 1.2** · `depends_on: []`
              - **FILES:** `src/b.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Check: `true`
            """
        )
        report = validate_dag(parse_plan(fresh_md))
        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(report["recommended_route"], "fresh-lead")
        self.assertFalse(any("one-session avoids" in w or "conflicts with Parallelism" in w for w in report["warnings"]))

    def test_validate_dag_flags_one_session_with_declared_parallelism(self) -> None:
        conflict_md = _md(
            """
            [H1] APIV Plan — Conflict
            [H2] Run shape
            - **Execution:** `one-session` — serial work
            - **Parallelism:** `2`
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Check: `true`
            """
        )
        report = validate_dag(parse_plan(conflict_md))
        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(report["recommended_route"], "fresh-lead")
        self.assertTrue(any("Execution: one-session conflicts with Parallelism: 2" in w for w in report["warnings"]))

    def test_validate_dag_rejects_empty_plan(self) -> None:
        plan = parse_plan(_md(
            """
            [H1] APIV Plan — Empty
            [H2] Alignment
            - **What we are building:** nothing
            """
        ))
        report = validate_dag(plan)
        self.assertFalse(report["valid"])
        self.assertTrue(any("no parseable tasks" in e for e in report["errors"]))

    def test_update_progress_table_matches_eight_column_template(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            plan_path = Path(td) / "plan.md"
            plan_path.write_text(
                _md(
                    """
                    [H1] APIV Plan — Progress
                    [H2] Progress
                    - **Next checkpoint:** `Checkpoint 1`
                    | CP | dispatched | integrated | verified | committed | SHA | Verified-by | Metric |
                    | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
                    """
                ),
                encoding="utf-8",
            )
            update_progress_table(
                plan_path,
                {
                    "cp": "1",
                    "dispatched": "t0",
                    "integrated": "t1",
                    "verified": "t2",
                    "committed": "t3",
                    "sha": "abc123",
                    "verified_by": "pytest -q",
                    "metric": "M=1",
                },
                next_checkpoint="Checkpoint 2",
            )
            text = plan_path.read_text(encoding="utf-8")
            row = next(l for l in text.splitlines() if l.startswith("| 1 "))
            cells = [c.strip() for c in row.strip("|").split("|")]
            self.assertEqual(len(cells), 8)
            self.assertEqual(cells[0], "1")
            self.assertEqual(cells[4], "t3")
            self.assertEqual(cells[7], "M=1")
            self.assertNotIn("Cost", text)
            self.assertIn("- **Next checkpoint:** `Checkpoint 2`", text)

    def test_validate_dag_rejects_prose_check_command(self) -> None:
        prose_md = _md(
            """
            [H1] APIV Plan — Prose Check
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Core · Check: full suites + both smokes below
            """
        )
        plan = parse_plan(prose_md)
        self.assertEqual(plan.checkpoints[0].check_cmd, "")
        self.assertTrue(plan.checkpoints[0].has_check_label)
        report = validate_dag(plan)
        self.assertFalse(report["valid"])
        self.assertTrue(
            any("checkpoint 1 missing backticked Check: command (engine-parseable plans only)" in e for e in report["errors"])
        )
        with tempfile.TemporaryDirectory() as td:
            import io
            from contextlib import redirect_stdout

            plan_path = Path(td) / "plan.md"
            plan_path.write_text(prose_md, encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_dag = engine_main(["dag", str(plan_path), "--json"])
            self.assertEqual(rc_dag, 1)
            self.assertIn("missing backticked Check", buf.getvalue())
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_run = engine_main(["run", str(plan_path), "--repo", td, "--dry-run", "--json"])
            self.assertEqual(rc_run, 1)
            self.assertIn("missing backticked Check", buf.getvalue())

    def test_validate_dag_rejects_prose_smoke_only(self) -> None:
        prose_smoke_md = _md(
            """
            [H1] APIV Plan — Prose Smoke
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Core · Check: `python3 -B -m unittest tests/test_a.py` · Smoke: run the harness probe manually please
            """
        )
        plan = parse_plan(prose_smoke_md)
        self.assertEqual(plan.checkpoints[0].check_cmd, "python3 -B -m unittest tests/test_a.py")
        self.assertIsNone(plan.checkpoints[0].smoke_cmd)
        self.assertTrue(plan.checkpoints[0].has_smoke_label)
        report = validate_dag(plan)
        self.assertFalse(report["valid"])
        self.assertTrue(any("checkpoint 1 Smoke: present but not a backticked command" in e for e in report["errors"]))
        self.assertFalse(any("missing backticked Check" in e for e in report["errors"]))

    def test_validate_dag_rejects_prose_commit_only(self) -> None:
        prose_commit_md = _md(
            """
            [H1] APIV Plan — Prose Commit
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Core · Check: `python3 -B -m unittest tests/test_a.py` · Commit: feat cp1 module a
            """
        )
        plan = parse_plan(prose_commit_md)
        self.assertEqual(plan.checkpoints[0].check_cmd, "python3 -B -m unittest tests/test_a.py")
        self.assertIsNone(plan.checkpoints[0].commit_msg)
        self.assertTrue(plan.checkpoints[0].has_commit_label)
        report = validate_dag(plan)
        self.assertFalse(report["valid"])
        self.assertTrue(any("checkpoint 1 Commit: present but not a backticked command" in e for e in report["errors"]))
        self.assertFalse(any("missing backticked Check" in e for e in report["errors"]))

    def test_validate_dag_rejects_placeholder_check_command(self) -> None:
        placeholder_md = _md(
            """
            [H1] APIV Plan — Placeholder Check
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Core · Check: `<whole-checkpoint command>`
            """
        )
        plan = parse_plan(placeholder_md)
        self.assertEqual(plan.checkpoints[0].check_cmd, "")
        report = validate_dag(plan)
        self.assertFalse(report["valid"])
        self.assertTrue(any("checkpoint 1 missing backticked Check" in e for e in report["errors"]))

    def test_validate_dag_allows_absent_smoke_and_commit_labels(self) -> None:
        check_only_md = _md(
            """
            [H1] APIV Plan — Check Only
            [H2] 3. Tasks
            [H3] Checkpoint 1
            - **Task 1.1** · `depends_on: []`
              - **FILES:** `src/a.py`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Core · Check: `python3 -B -m unittest tests/test_a.py`
            """
        )
        plan = parse_plan(check_only_md)
        self.assertFalse(plan.checkpoints[0].has_smoke_label)
        self.assertFalse(plan.checkpoints[0].has_commit_label)
        report = validate_dag(plan)
        self.assertTrue(report["valid"], report["errors"])
        self.assertFalse(any("Smoke:" in e or "Commit:" in e for e in report["errors"]))

    def test_run_dry_run_template_plan_exposes_check_and_smoke_cmds(self) -> None:
        check_cmd = "python3 -B -m unittest tests/test_a.py"
        smoke_cmd = "python3 -B -c \"print('ok')\""
        template_md = _md(
            f"""
            [H1] APIV Plan — Template Format
            [H2] 3. Tasks
            [H3] Checkpoint 1 — Core
            - **Task 1.1** · `depends_on: []`
              - **TASK:** Build module a
              - **FILES:** `src/a.py`, `tests/test_a.py`
              - **BAR:** `{check_cmd}`
            [H2] 4. Checkpoints
            - **Checkpoint 1:** Vertical slice `module a end to end` · Check: `{check_cmd}` · Smoke: `{smoke_cmd}` · Commit: `feat(cp1): add module a`
            """
        )
        plan = parse_plan(template_md)
        self.assertEqual(plan.checkpoints[0].check_cmd, check_cmd)
        self.assertEqual(plan.checkpoints[0].smoke_cmd, smoke_cmd)
        self.assertEqual(plan.checkpoints[0].commit_msg, "feat(cp1): add module a")
        report = validate_dag(plan)
        self.assertTrue(report["valid"], report["errors"])
        with tempfile.TemporaryDirectory() as td:
            import io
            from contextlib import redirect_stdout

            plan_path = Path(td) / "plan.md"
            plan_path.write_text(template_md, encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = engine_main(["run", str(plan_path), "--repo", td, "--dry-run", "--json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertTrue(parsed["ok"])
            self.assertEqual(parsed["dag"]["check_cmds"], [check_cmd])
            self.assertEqual(parsed["dag"]["smoke_cmds"], [smoke_cmd])
            self.assertEqual(parsed["checkpoints"][0]["check_cmd"], check_cmd)

    def test_pack_task_brief_slices_exact_lines_and_blocks_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "src").mkdir()
            (root / "src" / "iface.py").write_text("line1\nPINNED_TWO\nPINNED_THREE\nline4\n", encoding="utf-8")
            (root / "outside_secret.txt").write_text("SHOULD_NOT_LEAK", encoding="utf-8")
            repo = root / "repo"
            repo.mkdir()
            (repo / "src").mkdir()
            (repo / "src" / "iface.py").write_text("line1\nPINNED_TWO\nPINNED_THREE\nline4\n", encoding="utf-8")

            plan = parse_plan(
                _md(
                    """
                    [H1] APIV Plan — Pack
                    [H2] 2. Read first
                    - `src/iface.py:2-3` — contract
                    - `../outside_secret.txt:1-5` — traversal probe
                    [H2] 3. Tasks
                    [H3] Checkpoint 1
                    - **Task 1.1** · `depends_on: []`
                      - **TASK:** Implement add
                      - **FILES:** `src/add.py`
                      - **COPY FROM:** `../outside_secret.txt:1`
                      - **PITFALLS:** No float drift
                      - **BAR:** `python3 -B -m unittest`
                    """
                )
            )
            packed = pack_task_brief(plan, "1.1", repo)
            self.assertIn("PINNED_TWO", packed["brief"])
            self.assertIn("PINNED_THREE", packed["brief"])
            self.assertNotIn("line1", packed["brief"])
            self.assertNotIn("line4", packed["brief"])
            self.assertNotIn("SHOULD_NOT_LEAK", packed["brief"])
            self.assertTrue(any("outside repo_root" in m for m in packed["missing_refs"]))

    def test_chunk_audit_flags_oversized_and_passes_small(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "src").mkdir()
            (root / "src" / "big.py").write_text("x = 1\n" * 900, encoding="utf-8")
            (root / "src" / "small.py").write_text("y = 2\n" * 10, encoding="utf-8")
            for name in ("a", "b", "c", "d", "e"):
                (root / "src" / f"{name}.py").write_text("z = 3\n" * 5, encoding="utf-8")
            plan = parse_plan(
                _md(
                    """
                    [H1] APIV Plan — Chunk
                    [H2] 2. Read first
                    - `src/small.py:1-3` — contract
                    [H2] 3. Tasks
                    [H3] Checkpoint 1
                    - **Task 1.1** · `depends_on: []`
                      - **TASK:** Oversized slice
                      - **FILES:** `src/big.py`, `src/a.py`, `src/b.py`, `src/c.py`, `src/d.py`, `src/e.py`
                      - **BAR:** `python3 -B -m unittest`
                    - **Task 1.2** · `depends_on: []`
                      - **TASK:** Small slice
                      - **FILES:** `src/small.py`
                      - **BAR:** `python3 -B -m unittest`
                    """
                )
            )
            report = audit_chunks(plan, root)
            self.assertFalse(report["ok"])
            self.assertEqual(report["oversized_count"], 1)
            big, small = report["tasks"]
            self.assertEqual(big["status"], "oversized")
            self.assertTrue(any("owns 6 files" in w for w in big["warnings"]))
            self.assertTrue(any("src/big.py" in w and "> 800" in w for w in big["warnings"]))
            self.assertEqual(small["status"], "ok")
            self.assertEqual(small["owned_lines"], 10)
            self.assertEqual(small["context_lines"], 13)

    def test_chunk_cli_exit_codes_and_threshold_knob(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "src").mkdir()
            (root / "src" / "small.py").write_text("y = 2\n" * 10, encoding="utf-8")
            plan_path = root / "plan.md"
            plan_path.write_text(
                _md(
                    """
                    [H1] APIV Plan — Chunk CLI
                    [H2] 3. Tasks
                    [H3] Checkpoint 1
                    - **Task 1.1** · `depends_on: []`
                      - **TASK:** Small slice
                      - **FILES:** `src/small.py`
                      - **BAR:** `python3 -B -m unittest`
                    """
                ),
                encoding="utf-8",
            )
            import io
            from contextlib import redirect_stdout

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = engine_main(["chunk", str(plan_path), "--repo", str(root), "--max-single-file-lines", "5"])
            self.assertEqual(rc, 1)
            self.assertIn("WARN", buf.getvalue())
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = engine_main(["chunk", str(plan_path), "--repo", str(root), "--max-single-file-lines", "50", "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])


class ApivVerifyTests(unittest.TestCase):
    def test_verify_scope_drift_and_concurrent_tmpfs_mutations_kill_vs_survivor(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            _init_git_repo(
                repo,
                {
                    "app/calc.py": """
                        def add(a: int, b: int) -> int:
                            return a + b
                    """,
                    "tests/test_calc.py": """
                        import unittest
                        from app.calc import add

                        class CalcTest(unittest.TestCase):
                            def test_add(self):
                                self.assertEqual(add(2, 3), 5)
                    """,
                    "tests/test_vacuous.py": """
                        import unittest

                        class VacuousTest(unittest.TestCase):
                            def test_ok(self):
                                self.assertTrue(True)
                    """,
                },
            )
            self.assertTrue(check_scope_drift(repo, ["app/calc.py"])["ok"])
            (repo / "README.md").write_text("drift\n", encoding="utf-8")
            sc = check_scope_drift(repo, ["app/calc.py"])
            self.assertFalse(sc["ok"])
            self.assertEqual(sc["drift"], ["README.md"])
            (repo / "README.md").unlink()

            mut_ok = run_mutations_concurrent(
                repo,
                [
                    {
                        "path": "app/calc.py",
                        "find": "return a + b",
                        "replace": "return a - b",
                        "test_cmd": "python3 -B -m unittest tests/test_calc.py",
                    }
                ],
                max_workers=2,
            )
            self.assertTrue(mut_ok["ok"])
            self.assertEqual(mut_ok["killed"], 1)
            self.assertIn("return a + b", (repo / "app/calc.py").read_text(encoding="utf-8"))

            mut_zero = run_mutations_concurrent(repo, [])
            self.assertFalse(mut_zero["ok"])

            mut_surv = run_mutations_concurrent(
                repo,
                [
                    {
                        "path": "app/calc.py",
                        "find": "return a + b",
                        "replace": "return a - b",
                        "test_cmd": "python3 -B -m unittest tests/test_vacuous.py",
                    }
                ],
            )
            self.assertFalse(mut_surv["ok"])
            self.assertEqual(mut_surv["survived"], 1)

    def test_verify_hard_timeout_kills_process_group_orphans(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pid_file = root / "child.pid"
            log_file = root / "smoke.log"
            cmd = (
                f"python3 -B -c \"import os, time, pathlib; "
                f"pathlib.Path('{pid_file}').write_text(str(os.getpid())); "
                f"time.sleep(30)\" & wait"
            )
            res = run_bounded(cmd, root, timeout_s=0.25, log_path=log_file)
            self.assertFalse(res["ok"])
            self.assertTrue(res["timed_out"])
            self.assertEqual(res["exit_code"], 124)
            self.assertTrue(pid_file.is_file())
            child_pid = int(pid_file.read_text(encoding="utf-8").strip())
            time.sleep(0.05)
            with self.assertRaises(ProcessLookupError):
                os.kill(child_pid, 0)


class ApivEngineValidationSurfaceTests(unittest.TestCase):
    def test_parse_score_surviving_surface(self) -> None:
        self.assertEqual(parse_score("SCORE=12.5\n"), 12.5)
        self.assertEqual(parse_score('{"score": 99.1}\n'), 99.1)
        self.assertIsNone(parse_score("failed without metric"))

    def test_run_without_dry_run_exits_2_with_removal_message(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            import io
            from contextlib import redirect_stderr

            plan_path = Path(td) / "plan.md"
            plan_path.write_text(
                _md(
                    """
                    [H1] APIV Plan — No Dry Run
                    [H2] 3. Tasks
                    [H3] Checkpoint 1 — Core
                    - **Task 1.1** · `depends_on: []`
                      - **TASK:** Build module a
                      - **FILES:** `src/a.py`, `tests/test_a.py`
                      - **BAR:** `python3 -B -m unittest tests/test_a.py`
                    [H2] 4. Checkpoints
                    - **Checkpoint 1:** Core · Check: `python3 -B -m unittest tests/test_a.py`
                    """
                ).lstrip(),
                encoding="utf-8",
            )
            err = io.StringIO()
            with redirect_stderr(err):
                rc = engine_main(["run", str(plan_path), "--repo", td, "--json"])
            self.assertEqual(rc, 2)
            self.assertIn("--dry-run", err.getvalue())

if __name__ == "__main__":
    unittest.main()
