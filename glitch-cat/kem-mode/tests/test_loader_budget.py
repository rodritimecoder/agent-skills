"""The delivered contract must equal the authored one.

A loader that slices a skill body is a gate that cannot fail: the file grows,
the slice stays, and the model silently receives a truncated contract. That is
exactly how `### Routing by task shape` and `### Non-negotiables` disappeared
from the `/kem-mode` contract while every test stayed green.

The invariant: for every skill and every principle, what the loader delivers is
the whole file, or the loader says so out loud. This test holds that invariant
over the corpus rather than over one file, so growth is caught at CI instead of
in a prompt.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GLITCH = ROOT / "glitch-cat"
PLUGIN = GLITCH / "kem-mode" / "opencode-plugin" / "kem-mode.js"
COMMAND_DOC = GLITCH / "kem-mode" / "commands" / "kem-mode.md"
HOOK = GLITCH / "kem-mode" / "hooks" / "agy_kem_mode_hook.py"
HARNESS_DOCS = sorted((GLITCH / "kem-mode" / "harnesses").glob("*.md"))
PRINCIPLES = GLITCH / "kem-mode" / "principles"


def _plugin_budget(name: str) -> int:
    match = re.search(rf"const {name} = (\d+);", PLUGIN.read_text(encoding="utf-8"))
    if not match:
        raise AssertionError(f"{name} not found in {PLUGIN}")
    return int(match.group(1))


def _hook_budget(name: str) -> int:
    match = re.search(rf"^{name} = (\d+)\b", HOOK.read_text(encoding="utf-8"), re.MULTILINE)
    if not match:
        raise AssertionError(f"{name} not found in {HOOK}")
    return int(match.group(1))


def _slices_a_load(line: str) -> bool:
    return "body.slice(" in line or ".slice(" in line and (
        "readSkill(" in line or "readResource(" in line
    )


class LoaderBudgetTest(unittest.TestCase):
    """No silent truncation anywhere on the skill-loading path."""

    def test_every_skill_fits_the_jit_budget(self) -> None:
        plugin_budget = _plugin_budget("MAX_SKILL_CHARS")
        hook_budget = _hook_budget("MAX_SKILL_CHARS")
        self.assertEqual(plugin_budget, hook_budget)
        budget = min(plugin_budget, hook_budget)
        oversized = []
        for skill in sorted(GLITCH.glob("*/SKILL.md")):
            size = len(skill.read_text(encoding="utf-8").strip())
            if size > budget:
                oversized.append(f"{skill.relative_to(ROOT)}: {size} > {budget}")
        self.assertFalse(
            oversized,
            "these skills exceed the JIT injection budget, so the plugin would "
            "truncate them:\n  " + "\n  ".join(oversized),
        )

    def test_every_principle_fits_the_jit_budget(self) -> None:
        plugin_budget = _plugin_budget("MAX_PRINCIPLE_CHARS")
        hook_budget = _hook_budget("MAX_PRINCIPLE_CHARS")
        self.assertEqual(plugin_budget, hook_budget)
        budget = min(plugin_budget, hook_budget)
        oversized = [
            f"{p.name}: {len(p.read_text(encoding='utf-8').strip())} > {budget}"
            for p in sorted(PRINCIPLES.glob("*.md"))
            if p.name != "INDEX.md" and len(p.read_text(encoding="utf-8").strip()) > budget
        ]
        self.assertFalse(oversized, "principles over budget:\n  " + "\n  ".join(oversized))

    def test_contract_loaders_do_not_slice(self) -> None:
        """The command doc and the hook must ask for the whole body."""
        offenders = []
        for path in (COMMAND_DOC, HOOK, *HARNESS_DOCS):
            text = path.read_text(encoding="utf-8")
            offenders += [
                f"{path.relative_to(ROOT)}: {line.strip()}"
                for line in text.splitlines()
                if _slices_a_load(line)
            ]
        self.assertFalse(
            offenders,
            "a skill or principle load is truncated:\n  " + "\n  ".join(offenders),
        )

    def test_plugin_never_slices_a_body(self) -> None:
        """Filename and marker slicing is fine; slicing the body is the bug."""
        text = PLUGIN.read_text(encoding="utf-8")
        offenders = [
            line.strip()
            for line in text.splitlines()
            if "raw.slice(" in line or "body.slice(" in line
        ]
        self.assertFalse(
            offenders,
            "kem-mode.js truncates an injected body:\n  " + "\n  ".join(offenders),
        )

    def test_hook_never_slices_a_body(self) -> None:
        """agy_kem_mode_hook.py must deliver full skill/principle bodies without slicing."""
        text = HOOK.read_text(encoding="utf-8")
        offenders = [
            line.strip()
            for line in text.splitlines()
            if "raw[:" in line or "body[:" in line
        ]
        self.assertFalse(
            offenders,
            "agy_kem_mode_hook.py slices an injected body:\n  " + "\n  ".join(offenders),
        )

    def test_truncation_would_be_detected(self) -> None:
        """The control: a sliced loader must fail the checks above."""
        sliced_js = 'text((await readSkill("kem-mode")).slice(0, 7000));\nconst body = raw.slice(0, MAX_SKILL_CHARS);'
        self.assertRegex(sliced_js, r"readSkill\([^)]*\)\)?\.slice\(")
        self.assertIn("raw.slice(", sliced_js)
        self.assertTrue(_slices_a_load(sliced_js.splitlines()[0]))
        self.assertFalse(_slices_a_load('text(await readSkill("kem-mode"));'))
        sliced_py = "body = raw[:MAX_SKILL_CHARS]\nother = raw[:MAX_PRINCIPLE_CHARS]"
        self.assertIn("raw[:", sliced_py)


if __name__ == "__main__":
    unittest.main()
