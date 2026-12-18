import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class TestJakeMode(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="jake_mode_"))
        skill = Path(__file__).resolve().parent.parent
        self.init = str(skill / "scripts" / "jake_init.py")
        self.audit = str(skill / "scripts" / "jake_audit.py")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def scaffold(self, kind, name):
        target = self.tmp_dir / kind
        res = subprocess.run(
            ["python3", self.init, kind, str(target), "--name", name],
            capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        return target

    def audit_json(self, workspace):
        res = subprocess.run(
            ["python3", self.audit, str(workspace), "--json"],
            capture_output=True, text=True)
        return res, json.loads(res.stdout)

    def test_brand_scaffold(self):
        ws = self.scaffold("brand", "Ace Surfaces")
        for rel in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "CONTEXT.md",
                    "brand/CONTEXT.md", "knowledge/CONTEXT.md",
                    "jobs/CONTEXT.md", "jobs/brief-template.md"):
            self.assertTrue((ws / rel).is_file(), rel)
        self.assertEqual((ws / "CLAUDE.md").read_text().strip(), "@AGENTS.md")
        self.assertEqual((ws / "GEMINI.md").read_text().strip(), "@./AGENTS.md")
        entry = (ws / "AGENTS.md").read_text()
        self.assertLessEqual(len(entry.splitlines()), 60)
        self.assertIn("Ace Surfaces", entry)
        res, data = self.audit_json(ws)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(data["verdict"], "pass")
        self.assertEqual([f for f in data["findings"] if f["severity"] in ("error", "warn")], [])

    def test_cohort_scaffold(self):
        ws = self.scaffold("cohort", "Lyceum")
        for rel in ("AGENTS.md", "learners/CONTEXT.md", "learners/record-template.md",
                    "learners.csv", "sessions/CONTEXT.md",
                    "sessions/session-template/CONTEXT.md", "ops/CONTEXT.md"):
            self.assertTrue((ws / rel).is_file(), rel)
        self.assertIn("learners.csv", (ws / "ops/CONTEXT.md").read_text())
        res, data = self.audit_json(ws)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(data["verdict"], "pass")
        self.assertEqual([f for f in data["findings"] if f["severity"] in ("error", "warn")], [])

    def test_init_refuses_nonempty_without_force(self):
        ws = self.scaffold("brand", "Ace Surfaces")
        res = subprocess.run(
            ["python3", self.init, "brand", str(ws), "--name", "Again"],
            capture_output=True, text=True)
        self.assertEqual(res.returncode, 1)
        res = subprocess.run(
            ["python3", self.init, "brand", str(ws), "--name", "Again", "--force"],
            capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_audit_flags_borrow_layer_and_taste_gate(self):
        ws = self.scaffold("cohort", "Lyceum")
        contract = ws / "ops/CONTEXT.md"
        contract.write_text(
            "# ops - send\n\n## Process\n1. Run the cron job that runs our custom email automation.\n\n"
            "## Check\n`python3 _tools/check_drafts.py` passes.\n")
        res, data = self.audit_json(ws)
        rules = {f["rule"] for f in data["findings"]}
        self.assertIn("borrow-layer", rules)
        self.assertIn("taste-gate", rules)
        self.assertEqual(res.returncode, 0)  # warnings only: gate questions, not verdicts

    def test_audit_missing_entry_is_error(self):
        empty = self.tmp_dir / "empty"
        empty.mkdir()
        res, data = self.audit_json(empty)
        self.assertEqual(res.returncode, 1)
        self.assertEqual(data["verdict"], "fail")
        self.assertIn("entry-missing", {f["rule"] for f in data["findings"]})


if __name__ == "__main__":
    unittest.main()
