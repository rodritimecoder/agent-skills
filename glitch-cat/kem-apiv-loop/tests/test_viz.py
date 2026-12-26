from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
BOARD_SCRIPT = SCRIPTS_DIR / "board.py"
VIZ_SCRIPT = SCRIPTS_DIR / "viz.py"


def run_script(script: Path, *args):
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def col_head(label: str, count: int) -> str:
    return (
        f'<span class="pc-col__title">[{label}]</span>'
        f'<span class="pc-col__count">{count}</span>'
    )


def wait_for(predicate, timeout: float = 6.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


class TestVizCLI(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.board = self.root / "demo" / "board.jsonl"

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_renders_self_contained_pi_console_terminal_kanban_with_plan(self):
        run_script(BOARD_SCRIPT, "init", str(self.board))
        run_script(BOARD_SCRIPT, "post", str(self.board), "--from", "lead", "--text", "@builder-a start slice 1")
        run_script(BOARD_SCRIPT, "done", str(self.board), "--from", "builder-a", "--summary", "slice 1 green")
        run_script(BOARD_SCRIPT, "post", str(self.board), "--from", "reviewer", "--text", "blocked on edge case")

        h2 = chr(35) * 2
        plan = self.root / "demo.md"
        plan.write_text(
            f"{h2} Slices\n- [x] 1. src/a.py — done\n- [ ] 2. src/b.py — todo\n{h2} Progress\n- ok\n",
            encoding="utf-8",
        )

        res = run_script(VIZ_SCRIPT, str(self.board), "--plan", str(plan))
        self.assertEqual(res.returncode, 0, res.stderr)
        out = self.board.parent / "board.html"
        self.assertTrue(out.is_file())
        content = out.read_text(encoding="utf-8")

        self.assertIn("--palette-ink", content)
        self.assertIn("--win-max-w", content)
        self.assertNotIn("--ink-900", content)
        self.assertIn('class="pc-win"', content)
        self.assertIn("resize: both", content)
        self.assertIn("@container (max-width: 600px)", content)
        self.assertIn("pi-console", content)
        self.assertIn("Kanban · 2 slices · 1 needs you", content)
        self.assertIn("src/a.py — done", content)
        self.assertIn("src/b.py — todo", content)
        self.assertIn(col_head("to do", 1), content)
        self.assertIn(col_head("needs you", 1), content)
        self.assertIn(col_head("doing", 0), content)
        self.assertIn(col_head("check", 1), content)
        self.assertIn("pc-mark--todo", content)
        self.assertIn("pc-mark--needs", content)
        self.assertIn("pc-mark--check", content)
        self.assertIn('style="--fill:50%"', content)
        self.assertIn("Roster</b>", content)
        self.assertIn("roster-panel", content)
        self.assertIn('class="pc-table pc-roster is-hidden"', content)
        self.assertIn("builder-a", content)
        self.assertIn("blocked on edge case", content)
        self.assertIn('data-sender="reviewer"', content)
        self.assertIn('data-blocked="1"', content)
        self.assertIn('data-done="1"', content)
        self.assertIn('id="message-panel"', content)
        self.assertIn("Message · #3 reviewer → all", content)
        self.assertIn("id=\"follow\">on</span>", content)
        self.assertIn('id="age"', content)
        self.assertIn("data-last-ts=", content)
        self.assertIn(">o</b> roster", content)
        self.assertIn(">f</b> follow", content)
        self.assertIn(">p</b> filter", content)
        self.assertIn("const LIVE_MS = 0;", content)
        self.assertNotIn("sprites.js", content)
        self.assertNotIn("Pixels", content)
        self.assertNotIn("<canvas", content)
        self.assertNotIn("cdn.jsdelivr", content)
        for tag in ("<button", "<input", "<select", "<textarea"):
            self.assertNotIn(tag, content.lower())

    def test_escapes_html_payloads_and_supports_custom_output(self):
        run_script(BOARD_SCRIPT, "init", str(self.board))
        payload = "<script>alert(1)</script>"
        run_script(BOARD_SCRIPT, "post", str(self.board), "--from", "bad<b>guy", "--text", payload)
        out = self.root / "custom.html"

        res = run_script(VIZ_SCRIPT, str(self.board), "-o", str(out))
        self.assertEqual(res.returncode, 0, res.stderr)
        content = out.read_text(encoding="utf-8")

        self.assertNotIn(payload, content)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", content)
        self.assertIn("bad&lt;b&gt;guy", content)

    def test_renders_empty_board(self):
        run_script(BOARD_SCRIPT, "init", str(self.board))
        res = run_script(VIZ_SCRIPT, str(self.board))
        self.assertEqual(res.returncode, 0, res.stderr)
        content = (self.board.parent / "board.html").read_text(encoding="utf-8")
        self.assertIn("No board messages yet.", content)
        self.assertIn("waiting for posts", content)
        self.assertIn("0/0 done", content)
        self.assertIn("Roster</b> · 0 members", content)
        self.assertIn(col_head("to do", 0), content)
        self.assertIn(col_head("needs you", 0), content)
        self.assertIn(col_head("doing", 0), content)
        self.assertIn(col_head("check", 0), content)
        self.assertIn("pc-status__dot--idle", content)
        self.assertNotIn('id="message-panel"', content)

    def test_kanban_moves_slice_cards_with_s_tags(self):
        run_script(BOARD_SCRIPT, "init", str(self.board))
        run_script(BOARD_SCRIPT, "post", str(self.board), "--from", "api", "--text", "[S1] wiring auth")
        run_script(BOARD_SCRIPT, "post", str(self.board), "--from", "reviewer", "--text", "[S2] blocked on missing test")
        h2 = chr(35) * 2
        plan = self.root / "kanban.md"
        plan.write_text(
            f"{h2} Slices\n- [ ] Slice 1: auth\n- [ ] Slice 2: tests\n- [ ] Slice 3: docs\n",
            encoding="utf-8",
        )
        res = run_script(VIZ_SCRIPT, str(self.board), "--plan", str(plan))
        self.assertEqual(res.returncode, 0, res.stderr)
        content = (self.board.parent / "board.html").read_text(encoding="utf-8")
        self.assertIn(col_head("to do", 1), content)
        self.assertIn(col_head("needs you", 1), content)
        self.assertIn(col_head("doing", 1), content)
        self.assertIn(col_head("check", 0), content)
        self.assertIn("pc-mark--doing", content)
        self.assertIn("pc-mark--needs", content)
        self.assertIn("pc-status__dot--error", content)

    def test_needs_you_counts_only_unresolved_blockers(self):
        run_script(BOARD_SCRIPT, "init", str(self.board))
        run_script(BOARD_SCRIPT, "post", str(self.board), "--from", "reviewer", "--text", "blocked on #1")
        res_open = run_script(VIZ_SCRIPT, str(self.board))
        self.assertEqual(res_open.returncode, 0, res_open.stderr)
        open_html = (self.board.parent / "board.html").read_text(encoding="utf-8")
        self.assertIn(col_head("needs you", 1), open_html)
        self.assertIn("pc-status__dot--error", open_html)

        run_script(BOARD_SCRIPT, "done", str(self.board), "--from", "reviewer", "--summary", "resolved")
        res_done = run_script(VIZ_SCRIPT, str(self.board))
        self.assertEqual(res_done.returncode, 0, res_done.stderr)
        done_html = (self.board.parent / "board.html").read_text(encoding="utf-8")
        self.assertIn(col_head("needs you", 0), done_html)
        self.assertIn(col_head("check", 1), done_html)
        self.assertIn("pc-status__dot--ok", done_html)

    def test_watch_mode_rerenders_on_board_change(self):
        run_script(BOARD_SCRIPT, "init", str(self.board))
        run_script(BOARD_SCRIPT, "post", str(self.board), "--from", "lead", "--text", "first post")
        out = self.root / "live.html"
        proc = subprocess.Popen(
            [
                sys.executable,
                str(VIZ_SCRIPT),
                str(self.board),
                "-o",
                str(out),
                "--watch",
                "--interval",
                "0.1",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            self.assertTrue(wait_for(lambda: out.is_file() and "first post" in out.read_text(encoding="utf-8")))
            first = out.read_text(encoding="utf-8")
            self.assertIn("const LIVE_MS = 100;", first)
            run_script(BOARD_SCRIPT, "post", str(self.board), "--from", "builder-a", "--text", "second post live")
            self.assertTrue(wait_for(lambda: "second post live" in out.read_text(encoding="utf-8")))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

    def test_missing_board_or_plan_exits_two(self):
        missing_board = self.root / "nope.jsonl"
        res_b = run_script(VIZ_SCRIPT, str(missing_board))
        self.assertEqual(res_b.returncode, 2)

        run_script(BOARD_SCRIPT, "init", str(self.board))
        missing_plan = self.root / "nope.md"
        res_p = run_script(VIZ_SCRIPT, str(self.board), "--plan", str(missing_plan))
        self.assertEqual(res_p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
