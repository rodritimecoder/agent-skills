from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = SKILL_ROOT / "scripts"
SCRIPT_PATH = SCRIPT_DIR / "board.py"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import board


def run_board(*args):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = board.main(list(args))
        except SystemExit as exc:
            code = exc.code
            rc = code if isinstance(code, int) else (0 if code is None else 1)
    return subprocess.CompletedProcess(
        [sys.executable, str(SCRIPT_PATH), *args],
        rc,
        out.getvalue(),
        err.getvalue(),
    )


def run_board_cli(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestBoardCLI(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.board = Path(self.tmpdir.name) / "nested" / "dir" / "board.jsonl"

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_init_creates_parents_and_is_idempotent(self):
        self.assertFalse(self.board.exists())
        res = run_board("init", str(self.board))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(self.board.exists())
        payload = json.loads(res.stdout)
        self.assertTrue(payload.get("ok"))
        self.assertEqual(payload.get("path"), str(self.board))

        post_res = run_board("post", str(self.board), "--from", "alice", "--text", "hello")
        self.assertEqual(post_res.returncode, 0, post_res.stderr)

        res2 = run_board("init", str(self.board))
        self.assertEqual(res2.returncode, 0, res2.stderr)
        read_res = run_board("read", str(self.board), "--json")
        self.assertEqual(read_res.returncode, 0, read_res.stderr)
        data = json.loads(read_res.stdout)
        self.assertEqual(data["head"], 1)
        self.assertEqual(len(data["messages"]), 1)

    def test_post_schema_monotonic_seq_mentions_and_done_flag(self):
        run_board("init", str(self.board))

        res1 = run_board(
            "post",
            str(self.board),
            "--from",
            "alice",
            "--text",
            "Ping @Bob @ALICE @bob @team-1 @All",
        )
        self.assertEqual(res1.returncode, 0, res1.stderr)
        m1 = json.loads(res1.stdout)
        self.assertEqual(m1["seq"], 1)
        self.assertIsInstance(m1["ts"], str)
        self.assertTrue(m1["ts"])
        self.assertEqual(m1["agent"], "alice")
        self.assertIs(m1["done"], False)
        self.assertEqual(m1["text"], "Ping @Bob @ALICE @bob @team-1 @All")
        self.assertIsInstance(m1["mentions"], list)
        self.assertEqual(set(m1["mentions"]), {"bob", "alice", "team-1", "all"})
        self.assertEqual(len(m1["mentions"]), 4)
        for mention in m1["mentions"]:
            self.assertEqual(mention, mention.lower())

        res2 = run_board(
            "post",
            str(self.board),
            "--from",
            "bob",
            "--text",
            "[DONE] finished slice",
        )
        self.assertEqual(res2.returncode, 0, res2.stderr)
        m2 = json.loads(res2.stdout)
        self.assertEqual(m2["seq"], 2)
        self.assertEqual(m2["agent"], "bob")
        self.assertIs(m2["done"], True)
        self.assertEqual(m2["mentions"], [])

    def test_done_defaults_and_custom_values(self):
        run_board("init", str(self.board))

        res1 = run_board("done", str(self.board))
        self.assertEqual(res1.returncode, 0, res1.stderr)
        m1 = json.loads(res1.stdout)
        self.assertEqual(m1["seq"], 1)
        self.assertEqual(m1["agent"], "lead")
        self.assertEqual(m1["text"], "[done]")
        self.assertIs(m1["done"], True)

        res2 = run_board(
            "done",
            str(self.board),
            "--from",
            "worker-a",
            "--summary",
            "all checks green",
        )
        self.assertEqual(res2.returncode, 0, res2.stderr)
        m2 = json.loads(res2.stdout)
        self.assertEqual(m2["seq"], 2)
        self.assertEqual(m2["agent"], "worker-a")
        self.assertEqual(m2["text"], "[done] all checks green")
        self.assertIs(m2["done"], True)

        res3 = run_board("done", str(self.board), "--from", "worker-b")
        self.assertEqual(res3.returncode, 0, res3.stderr)
        m3 = json.loads(res3.stdout)
        self.assertEqual(m3["seq"], 3)
        self.assertEqual(m3["agent"], "worker-b")
        self.assertEqual(m3["text"], "[done]")
        self.assertIs(m3["done"], True)

    def test_read_filters_since_mentions_limit_and_plain_output(self):
        run_board("init", str(self.board))
        run_board("post", str(self.board), "--from", "coord", "--text", "@Alice task 1")
        run_board("post", str(self.board), "--from", "coord", "--text", "@bob task 2")
        run_board("post", str(self.board), "--from", "coord", "--text", "@ALL sync now")
        run_board("post", str(self.board), "--from", "alice", "--text", "@bob reply")
        run_board("post", str(self.board), "--from", "coord", "--text", "@alice task 3")

        all_res = run_board("read", str(self.board), "--json")
        self.assertEqual(all_res.returncode, 0, all_res.stderr)
        all_data = json.loads(all_res.stdout)
        self.assertEqual(all_data["head"], 5)
        self.assertEqual([m["seq"] for m in all_data["messages"]], [1, 2, 3, 4, 5])

        since_res = run_board("read", str(self.board), "--since", "2", "--json")
        self.assertEqual(since_res.returncode, 0, since_res.stderr)
        since_data = json.loads(since_res.stdout)
        self.assertEqual(since_data["head"], 5)
        self.assertEqual([m["seq"] for m in since_data["messages"]], [3, 4, 5])

        since_head_res = run_board("read", str(self.board), "--since", "5", "--json")
        self.assertEqual(since_head_res.returncode, 0, since_head_res.stderr)
        since_head_data = json.loads(since_head_res.stdout)
        self.assertEqual(since_head_data["head"], 5)
        self.assertEqual(since_head_data["messages"], [])

        mentions_res = run_board("read", str(self.board), "--mentions", "aLiCe", "--json")
        self.assertEqual(mentions_res.returncode, 0, mentions_res.stderr)
        mentions_data = json.loads(mentions_res.stdout)
        self.assertEqual(mentions_data["head"], 5)
        self.assertEqual([m["seq"] for m in mentions_data["messages"]], [1, 3, 5])

        limit_res = run_board("read", str(self.board), "--since", "1", "--limit", "2", "--json")
        self.assertEqual(limit_res.returncode, 0, limit_res.stderr)
        limit_data = json.loads(limit_res.stdout)
        self.assertEqual(limit_data["head"], 5)
        self.assertEqual([m["seq"] for m in limit_data["messages"]], [2, 3])

        plain_res = run_board("read", str(self.board), "--since", "4")
        self.assertEqual(plain_res.returncode, 0, plain_res.stderr)
        self.assertIn("#5 @coord: @alice task 3", plain_res.stdout)

    def test_status_empty_populated_and_plain_output(self):
        run_board("init", str(self.board))

        empty_res = run_board("status", str(self.board), "--json")
        self.assertEqual(empty_res.returncode, 0, empty_res.stderr)
        empty_data = json.loads(empty_res.stdout)
        self.assertEqual(empty_data["head"], 0)
        self.assertEqual(empty_data["total"], 0)
        self.assertEqual(empty_data["agents"], [])

        run_board("post", str(self.board), "--from", "zoe", "--text", "working")
        run_board("done", str(self.board), "--from", "amy", "--summary", "shipped")
        run_board("post", str(self.board), "--from", "amy", "--text", "follow-up note")

        res = run_board("status", str(self.board), "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["head"], 3)
        self.assertEqual(data["total"], 3)
        self.assertEqual([a["agent"] for a in data["agents"]], ["amy", "zoe"])

        by_agent = {a["agent"]: a for a in data["agents"]}
        self.assertEqual(by_agent["amy"]["last_seq"], 3)
        self.assertIsInstance(by_agent["amy"]["last_ts"], str)
        self.assertTrue(by_agent["amy"]["last_ts"])
        self.assertIs(by_agent["amy"]["done"], True)

        self.assertEqual(by_agent["zoe"]["last_seq"], 1)
        self.assertIsInstance(by_agent["zoe"]["last_ts"], str)
        self.assertTrue(by_agent["zoe"]["last_ts"])
        self.assertIs(by_agent["zoe"]["done"], False)

        plain_res = run_board("status", str(self.board))
        self.assertEqual(plain_res.returncode, 0, plain_res.stderr)
        self.assertIn("amy", plain_res.stdout)
        self.assertIn("zoe", plain_res.stdout)

    def test_missing_file_exits_two_for_read_and_status(self):
        missing = Path(self.tmpdir.name) / "does-not-exist.jsonl"

        read_res = run_board_cli("read", str(missing), "--json")
        self.assertEqual(read_res.returncode, 2)

        status_res = run_board("status", str(missing), "--json")
        self.assertEqual(status_res.returncode, 2)

    def test_concurrent_writes_produce_contiguous_unique_seqs(self):
        run_board("init", str(self.board))
        count = 12

        def worker(idx):
            return run_board_cli(
                "post",
                str(self.board),
                "--from",
                f"agent-{idx}",
                "--text",
                f"concurrent message {idx} @lead",
            )

        with ThreadPoolExecutor(max_workers=count) as pool:
            results = list(pool.map(worker, range(count)))

        for res in results:
            self.assertEqual(res.returncode, 0, res.stderr)

        raw_lines = [line for line in self.board.read_text(encoding="utf-8").splitlines() if line]
        self.assertEqual(len(raw_lines), count)

        parsed = [json.loads(line) for line in raw_lines]
        seqs = [entry["seq"] for entry in parsed]
        self.assertEqual(sorted(seqs), list(range(1, count + 1)))
        self.assertEqual(len(set(seqs)), count)

        agents = {entry["agent"] for entry in parsed}
        self.assertEqual(agents, {f"agent-{i}" for i in range(count)})

        status_res = run_board("status", str(self.board), "--json")
        self.assertEqual(status_res.returncode, 0, status_res.stderr)
        status_data = json.loads(status_res.stdout)
        self.assertEqual(status_data["head"], count)
        self.assertEqual(status_data["total"], count)

    def test_watch_once_with_and_without_plan_and_missing_files(self):
        missing = Path(self.tmpdir.name) / "missing.jsonl"
        res_missing = run_board("watch", str(missing), "--once")
        self.assertEqual(res_missing.returncode, 2)

        run_board("init", str(self.board))
        run_board("post", str(self.board), "--from", "lead", "--text", "@dev start")
        run_board("done", str(self.board), "--from", "dev", "--summary", "ok")

        res_plain = run_board("watch", str(self.board), "--once")
        self.assertEqual(res_plain.returncode, 0, res_plain.stderr)
        self.assertIn("head: 2", res_plain.stdout)
        self.assertIn("@dev[done:2]", res_plain.stdout)
        self.assertIn("@lead[active:1]", res_plain.stdout)
        self.assertNotIn("slices:", res_plain.stdout)

        plan_missing = Path(self.tmpdir.name) / "missing.md"
        res_plan_missing = run_board("watch", str(self.board), "--plan", str(plan_missing), "--once")
        self.assertEqual(res_plan_missing.returncode, 2)

        h2 = chr(35) * 2
        plan = Path(self.tmpdir.name) / "plan.md"
        plan.write_text(
            f"{h2} Slices\n- [x] 1. a.py — done\n- [ ] 2. b.py — next\n{h2} Progress\n- note\n",
            encoding="utf-8",
        )
        res_with_plan = run_board("watch", str(self.board), "--plan", str(plan), "--once")
        self.assertEqual(res_with_plan.returncode, 0, res_with_plan.stderr)
        self.assertIn("slices: 1/2 done", res_with_plan.stdout)
        self.assertIn("[x] 1. a.py — done", res_with_plan.stdout)
        self.assertIn("[ ] 2. b.py — next", res_with_plan.stdout)

    def test_mentions_ignore_emails_and_reject_empty_inputs(self):
        run_board("init", str(self.board))
        bad_text = run_board("post", str(self.board), "--from", "s1", "--text", "   ")
        self.assertEqual(bad_text.returncode, 2)
        bad_from = run_board("post", str(self.board), "--from", "   ", "--text", "hi")
        self.assertEqual(bad_from.returncode, 2)

        posted = run_board(
            "post",
            str(self.board),
            "--from",
            "s1",
            "--text",
            "@Verifier mail=user@example.com dup @verifier",
        )
        self.assertEqual(posted.returncode, 0, posted.stderr)
        entry = json.loads(posted.stdout)
        self.assertEqual(entry["mentions"], ["verifier"])

        status = json.loads(run_board("status", str(self.board), "--json").stdout)
        self.assertEqual(status["unanswered_total"], 1)
        self.assertEqual(status["waiting_on"], ["verifier"])
        plain = run_board("status", str(self.board)).stdout
        self.assertIn("waiting_on: @verifier", plain)

    def test_bounded_read_max_chars_and_all(self):
        run_board("init", str(self.board))
        for i in range(1, 26):
            res = run_board("post", str(self.board), "--from", "s1", "--text", f"msg {i}")
            self.assertEqual(res.returncode, 0, res.stderr)

        default_tail = json.loads(run_board("read", str(self.board), "--json").stdout)
        self.assertTrue(default_tail["truncated"])
        self.assertEqual(default_tail["matched"], 25)
        self.assertEqual(len(default_tail["messages"]), 20)
        self.assertEqual(default_tail["messages"][0]["seq"], 6)
        self.assertEqual(default_tail["messages"][-1]["seq"], 25)

        full = json.loads(run_board("read", str(self.board), "--all", "--json").stdout)
        self.assertFalse(full["truncated"])
        self.assertEqual(len(full["messages"]), 25)

        capped = run_board("read", str(self.board), "--max-chars", "80")
        self.assertEqual(capped.returncode, 0, capped.stderr)
        self.assertIn("truncated", capped.stdout)

        bad_since = run_board("read", str(self.board), "--since", "-1")
        self.assertEqual(bad_since.returncode, 2)
        bad_chars = run_board("read", str(self.board), "--max-chars", "0")
        self.assertEqual(bad_chars.returncode, 2)

    def test_stall_detector_and_fail_closed_symlink_corrupt_jsonl(self):
        h2 = chr(35) * 2
        plan = Path(self.tmpdir.name) / "plan.md"
        plan.write_text(f"{h2} Slices\n- [ ] 1. src/a.py\n", encoding="utf-8")

        missing_plan = Path(self.tmpdir.name) / "missing.md"
        run_board("init", str(self.board))
        bad_plan = run_board("stall", str(self.board), "--plan", str(missing_plan))
        self.assertEqual(bad_plan.returncode, 2)

        empty_stall = run_board("stall", str(self.board), "--json")
        self.assertEqual(empty_stall.returncode, 0, empty_stall.stderr)
        self.assertTrue(json.loads(empty_stall.stdout)["dormant"])

        run_board("post", str(self.board), "--from", "lead", "--text", "@s1 start")
        run_board("post", str(self.board), "--from", "s1", "--text", "@reviewer [done] green")
        unans = run_board("stall", str(self.board), "--plan", str(plan), "--json")
        self.assertEqual(unans.returncode, 1)
        self.assertTrue(
            any(f["kind"] == "unanswered_mention" and f["target"] == "reviewer" for f in json.loads(unans.stdout)["findings"])
        )

        run_board("done", str(self.board), "--from", "reviewer", "--summary", "verified")
        unaddr = run_board("stall", str(self.board), "--plan", str(plan), "--json")
        self.assertEqual(unaddr.returncode, 1)
        self.assertTrue(any(f["kind"] == "unaddressed_result" for f in json.loads(unaddr.stdout)["findings"]))

        run_board("done", str(self.board), "--from", "lead", "--summary", "shipped")
        dormant = run_board("stall", str(self.board), "--plan", str(plan), "--json")
        self.assertEqual(dormant.returncode, 0, dormant.stderr)
        self.assertTrue(json.loads(dormant.stdout)["dormant"])

        reply_done_board = Path(self.tmpdir.name) / "reply-done.jsonl"
        self.assertEqual(run_board("init", str(reply_done_board), "--json").returncode, 0)
        self.assertEqual(
            run_board("post", str(reply_done_board), "--from", "lead", "--text", "@s1 start", "--json").returncode,
            0,
        )
        self.assertEqual(
            run_board("post", str(reply_done_board), "--from", "s1", "--text", "@lead [done] green", "--json").returncode,
            0,
        )
        reply_stall = run_board("stall", str(reply_done_board), "--json")
        self.assertEqual(reply_stall.returncode, 1)
        reply_findings = json.loads(reply_stall.stdout)["findings"]
        self.assertFalse(any(f["kind"] == "circular_wait" for f in reply_findings), reply_findings)
        self.assertTrue(
            any(f["kind"] == "unanswered_mention" and f["target"] == "lead" for f in reply_findings),
            reply_findings,
        )
        self.assertEqual(
            run_board("done", str(reply_done_board), "--from", "lead", "--summary", "merged", "--json").returncode,
            0,
        )
        self.assertTrue(json.loads(run_board("stall", str(reply_done_board), "--json").stdout)["dormant"])

        cycle_board = Path(self.tmpdir.name) / "cycle.jsonl"
        run_board("init", str(cycle_board))
        run_board("post", str(cycle_board), "--from", "s1", "--text", "@reviewer check")
        run_board("post", str(cycle_board), "--from", "reviewer", "--text", "@s1 clarify")
        cyc = run_board("stall", str(cycle_board), "--json")
        self.assertEqual(cyc.returncode, 1)
        self.assertTrue(any(f["kind"] == "circular_wait" for f in json.loads(cyc.stdout)["findings"]))

        idle_board = Path(self.tmpdir.name) / "idle.jsonl"
        run_board("init", str(idle_board))
        run_board("post", str(idle_board), "--from", "lead", "--text", "working")
        idle = run_board("stall", str(idle_board), "--plan", str(plan), "--json")
        self.assertEqual(idle.returncode, 1)
        self.assertTrue(any(f["kind"] == "idle_unfinished" for f in json.loads(idle.stdout)["findings"]))

        self.board.write_text("{not-json\n", encoding="utf-8")
        corrupt = run_board("status", str(self.board))
        self.assertEqual(corrupt.returncode, 1)
        self.assertIn("corrupt JSONL", corrupt.stderr)

        self.board.unlink()
        outside = Path(self.tmpdir.name) / "outside.jsonl"
        outside.write_text("", encoding="utf-8")
        self.board.symlink_to(outside)
        sym = run_board("read", str(self.board))
        self.assertEqual(sym.returncode, 1)
        self.assertIn("symlink", sym.stderr)

    def test_library_api_normalize_summary_and_state_stall(self):
        sys.path.insert(0, str(SCRIPT_PATH.parent))
        try:
            import board
        finally:
            sys.path.pop(0)

        self.assertEqual(board.normalize_agent("@S1-Auth"), "s1-auth")
        with self.assertRaises(board.BoardError):
            board.normalize_agent("bad name!")

        lib_board = Path(self.tmpdir.name) / "lib.jsonl"
        board.init_board(lib_board)
        rec = board.append_message(lib_board, "@S1-Auth", "@Verifier ready")
        self.assertEqual(rec["agent"], "s1-auth")
        self.assertEqual(rec["mentions"], ["verifier"])
        self.assertEqual(
            board.board_summary_line(lib_board, {"slices": [{"id": 1, "status": "in_progress", "owner": "s1-auth"}]}),
            "board: head=1 agents=1 unanswered=1 (stalled)",
        )
        cap = board.detect_stall(
            lib_board,
            {"repairCapReached": True, "slices": [{"id": 1, "status": "failed", "repairCapReached": True}]},
        )
        self.assertTrue(cap["stalled"])
        self.assertTrue(any(f["kind"] == "repair_cap" for f in cap["findings"]))


if __name__ == "__main__":
    unittest.main()
