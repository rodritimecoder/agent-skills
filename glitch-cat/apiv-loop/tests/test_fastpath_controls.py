#!/usr/bin/env python3
"""Fastpath controls for the surviving dry-run surface."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from apiv_engine import main as engine_main
from apiv_plan import parse_plan, validate_dag


def _init_repo(root: Path, files: dict[str, str]) -> str:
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
    )


def _run_engine(argv: list[str], env_extra: dict[str, str] | None = None) -> dict:
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    rc: int | None = None
    system_exit: int | None = None
    with mock.patch.dict(os.environ, env_extra or {}):
        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            try:
                rc = engine_main(argv)
            except SystemExit as exc:
                system_exit = exc.code if isinstance(exc.code, int) else 1
    parsed = None
    text = buf_out.getvalue().strip()
    if text:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
    return {"rc": rc, "system_exit": system_exit, "parsed": parsed, "stdout": text, "stderr": buf_err.getvalue()}


_PLAN_6_TEMPLATE = """
[H1] APIV Plan — Benchmark 6-Task Multi-Module
- **Slug:** `bench6`
- **Status:** `PLAN_REVIEWED`

[H2] Alignment
- **What we are building:** 6-module package across 3 checkpoints
- **What we are NOT building:** Serial barriers
- **Ambition:** N/A — benchmark harness
- **Metric we will actually measure:** wall clock ms, lead turns, effective concurrency
- **Restatement:** Build 6 independent modules + CP3 smoke-gated module.

[H2] Run shape
- **Execution:** `fresh-lead`
- **Parallelism:** `6`

[H2] 2. Read first
- `pkg/__init__.py:1` — package marker

[H2] 3. Tasks
[H3] Checkpoint 1 — Core
- **Task 1.1** · `depends_on: []`
  - **TASK:** Create mod_11
  - **FILES:** `pkg/m11.py`, `tests/test_m11.py`
  - **BAR:** `python3 -B -m unittest tests/test_m11.py`
- **Task 1.2** · `depends_on: []`
  - **TASK:** Create mod_12
  - **FILES:** `pkg/m12.py`, `tests/test_m12.py`
  - **BAR:** `python3 -B -m unittest tests/test_m12.py`

[H3] Checkpoint 2 — Mid
- **Task 2.1** · `depends_on: []`
  - **TASK:** Create mod_21
  - **FILES:** `pkg/m21.py`, `tests/test_m21.py`
  - **BAR:** `python3 -B -m unittest tests/test_m21.py`
- **Task 2.2** · `depends_on: []`
  - **TASK:** Create mod_22
  - **FILES:** `pkg/m22.py`, `tests/test_m22.py`
  - **BAR:** `python3 -B -m unittest tests/test_m22.py`

[H3] Checkpoint 3 — Final
- **Task 3.1** · `depends_on: [CP1-smoke]`
  - **TASK:** Create mod_31
  - **FILES:** `pkg/m31.py`, `tests/test_m31.py`
  - **BAR:** `python3 -B -m unittest tests/test_m31.py`
- **Task 3.2** · `depends_on: [CP1-smoke]`
  - **TASK:** Create mod_32
  - **FILES:** `pkg/m32.py`, `tests/test_m32.py`
  - **BAR:** `python3 -B -m unittest tests/test_m32.py`

__CP4_TASK_BLOCK__
[H2] 4. Checkpoints
- **Checkpoint 1:** CP1 · Check: `python3 -B -m unittest tests/test_m11.py tests/test_m12.py` · Smoke: `__CP1_SMOKE__` · Commit: `feat(cp1): core`
- **Checkpoint 2:** CP2 · Check: `python3 -B -m unittest tests/test_m21.py tests/test_m22.py` · Commit: `feat(cp2): mid`
- **Checkpoint 3:** CP3 · Check: `python3 -B -m unittest tests/test_m31.py tests/test_m32.py` · Commit: `feat(cp3): final`
__CP4_CHECKPOINT_LINE__
[H2] 6. Proof
| AC | Proof | Mutation |
| :--- | :--- | :--- |
| AC-1 | mocked · `python3 -B -m unittest tests/test_m11.py` | `pkg/m11.py` :: `return 1` -> `return 999` |
| AC-2 | mocked · `python3 -B -m unittest tests/test_m21.py` | `pkg/m21.py` :: `return 1` -> `return 999` |
| AC-3 | mocked · `python3 -B -m unittest tests/test_m31.py` | `pkg/m31.py` :: `return 1` -> `return 999` |
__CP4_MUTATION__
[H2] Progress
- **Next checkpoint:** `Checkpoint 1`
| CP | dispatched | integrated | verified | committed | SHA | Verified-by | Metric |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
"""

_CP4_TASK_BLOCK = """
[H3] Checkpoint 4 — Transitive
- **Task 4.1** · `depends_on: [3.1]`
  - **TASK:** Create mod_41 after gated mod_31
  - **FILES:** `pkg/m41.py`, `tests/test_m41.py`
  - **BAR:** `python3 -B -m unittest tests/test_m41.py`

"""

_CP4_CHECKPOINT_LINE = "- **Checkpoint 4:** CP4 · Check: `python3 -B -m unittest tests/test_m41.py` · Commit: `feat(cp4): transitive`\n"

_CP4_MUTATION = "| AC-4 | mocked · `python3 -B -m unittest tests/test_m41.py` | `pkg/m41.py` :: `return 1` -> `return 999` |\n"


def _plan_6(cp1_smoke: str = "python3 -B -c \"print('ok')\"", cp4_transitive: bool = False) -> str:
    text = _PLAN_6_TEMPLATE.replace("__CP1_SMOKE__", cp1_smoke)
    if cp4_transitive:
        text = text.replace("__CP4_TASK_BLOCK__", _CP4_TASK_BLOCK)
        text = text.replace("__CP4_CHECKPOINT_LINE__", _CP4_CHECKPOINT_LINE)
        text = text.replace("__CP4_MUTATION__", _CP4_MUTATION)
    else:
        text = text.replace("__CP4_TASK_BLOCK__", "")
        text = text.replace("__CP4_CHECKPOINT_LINE__", "")
        text = text.replace("__CP4_MUTATION__", "")
    return _md(text)


class FastpathControls(unittest.TestCase):
    def _setup_repo(self, tmp: Path, plan_text: str) -> tuple[Path, Path]:
        dag = validate_dag(parse_plan(plan_text))
        self.assertTrue(dag["valid"], dag["errors"])
        repo = tmp / "repo"
        _init_repo(repo, {"pkg/__init__.py": "", "tests/__init__.py": ""})
        plan_path = tmp / "plan.md"
        plan_path.write_text(plan_text, encoding="utf-8")
        return repo, plan_path

    def test_race_critical_defaults_to_2_on_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo, plan_path = self._setup_repo(tmp, _plan_6())
            result = _run_engine(["run", str(plan_path), "--repo", str(repo), "--dry-run", "--json"])
            self.assertIsNone(result["system_exit"], result["stderr"][-500:])
            parsed = result["parsed"]
            self.assertIsNotNone(parsed, result["stdout"])
            self.assertEqual(parsed.get("race_critical"), 2)

if __name__ == "__main__":
    unittest.main()
