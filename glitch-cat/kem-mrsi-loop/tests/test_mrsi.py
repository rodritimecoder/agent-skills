"""Tests for glitch-cat/kem-mrsi-loop/scripts/mrsi.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mrsi.py"


def run_mrsi(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


class MrsiTests(unittest.TestCase):
    def test_measure_rank_and_text_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "mrsi.jsonl"
            work = Path(tmp) / "work"
            work.mkdir()
            check_cmd = f"{sys.executable} -c 'import sys; sys.exit(0)'"

            slow = run_mrsi(
                "--json",
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "slow-step",
                "--freq",
                "1",
                "--repeat",
                "2",
                "--cwd",
                str(work),
                "--target",
                "demo",
                "--check",
                check_cmd,
                "--check-timeout",
                "5",
                "--",
                sys.executable,
                "-c",
                "import os, time; assert os.getcwd().endswith('work'); time.sleep(0.05); print('ok')",
            )
            self.assertEqual(slow.returncode, 0, slow.stderr)
            slow_data = json.loads(slow.stdout)
            self.assertTrue(slow_data["ok"])
            self.assertGreaterEqual(slow_data["median_ms"], 35.0)
            self.assertEqual(len(slow_data["stdout_sha256"]), 64)
            self.assertEqual(slow_data["target"], "demo")
            self.assertEqual(slow_data["check"], check_cmd)
            self.assertEqual(slow_data["score"], round(slow_data["median_ms"] * 1, 3))
            self.assertTrue(slow_data["output_stable"])

            frequent = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "freq-step",
                "--freq",
                "10",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.02)",
            )
            self.assertEqual(frequent.returncode, 0, frequent.stderr)
            freq_data = json.loads(frequent.stdout)
            self.assertEqual(freq_data["score"], round(freq_data["median_ms"] * 10, 3))

            unstable = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "unstable",
                "--repeat",
                "2",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; print(time.time_ns())",
            )
            self.assertEqual(unstable.returncode, 0, unstable.stderr)
            self.assertFalse(json.loads(unstable.stdout)["output_stable"])

            ranked = run_mrsi("rank", "--ledger", str(ledger), "--json")
            self.assertEqual(ranked.returncode, 0, ranked.stderr)
            rank_data = json.loads(ranked.stdout)
            self.assertEqual(rank_data["count"], 3)
            self.assertEqual(rank_data["rows"][0]["step"], "freq-step")
            self.assertAlmostEqual(sum(row["share_pct"] for row in rank_data["rows"]), 100.0, delta=0.2)

            top1 = json.loads(run_mrsi("rank", "--ledger", str(ledger), "--top", "1", "--json").stdout)
            self.assertEqual(top1["count"], 1)
            self.assertEqual(top1["rows"][0]["step"], "freq-step")

            table = run_mrsi("rank", "--ledger", str(ledger))
            self.assertEqual(table.returncode, 0, table.stderr)
            self.assertIn("RANK", table.stdout)
            self.assertIn("freq-step", table.stdout)

            md = run_mrsi("rank", "--ledger", str(ledger), "--format", "md")
            self.assertEqual(md.returncode, 0, md.stderr)
            self.assertIn("| Rank | Step |", md.stdout)
            self.assertIn("`freq-step`", md.stdout)

            text_measure = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "plain",
                "--",
                sys.executable,
                "-c",
                "pass",
            )
            self.assertEqual(text_measure.returncode, 0, text_measure.stderr)
            self.assertTrue(text_measure.stdout.startswith("OK: plain"))

    def test_failed_measure_does_not_poison_baseline_or_rank(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "mrsi.jsonl"

            good = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "svc",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.08)",
            )
            self.assertEqual(good.returncode, 0, good.stderr)
            good_ms = json.loads(good.stdout)["median_ms"]

            crash = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "svc",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import sys; sys.exit(1)",
            )
            self.assertEqual(crash.returncode, 1)

            timed_out = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "svc",
                "--timeout",
                "0.05",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(1.0)",
            )
            self.assertEqual(timed_out.returncode, 1)
            to_data = json.loads(timed_out.stdout)
            self.assertEqual(to_data["exit_code"], 124)
            self.assertFalse(to_data["output_stable"])

            ranked = json.loads(run_mrsi("rank", "--ledger", str(ledger), "--json").stdout)
            self.assertEqual(ranked["count"], 1)
            self.assertAlmostEqual(ranked["rows"][0]["median_ms"], good_ms, places=2)

            all_rows = json.loads(run_mrsi("rank", "--ledger", str(ledger), "--all", "--json").stdout)
            self.assertEqual(all_rows["count"], 3)

            kept = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "svc",
                "--min-gain-pct",
                "20",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.005)",
            )
            self.assertEqual(kept.returncode, 0, kept.stderr)
            self.assertAlmostEqual(json.loads(kept.stdout)["baseline_ms"], good_ms, places=2)

    def test_gate_frozen_check_keep_discard_and_plateau(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "mrsi.jsonl"
            ok_check = f"{sys.executable} -c 'import sys; sys.exit(0)'"
            bad_check = f"{sys.executable} -c 'import sys; sys.exit(1)'"

            missing = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "target",
                "--",
                sys.executable,
                "-c",
                "pass",
            )
            self.assertEqual(missing.returncode, 2)
            self.assertFalse(Path(f"{ledger}.lock").exists())

            base = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "target",
                "--repeat",
                "2",
                "--check",
                ok_check,
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.08)",
            )
            self.assertEqual(base.returncode, 0, base.stderr)
            base_ms = json.loads(base.stdout)["median_ms"]

            missing_check = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "target",
                "--json",
                "--",
                sys.executable,
                "-c",
                "pass",
            )
            self.assertEqual(missing_check.returncode, 2)
            self.assertIn("frozen --check mismatch", json.loads(missing_check.stdout)["error"])

            altered_check = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "target",
                "--check",
                bad_check,
                "--json",
                "--",
                sys.executable,
                "-c",
                "pass",
            )
            self.assertEqual(altered_check.returncode, 2)

            reg = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "target",
                "--patience",
                "2",
                "--check",
                ok_check,
                "--json",
                "--",
                sys.executable,
                "-c",
                "import sys; sys.exit(1)",
            )
            self.assertEqual(reg.returncode, 1)
            reg_data = json.loads(reg.stdout)
            self.assertEqual(reg_data["decision"], "discard")
            self.assertEqual(reg_data["reason"], "regression")
            self.assertEqual(reg_data["round"], 1)
            self.assertEqual(reg_data["consecutive_discards"], 1)
            self.assertFalse(reg_data["plateau"])

            nogain = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "target",
                "--patience",
                "2",
                "--min-gain-pct",
                "10",
                "--check",
                ok_check,
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.11)",
            )
            self.assertEqual(nogain.returncode, 1)
            nogain_data = json.loads(nogain.stdout)
            self.assertEqual(nogain_data["decision"], "discard")
            self.assertEqual(nogain_data["reason"], "no_gain")
            self.assertEqual(nogain_data["round"], 2)
            self.assertEqual(nogain_data["consecutive_discards"], 2)
            self.assertTrue(nogain_data["plateau"])

            kept = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "target",
                "--patience",
                "2",
                "--min-gain-pct",
                "10",
                "--check",
                ok_check,
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.005)",
            )
            self.assertEqual(kept.returncode, 0, kept.stderr)
            self.assertTrue(kept.stdout.startswith("KEEP (faster): target"))

            all_rows = json.loads(run_mrsi("rank", "--ledger", str(ledger), "--all", "--json").stdout)
            self.assertEqual(all_rows["count"], 4)
            latest = json.loads(run_mrsi("rank", "--ledger", str(ledger), "--json").stdout)["rows"][0]
            self.assertLess(latest["median_ms"], base_ms)

            lines = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
            kept_record = lines[-1]
            self.assertAlmostEqual(kept_record["baseline_ms"], base_ms, places=2)
            self.assertEqual(kept_record["round"], 3)
            self.assertEqual(kept_record["consecutive_discards"], 0)
            self.assertIn("score", kept_record)
            self.assertIn("median_ms", kept_record)

    def test_gate_max_rounds_reset_and_wobble(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "mrsi.jsonl"
            toggle = Path(tmp) / "toggle"
            toggle.write_text("0", encoding="utf-8")

            noisy = (
                "import pathlib, time; "
                f"p = pathlib.Path({str(toggle)!r}); "
                "v = p.read_text(); "
                "p.write_text('1' if v == '0' else '0'); "
                "time.sleep(0.005 if v == '0' else 0.08)"
            )
            base = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "noisy",
                "--repeat",
                "2",
                "--wobble-pct",
                "10",
                "--json",
                "--",
                sys.executable,
                "-c",
                noisy,
            )
            self.assertEqual(base.returncode, 0, base.stderr)
            self.assertTrue(json.loads(base.stdout)["wobble"])

            blocked = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "noisy",
                "--max-rounds",
                "1",
                "--min-gain-pct",
                "1",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.02)",
            )
            self.assertEqual(blocked.returncode, 1)
            self.assertEqual(json.loads(blocked.stdout)["reason"], "wobble")

            lines_before = len(ledger.read_text(encoding="utf-8").splitlines())
            capped = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "noisy",
                "--max-rounds",
                "1",
                "--patience",
                "2",
                "--",
                sys.executable,
                "-c",
                "pass",
            )
            self.assertEqual(capped.returncode, 1)
            self.assertTrue(capped.stdout.startswith("STOP (max_rounds): noisy round=1/1"))
            self.assertNotIn("PLATEAU", capped.stdout)
            self.assertEqual(len(ledger.read_text(encoding="utf-8").splitlines()), lines_before)

            new_base = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "noisy",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.08)",
            )
            self.assertEqual(new_base.returncode, 0, new_base.stderr)
            after_reset = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "noisy",
                "--max-rounds",
                "1",
                "--min-gain-pct",
                "20",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.005)",
            )
            self.assertEqual(after_reset.returncode, 0, after_reset.stderr)
            self.assertEqual(json.loads(after_reset.stdout)["round"], 1)

            allowed = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "wobble-ok",
                "--repeat",
                "2",
                "--wobble-pct",
                "10",
                "--",
                sys.executable,
                "-c",
                noisy,
            )
            self.assertEqual(allowed.returncode, 0, allowed.stderr)
            forced_keep = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "wobble-ok",
                "--allow-wobble",
                "--min-gain-pct",
                "1",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.005)",
            )
            self.assertEqual(forced_keep.returncode, 0, forced_keep.stderr)
            self.assertEqual(json.loads(forced_keep.stdout)["decision"], "keep")

    def test_ingest_enveloped_and_flat_kem_observe_payloads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "agent.jsonl"

            flat_sessions = {
                "ok": True,
                "sessions": [
                    {
                        "sessionId": None,
                        "durationMs": 200,
                        "traceCount": 4,
                        "usage": {"total": 0},
                        "errorCount": 0,
                        "toolCount": 3,
                    }
                ],
            }
            res1 = run_mrsi("ingest", "--ledger", str(ledger), "--from", "-", stdin=json.dumps(flat_sessions))
            self.assertEqual(res1.returncode, 0, res1.stderr)
            self.assertIn("ingested 1 step(s)", res1.stdout)

            show = {
                "command": "show",
                "data": {
                    "trace": {
                        "rootSpanId": "root1",
                        "spans": [
                            {"spanId": "root1", "parentSpanId": None, "kind": "turn", "name": "pi.turn", "durationMs": 400, "error": ""},
                            {"spanId": "t1", "parentSpanId": "root1", "kind": "tool", "toolName": "read", "durationMs": 40, "tokens": 100, "error": None},
                            {"spanId": "t2", "parentSpanId": "root1", "kind": "tool", "toolName": "read", "durationMs": 60, "tokens": 150, "error": False},
                            {"spanId": "g1", "parentSpanId": "root1", "kind": "generation", "name": "gen", "durationMs": 300, "tokens": 900, "error": None},
                        ],
                    }
                },
            }
            res2 = run_mrsi("ingest", "--ledger", str(ledger), "--from", "-", "--json", stdin=json.dumps(show))
            self.assertEqual(res2.returncode, 0, res2.stderr)
            self.assertEqual(json.loads(res2.stdout)["ingested"], 2)

            flat_mcp = {
                "ok": True,
                "groups": {
                    "github": {
                        "calls": 3,
                        "search": 1,
                        "help": 0,
                        "lifecycle": 0,
                        "errors": 0,
                        "totalDurationMs": 900,
                        "p50LatencyMs": 120,
                        "maxLatencyMs": 500,
                    },
                    "docs": {
                        "calls": 0,
                        "search": 2,
                        "help": 1,
                        "lifecycle": 0,
                        "errors": 0,
                        "totalDurationMs": 90,
                        "p50LatencyMs": None,
                        "maxLatencyMs": None,
                    },
                    "empty": {
                        "calls": 0,
                        "search": 0,
                        "help": 0,
                        "lifecycle": 0,
                        "errors": 0,
                        "totalDurationMs": 0,
                        "p50LatencyMs": None,
                    },
                },
            }
            res3 = run_mrsi("ingest", "--ledger", str(ledger), "--from", "-", "--json", stdin=json.dumps(flat_mcp))
            self.assertEqual(res3.returncode, 0, res3.stderr)
            self.assertEqual(json.loads(res3.stdout)["ingested"], 2)

            flat_episodes = {
                "ok": True,
                "episodes": [
                    {"skill": None, "anchor": "whole-turn", "durationMs": 120, "tokens": 500, "errors": 0},
                    {"skill": None, "anchor": "whole-turn", "durationMs": 180, "tokens": 700, "errors": 1},
                ],
            }
            res4 = run_mrsi("ingest", "--ledger", str(ledger), "--from", "-", "--json", stdin=json.dumps(flat_episodes))
            self.assertEqual(res4.returncode, 0, res4.stderr)

            ranked = json.loads(run_mrsi("rank", "--ledger", str(ledger), "--json").stdout)
            rows = {row["step"]: row for row in ranked["rows"]}
            self.assertNotIn("turn:pi.turn", rows)
            self.assertNotIn("mcp:empty", rows)
            self.assertEqual(rows["session:none"]["score"], 200.0)
            self.assertEqual(rows["session:none"]["tokens"], 0)
            self.assertEqual(rows["tool:read"]["median_ms"], 50.0)
            self.assertEqual(rows["tool:read"]["frequency"], 2)
            self.assertEqual(rows["tool:read"]["tokens"], 250)
            self.assertTrue(rows["tool:read"]["ok"])
            self.assertEqual(rows["mcp:github"]["median_ms"], 120.0)
            self.assertEqual(rows["mcp:github"]["frequency"], 3)
            self.assertEqual(rows["mcp:github"]["score"], 360.0)
            self.assertEqual(rows["mcp:docs"]["median_ms"], 30.0)
            self.assertEqual(rows["mcp:docs"]["frequency"], 3)
            self.assertNotIn("episode:whole-turn", rows)

            all_rows = {row["step"]: row for row in json.loads(run_mrsi("rank", "--ledger", str(ledger), "--all", "--json").stdout)["rows"]}
            self.assertEqual(all_rows["episode:whole-turn"]["median_ms"], 150.0)
            self.assertFalse(all_rows["episode:whole-turn"]["ok"])

            input_file = Path(tmp) / "in.json"
            input_file.write_text(json.dumps(flat_mcp), encoding="utf-8")
            link = Path(tmp) / "in-link.json"
            os.symlink(input_file, link)
            sym_in = run_mrsi("ingest", "--ledger", str(ledger), "--from", str(link))
            self.assertEqual(sym_in.returncode, 1)

            bad = run_mrsi("ingest", "--ledger", str(ledger), "--from", "-", stdin=json.dumps({"command": "nope", "data": {}}))
            self.assertEqual(bad.returncode, 2)

            nan_in = run_mrsi("ingest", "--ledger", str(ledger), "--from", "-", stdin='{"calls": 1, "totalDurationMs": NaN}')
            self.assertEqual(nan_in.returncode, 2)

            flat_mcp_total = run_mrsi("ingest", "--ledger", str(ledger), "--from", "-", "--json", stdin=json.dumps({"calls": 2, "totalDurationMs": 80, "p50LatencyMs": 35, "errors": 0}))
            self.assertEqual(flat_mcp_total.returncode, 0, flat_mcp_total.stderr)
            self.assertEqual(json.loads(flat_mcp_total.stdout)["steps"], ["mcp:total"])

            nan_ledger = Path(tmp) / "nan.jsonl"
            nan_ledger.write_text('{"kind":"measure","step":"s","median_ms":1,"frequency":1,"tokens":NaN,"ok":true}\n', encoding="utf-8")
            nan_rank = run_mrsi("rank", "--ledger", str(nan_ledger), "--json")
            self.assertEqual(nan_rank.returncode, 1)
            self.assertFalse(json.loads(nan_rank.stdout)["ok"])

            no_root_id = {
                "trace": {
                    "spans": [
                        {"parentSpanId": None, "kind": "turn", "name": "root", "durationMs": 50},
                        {"parentSpanId": "r", "kind": "tool", "toolName": "grep", "durationMs": 20},
                    ]
                }
            }
            no_root_res = run_mrsi("ingest", "--ledger", str(Path(tmp) / "noroot.jsonl"), "--from", "-", "--json", stdin=json.dumps(no_root_id))
            self.assertEqual(no_root_res.returncode, 0, no_root_res.stderr)
            self.assertEqual(json.loads(no_root_res.stdout)["steps"], ["tool:grep"])

    def test_concurrent_measures_serialize_under_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "serial.jsonl"
            log = Path(tmp) / "events.log"
            writer = (
                "import pathlib, time; "
                f"p = pathlib.Path({str(log)!r}); "
                "p.open('a').write('S\\n'); "
                "time.sleep(0.12); "
                "p.open('a').write('E\\n')"
            )
            with subprocess.Popen(
                [sys.executable, str(SCRIPT), "measure", "--ledger", str(ledger), "--step", "a", "--", sys.executable, "-c", writer],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ) as p1, subprocess.Popen(
                [sys.executable, str(SCRIPT), "measure", "--ledger", str(ledger), "--step", "b", "--", sys.executable, "-c", writer],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ) as p2:
                _, err1 = p1.communicate(timeout=10)
                _, err2 = p2.communicate(timeout=10)
                self.assertEqual(p1.returncode, 0, err1)
                self.assertEqual(p2.returncode, 0, err2)
            self.assertEqual(log.read_text(encoding="utf-8").splitlines(), ["S", "E", "S", "E"])

    def test_rejects_corrupt_symlink_and_invalid_inputs_without_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "bad.jsonl"
            ledger.write_text("{not-json}\n", encoding="utf-8")
            corrupt = run_mrsi("rank", "--ledger", str(ledger), "--json")
            self.assertEqual(corrupt.returncode, 1)
            self.assertIn("bad.jsonl:1", corrupt.stdout)

            nondict = Path(tmp) / "list.jsonl"
            nondict.write_text("[1,2,3]\n", encoding="utf-8")
            self.assertEqual(run_mrsi("rank", "--ledger", str(nondict)).returncode, 1)

            target = Path(tmp) / "real.jsonl"
            target.write_text("", encoding="utf-8")
            link = Path(tmp) / "link.jsonl"
            os.symlink(target, link)
            self.assertEqual(run_mrsi("rank", "--ledger", str(link)).returncode, 1)
            self.assertEqual(run_mrsi("measure", "--ledger", str(link), "--step", "x", "--", sys.executable, "-c", "pass").returncode, 1)
            self.assertFalse(Path(f"{link}.lock").exists())

            fresh = Path(tmp) / "fresh.jsonl"
            self.assertEqual(run_mrsi("measure", "--ledger", str(fresh), "--step", "x", "--repeat", "0", "--", sys.executable, "-c", "pass").returncode, 2)
            self.assertEqual(run_mrsi("measure", "--ledger", str(fresh), "--step", "x", "--wobble-pct", "nan", "--", sys.executable, "-c", "pass").returncode, 2)
            self.assertEqual(run_mrsi("measure", "--ledger", str(fresh), "--step", "x", "--check", "'unclosed", "--", sys.executable, "-c", "pass").returncode, 2)
            self.assertFalse(Path(f"{fresh}.lock").exists())

            missing_arg = run_mrsi("--json", "rank")
            self.assertEqual(missing_arg.returncode, 2)
            self.assertFalse(json.loads(missing_arg.stdout)["ok"])

            missing = run_mrsi("rank", "--ledger", str(Path(tmp) / "nope.jsonl"))
            self.assertEqual(missing.returncode, 2)

    def test_hill_target_flags_carry_forward_and_validate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "hill.jsonl"
            both = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "h",
                "--target-ms",
                "10",
                "--target-factor",
                "5",
                "--",
                sys.executable,
                "-c",
                "pass",
            )
            self.assertEqual(both.returncode, 2)
            bad_ms = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "h",
                "--target-ms",
                "0",
                "--",
                sys.executable,
                "-c",
                "pass",
            )
            self.assertEqual(bad_ms.returncode, 2)
            bad_factor = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "h",
                "--target-factor",
                "1.0",
                "--",
                sys.executable,
                "-c",
                "pass",
            )
            self.assertEqual(bad_factor.returncode, 2)
            bad_nan = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "h",
                "--target-ms",
                "nan",
                "--",
                sys.executable,
                "-c",
                "pass",
            )
            self.assertEqual(bad_nan.returncode, 2)
            self.assertFalse(Path(f"{ledger}.lock").exists())

            base = run_mrsi(
                "measure",
                "--ledger",
                str(ledger),
                "--step",
                "h",
                "--target-factor",
                "4",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.08)",
            )
            self.assertEqual(base.returncode, 0, base.stderr)
            bdata = json.loads(base.stdout)
            self.assertEqual(bdata["target_factor"], 4.0)
            self.assertAlmostEqual(bdata["target_ms"], bdata["median_ms"] / 4.0, delta=0.5)
            self.assertFalse(bdata["target_met"])

            mid = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "h",
                "--min-gain-pct",
                "10",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.04)",
            )
            self.assertEqual(mid.returncode, 0, mid.stderr)
            mdata = json.loads(mid.stdout)
            self.assertEqual(mdata["decision"], "keep")
            self.assertAlmostEqual(mdata["target_ms"], bdata["target_ms"], places=3)
            self.assertEqual(mdata["target_factor"], 4.0)
            self.assertFalse(mdata["target_met"])
            self.assertGreater(mdata["target_remaining_ms"], 0.0)

            crash = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "h",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import sys; sys.exit(1)",
            )
            self.assertEqual(crash.returncode, 1)
            cdata = json.loads(crash.stdout)
            self.assertEqual(cdata["reason"], "regression")
            self.assertFalse(cdata["target_met"])
            self.assertIsNone(cdata["target_remaining_ms"])

            hit = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "h",
                "--min-gain-pct",
                "10",
                "--",
                sys.executable,
                "-c",
                "pass",
            )
            self.assertEqual(hit.returncode, 0, hit.stderr)
            self.assertIn("(MET)", hit.stdout)

            ranked = json.loads(run_mrsi("rank", "--ledger", str(ledger), "--json").stdout)["rows"][0]
            self.assertTrue(ranked["target_met"])
            self.assertAlmostEqual(ranked["target_ms"], bdata["target_ms"], places=3)

            override = run_mrsi(
                "gate",
                "--ledger",
                str(ledger),
                "--step",
                "h",
                "--target-ms",
                "100.0",
                "--min-gain-pct",
                "0",
                "--json",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(0.04)",
            )
            self.assertEqual(override.returncode, 1)
            odata = json.loads(override.stdout)
            self.assertEqual(odata["target_ms"], 100.0)
            self.assertIsNone(odata["target_factor"])
            self.assertTrue(odata["target_met"])


if __name__ == "__main__":
    unittest.main()
