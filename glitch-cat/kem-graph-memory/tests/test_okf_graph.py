import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
FIXTURE = SKILL_DIR / "tests" / "fixtures" / "okf_bundle"
GRAPH_MEMORY = SKILL_DIR / "graph_memory.py"
SCHEMA = SKILL_DIR / "graph" / "schema.sql"
sys.path.insert(0, str(SKILL_DIR / "graph"))
import okf
from recall import is_stale


def run(cmd, **kwargs):
    env = kwargs.pop("env", None)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env, **kwargs)
    return proc


class OkfGraphTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="kg-okf-")
        cls.db = Path(cls.tmp.name) / "graph.db"
        proc = run([sys.executable, str(GRAPH_MEMORY), "build-graph", "--okf", str(FIXTURE), "--db", str(cls.db)])
        if proc.returncode != 0:
            raise AssertionError(proc.stderr + proc.stdout)
        cls.build_output = proc.stdout

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def query(self, prompt, *extra):
        proc = run([sys.executable, str(GRAPH_MEMORY), "recall", prompt, "--db", str(self.db), *extra])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_fixture_validates_strict(self):
        validate = SKILL_DIR.parent.parent / "academic" / "okf-architect" / "scripts" / "validate.py"
        if not validate.is_file():
            self.skipTest("okf validator not in sibling tree")
        proc = run([sys.executable, str(validate), "--strict", str(FIXTURE)])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("0 errors, 0 warnings", proc.stdout)

    def test_build_counts_and_deprecated_absent(self):
        db = sqlite3.connect(self.db)
        try:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entities").fetchone()[0], 10)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM relations").fetchone()[0], 8)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM aliases").fetchone()[0], 8)
            names = [r[0] for r in db.execute("SELECT name FROM entities")]
            self.assertNotIn("Refund approvals (2024)", names)
            self.assertIn("Refund approvals", names)
            self.assertIn("Marcus Webb", names)
            rows = db.execute("SELECT name, stale_after FROM entities WHERE name = 'Supplier payments policy'").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertIsNotNone(rows[0][1])
            aliases = [r[0] for r in db.execute("SELECT alias FROM aliases")]
            self.assertNotIn("legacy policy", aliases)
        finally:
            db.close()

    def test_replacement_chain_reaches_marcus(self):
        out = self.query("A customer wants an £800 refund in March. Who signs it off?", "--now", "2026-12-22T00:00:00Z")
        self.assertIn("Marcus Webb", out)
        self.assertIn("approved_by]--> Ops Manager", out)
        self.assertIn("held_by]--> Sarah Chen", out)
        self.assertIn("delegates_to]--> Marcus Webb", out)
        self.assertNotIn("Refund approvals (2024)", out)
        self.assertNotIn("£200", out)

    def test_legacy_decoy_never_retrieved(self):
        out = self.query("legacy policy")
        self.assertIn("no memory matches", out)
        self.assertNotIn("Refund approvals (2024)", out)
        self.assertNotIn("£200", out)

    def test_stale_label_and_now(self):
        stale = self.query("supplier payments policy", "--now", "2026-12-22T00:00:00Z")
        self.assertIn("stale — check again", stale)
        self.assertIn("Supplier payments policy", stale)
        fresh = self.query("supplier payments policy", "--now", "2019-01-01T00:00:00Z")
        self.assertNotIn("stale — check again", fresh)
        self.assertTrue(is_stale("not-a-date", "2026-12-22T00:00:00Z"))
        self.assertFalse(is_stale(None, "2026-12-22T00:00:00Z"))

    def test_draft_blank_and_body_link_current(self):
        draft = self.query("Draft onboarding policy")
        self.assertIn("Draft onboarding policy --[references]--> Refund approvals", draft)
        blank = self.query("Blank status policy")
        self.assertIn("Blank status policy --[references]--> Refund approvals", blank)
        expenses = self.query("Expenses policy")
        self.assertIn("Expenses policy --[references]--> Refund approvals", expenses)

    def test_hook_injects_and_silences(self):
        env = os.environ.copy()
        env["GRAPH_MEMORY_DB"] = str(self.db)
        proc = subprocess.run(
            [sys.executable, str(GRAPH_MEMORY), "hook"],
            input=json.dumps({"prompt": "A customer wants an £800 refund in March. Who signs it off?"}),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        ctx = payload["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Marcus Webb", ctx)
        self.assertNotIn("Refund approvals (2024)", ctx)
        quiet = subprocess.run(
            [sys.executable, str(GRAPH_MEMORY), "hook"],
            input=json.dumps({"prompt": "zzzz no such entity"}),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(quiet.stdout.strip(), "{}")

    def test_antigravity_hook_injects_recall_only(self):
        hook = SKILL_DIR / "hooks" / "agy_graph_memory_hook.py"
        env = os.environ.copy()
        env["GRAPH_MEMORY_DB"] = str(self.db)
        payload = {"hookEventName": "PreInvocation", "lastUserInput": "Who signs off a refund in March?"}
        proc = subprocess.run(
            [sys.executable, str(hook), "PreInvocation"],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        text = data["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("Marcus Webb", text)
        self.assertNotIn("Refund approvals (2024)", text)
        stop = subprocess.run(
            [sys.executable, str(hook), "Stop"],
            input=json.dumps({"hookEventName": "Stop"}),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(json.loads(stop.stdout), {"terminationBehavior": ""})

    def test_viz_writes_current_graph_only(self):
        out = Path(self.tmp.name) / "graph.html"
        proc = run([sys.executable, str(GRAPH_MEMORY), "viz", "--db", str(self.db), "--out", str(out)])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        html = out.read_text(encoding="utf-8")
        self.assertIn("Marcus Webb", html)
        self.assertIn("approved_by", html)
        self.assertNotIn("Refund approvals (2024)", html)
        self.assertNotIn("legacy policy", html)
        self.assertIn("--bg: #1e1e1e", html)
        self.assertIn("--accent: #a882ff", html)
        self.assertIn('id="search"', html)
        self.assertIn('id="filter-type"', html)
        self.assertIn('id="detail-relations"', html)
        self.assertIn('"stale": true', html)
        self.assertIn("stale — check again", html)
        self.assertIn('"aliases": ["alex"]', html)

    def test_rag_index_and_search_poison_gate(self):
        rag_db = Path(self.tmp.name) / "rag.db"
        env = os.environ.copy()
        env["EMBEDDING_URL"] = "http://127.0.0.1:9/v1/embeddings"
        proc = subprocess.run(
            [sys.executable, str(GRAPH_MEMORY), "index", "--okf", str(FIXTURE), "--db", str(rag_db)],
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("skipped", proc.stdout)
        db = sqlite3.connect(rag_db)
        try:
            texts = " ".join(r[0] for r in db.execute("SELECT text FROM chunks"))
            self.assertIn("Refund approvals", texts)
            self.assertNotIn("Refund approvals (2024)", texts)
            self.assertNotIn("£200", texts)
        finally:
            db.close()
        search_env = env.copy()
        search_env["RAG_DB_PATH"] = str(Path(self.tmp.name) / "missing.db")
        search_env["GRAPH_MEMORY_AUTOSTART"] = "0"
        search = subprocess.run(
            [sys.executable, str(GRAPH_MEMORY), "search", "refund", "--json", "--db", str(rag_db)],
            capture_output=True,
            text=True,
            timeout=120,
            env=search_env,
        )
        self.assertEqual(search.returncode, 0, search.stderr)
        hits = json.loads(search.stdout)
        files = {h["file"] for h in hits}
        self.assertIn("policies/refund-policy.md", files)
        self.assertNotIn("policies/refund-policy-2024.md", files)

    def test_rag_explicit_okf_without_root_index(self):
        tmp = tempfile.TemporaryDirectory(prefix="kg-rag-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "bundle"
        root.mkdir()
        (root / "new.md").write_text(
            "---\ntype: POLICY\ntitle: New Rule\ndescription: current rule\n---\n\nCurrent text.\n",
            encoding="utf-8",
        )
        (root / "old.md").write_text(
            "---\ntype: POLICY\ntitle: Old Rule\ndescription: old rule\nstatus: deprecated\nsuperseded_by: /new.md\n---\n\nLegacy text.\n",
            encoding="utf-8",
        )
        external = Path(tmp.name) / "outside.md"
        external.write_text("---\ntype: POLICY\ntitle: Outside\ndescription: outside\n---\n", encoding="utf-8")
        os.symlink(external, root / "linked.md")
        rag_db = Path(tmp.name) / "rag.db"
        env = os.environ.copy()
        env["EMBEDDING_URL"] = "http://127.0.0.1:9/v1/embeddings"
        proc = subprocess.run(
            [sys.executable, str(GRAPH_MEMORY), "index", "--okf", str(root), "--db", str(rag_db)],
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        db = sqlite3.connect(rag_db)
        try:
            files = {r[0] for r in db.execute("SELECT DISTINCT file FROM chunks")}
            texts = " ".join(r[0] for r in db.execute("SELECT text FROM chunks"))
        finally:
            db.close()
        self.assertIn("new.md", files)
        self.assertNotIn("old.md", files)
        self.assertNotIn("linked.md", files)
        self.assertIn("Current text.", texts)
        self.assertNotIn("Legacy text.", texts)

    def test_edge_cases_in_temp_bundle(self):
        tmp = tempfile.TemporaryDirectory(prefix="kg-edge-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "bundle"
        root.mkdir()
        (root / "index.md").write_text(
            '---\nokf_version: "0.3"\ntitle: Edge\ndescription: Edge cases.\n---\n\n# Edge\n', encoding="utf-8"
        )
        (root / "log.md").write_text("---\ntype: POLICY\ntitle: Reserved Log\n---\n", encoding="utf-8")
        (root / ".hidden").mkdir()
        (root / ".hidden" / "secret.md").write_text("---\ntype: POLICY\ntitle: Dot Path\n---\n", encoding="utf-8")
        (root / "README.md").write_text("plain notes no frontmatter\n", encoding="utf-8")
        (root / "new.md").write_text(
            "---\ntype: POLICY\ntitle: New Policy\ndescription: current\n---\n", encoding="utf-8"
        )
        (root / "old.md").write_text(
            "---\ntype: POLICY\ntitle: Old Policy\ndescription: old\nstatus: deprecated\nsuperseded_by: /new.md\n---\n",
            encoding="utf-8",
        )
        (root / "older.md").write_text(
            "---\ntype: POLICY\ntitle: Older Policy\ndescription: older\nstatus: deprecated\nsuperseded_by: /old.md\n---\n",
            encoding="utf-8",
        )
        (root / "source.md").write_text(
            "---\ntype: POLICY\ntitle: Source Policy\ndescription: source\nx-kem-graph:\n  relations:\n    - predicate: references\n      target: /older.md\n    - predicate: references\n      target: /missing.md\n---\n\nSee [target](./new.md#section) and `[ignored](./fenced-target.md)` in code.\n\n```\n[fenced](./fenced-target.md)\n```\n",
            encoding="utf-8",
        )
        (root / "redirect-source.md").write_text(
            "---\ntype: POLICY\ntitle: Redirect Source\ndescription: redirect only\nx-kem-graph:\n  relations:\n    - predicate: references\n      target: /older.md\n---\n",
            encoding="utf-8",
        )
        (root / "fenced-target.md").write_text(
            "---\ntype: POLICY\ntitle: Fenced Target\ndescription: only reachable from code spans\n---\n",
            encoding="utf-8",
        )
        (root / "cycle-a.md").write_text(
            "---\ntype: POLICY\ntitle: Cycle A\nstatus: deprecated\nsuperseded_by: /cycle-b.md\n---\n", encoding="utf-8"
        )
        (root / "cycle-b.md").write_text(
            "---\ntype: POLICY\ntitle: Cycle B\nstatus: deprecated\nsuperseded_by: /cycle-a.md\n---\n", encoding="utf-8"
        )
        (root / "missing.md").write_text(
            "---\ntype: POLICY\ntitle: Missing Target\nstatus: deprecated\nsuperseded_by: /nope.md\n---\n", encoding="utf-8"
        )
        (root / "url.md").write_text(
            "---\ntype: POLICY\ntitle: URL Target\nstatus: deprecated\nsuperseded_by: https://example.com/x.md\n---\n", encoding="utf-8"
        )
        (root / "malformed.md").write_text(
            '---\ntype: POLICY\ntitle: Malformed Stale\ndescription: malformed\nstale_after: "not-a-date"\nx-kem-graph:\n  relations:\n    - predicate: references\n      target: /new.md\n---\n',
            encoding="utf-8",
        )
        (root / "blank-values.md").write_text(
            '---\ntype: POLICY\nstatus: []\nsuperseded_by: ""\nstale_after: ""\ndescription: blank values\n---\n',
            encoding="utf-8",
        )
        (root / "bom_null_rule.md").write_text(
            '\ufeff---\ntype: POLICY\nsuperseded_by: []\nstale_after: null\ndescription: BOM test\n---\n',
            encoding="utf-8",
        )
        (root / "null-fields.md").write_text(
            '---\ntype: POLICY\ntitle: Null Fields\nsuperseded_by: null\nstale_after: []\ndescription: null fields\n---\n',
            encoding="utf-8",
        )
        external = Path(tmp.name) / "outside.md"
        external.write_text("---\ntype: POLICY\ntitle: Outside Link\n---\n", encoding="utf-8")
        os.symlink(external, root / "linked.md")
        db_path = Path(tmp.name) / "edge.db"
        counts, inactive, warnings = okf.build_okf(db_path, SCHEMA, root)
        db = sqlite3.connect(db_path)
        try:
            names = {r[0] for r in db.execute("SELECT name FROM entities")}
            self.assertNotIn("Reserved Index", names)
            self.assertNotIn("Reserved Log", names)
            self.assertNotIn("Dot Path", names)
            self.assertNotIn("Outside Link", names)
            self.assertNotIn("Old Policy", names)
            self.assertNotIn("Older Policy", names)
            self.assertNotIn("Missing Target", names)
            self.assertNotIn("URL Target", names)
            self.assertNotIn("Cycle A", names)
            self.assertNotIn("Cycle B", names)
            self.assertEqual(
                names,
                {
                    "New Policy",
                    "Source Policy",
                    "Malformed Stale",
                    "Fenced Target",
                    "Redirect Source",
                    "blank values",
                    "bom null rule",
                    "Null Fields",
                },
            )
            self.assertFalse(any("blank-values" in w for w in warnings))
            self.assertFalse(any("bom_null_rule" in w for w in warnings))
            self.assertFalse(any("null-fields" in w for w in warnings))
            new_id = db.execute("SELECT id FROM entities WHERE name='New Policy'").fetchone()[0]
            source_id = db.execute("SELECT id FROM entities WHERE name='Source Policy'").fetchone()[0]
            redirect_id = db.execute("SELECT id FROM entities WHERE name='Redirect Source'").fetchone()[0]
            fenced_id = db.execute("SELECT id FROM entities WHERE name='Fenced Target'").fetchone()[0]
            target_ids = [
                r[0]
                for r in db.execute(
                    "SELECT target_id FROM relations WHERE source_id=? AND predicate='references'",
                    (source_id,),
                )
            ]
            self.assertEqual(target_ids, [new_id])
            self.assertNotIn(fenced_id, target_ids)
            redirect_targets = [
                r[0]
                for r in db.execute(
                    "SELECT target_id FROM relations WHERE source_id=? AND predicate='references'",
                    (redirect_id,),
                )
            ]
            self.assertEqual(redirect_targets, [new_id])
        finally:
            db.close()
        self.assertTrue(any("out-of-root" in w for w in warnings))
        self.assertTrue(any("missing" in w for w in warnings))
        proc = run(
            [sys.executable, str(GRAPH_MEMORY), "recall", "Source Policy", "--db", str(db_path), "--now", "2026-12-22T00:00:00Z"]
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("references]--> New Policy", proc.stdout)
        proc = run(
            [sys.executable, str(GRAPH_MEMORY), "recall", "Malformed Stale", "--db", str(db_path), "--now", "2026-12-22T00:00:00Z"]
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("stale — check again", proc.stdout)
        self.assertIn("Malformed Stale", proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
