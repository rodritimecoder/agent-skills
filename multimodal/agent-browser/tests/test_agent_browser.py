#!/usr/bin/env python3
"""Browser-backed tests for the agent-browser step protocol (slice b).

Every gate gets a clean pass and a refusal case: if a gate is broken (eval
allowed in scripted mode, cross-port localhost allowed, stale uid executed),
the corresponding assertion goes red. These skip when no Chromium CDP
transport can be started, mirroring the playwright driver's own tests.
"""

import base64
import hashlib
import json
import os
import socket
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
AGENT_BIN = ROOT / "multimodal" / "agent-browser" / "bin" / "agent-browser-step"
DRIVER_BIN = ROOT / "multimodal" / "playwright" / "bin" / "playwright-rs"

NOTE_B64 = base64.b64encode(b"hello download\n").decode()

FORM = f"""<!doctype html><html><head><title>Shop cart</title></head><body>
<h1>Cart</h1>
<label>Coupon <input id="coupon" type="text"></label>
<label>Password <input id="pw" type="password"></label>
<button id="apply">Apply coupon</button>
<button id="pop">Open popup</button>
<a id="dl" href="data:text/plain;base64,{NOTE_B64}" download="note.txt">Download note</a>
<div id="status">Total $48.10</div>
<script>
document.getElementById('apply').addEventListener('click', () => {{
  document.getElementById('status').textContent = 'Total $43.29';
}});
document.getElementById('pop').addEventListener('click', () => window.open('/form.html'));
</script></body></html>"""

UPLOAD = """<!doctype html><html><head><title>Upload</title></head><body>
<h1>Upload</h1><label>File <input id="f" type="file"></label><div id="status">idle</div>
</body></html>"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Handler(BaseHTTPRequestHandler):
    other_port = None

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.other_port}/form.html")
            self.end_headers()
            return
        body = None
        if self.path.startswith("/form.html"):
            body = FORM
        elif self.path.startswith("/upload.html"):
            body = UPLOAD
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class TestAgentBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not AGENT_BIN.is_file() or not DRIVER_BIN.is_file():
            raise unittest.SkipTest("agent-browser or playwright driver binary missing")
        try:
            pw_probe = subprocess.run(
                [
                    "node",
                    "-e",
                    (
                        "const{execSync}=require('child_process'),path=require('path');"
                        "for(const p of['playwright','playwright-core']){try{require.resolve(p);process.exit(0)}catch{}}"
                        "try{require.resolve(path.join(execSync('npm root -g',{encoding:'utf8'}).trim(),'playwright'));process.exit(0)}catch{process.exit(1)}"
                    ),
                ],
                cwd=str(AGENT_BIN.parent),
                capture_output=True,
                text=True,
                timeout=15,
            )
        except OSError as exc:
            raise unittest.SkipTest(f"node unavailable: {exc}")
        if pw_probe.returncode != 0:
            raise unittest.SkipTest("node playwright package unavailable")
        start = subprocess.run([str(DRIVER_BIN), "daemon", "start"], capture_output=True, text=True, timeout=60)
        status = subprocess.run([str(DRIVER_BIN), "daemon", "status"], capture_output=True, text=True, timeout=30)
        if start.returncode != 0 or "running" not in status.stdout:
            raise unittest.SkipTest(f"could not start a browser daemon: {(start.stderr or start.stdout)[:200]}")

        cls.port_a = free_port()
        cls.port_b = free_port()
        Handler.other_port = cls.port_b
        cls.server_a = ThreadingHTTPServer(("127.0.0.1", cls.port_a), Handler)
        threading.Thread(target=cls.server_a.serve_forever, daemon=True).start()
        cls.server_b = ThreadingHTTPServer(("127.0.0.1", cls.port_b), Handler)
        threading.Thread(target=cls.server_b.serve_forever, daemon=True).start()

        cls.tmp = tempfile.TemporaryDirectory()
        cls.state_dir = str(Path(cls.tmp.name) / "state")
        cls.env = {**os.environ, "AGENT_BROWSER_STATE_DIR": cls.state_dir}
        cls.opened = []
        cls.counter = 0

    @classmethod
    def tearDownClass(cls):
        for sid in getattr(cls, "opened", []):
            subprocess.run(
                [str(AGENT_BIN), "session", "close", "--session", sid],
                capture_output=True, text=True, timeout=30, env=cls.env,
            )
        if hasattr(cls, "server_a"):
            cls.server_a.shutdown()
            cls.server_b.shutdown()
        if hasattr(cls, "tmp"):
            cls.tmp.cleanup()


    def run_bin(self, *args):
        return subprocess.run(
            [str(AGENT_BIN), *args], capture_output=True, text=True, timeout=90, env=self.env
        )

    def open_session(self, path="/form.html"):
        type(self).counter += 1
        sid = f"t-{type(self).counter:02d}"
        res = self.run_bin(
            "session", "open", "--session", sid, "--url", f"http://127.0.0.1:{self.port_a}{path}"
        )
        self.assertEqual(res.returncode, 0, res.stderr or res.stdout)
        data = json.loads(res.stdout)
        self.assertEqual(data["status"], "ok")
        type(self).opened.append(sid)
        return sid, data

    def step(self, sid, envelope, *extra):
        type(self).counter += 1
        inp = Path(self.tmp.name) / f"step-{sid}-{type(self).counter}.json"
        inp.write_text(json.dumps(envelope), encoding="utf-8")
        res = self.run_bin("step", "--session", sid, "--input", str(inp), *extra)
        data = json.loads(res.stdout) if res.stdout.strip() else {}
        return res.returncode, data

    def facts(self, opened):
        sid, opened_data = opened
        return json.loads((Path(opened_data["session_dir"]) / "host-facts.json").read_text(encoding="utf-8"))

    @staticmethod
    def uid_for(hud, needle):
        for e in hud:
            if needle.lower() in (e.get("name") or "").lower():
                return e["uid"]
        raise AssertionError(f"no HUD entry matching {needle!r}: {[e.get('name') for e in hud]}")

    def envelope(self, step_id, ref, script, **kw):
        env = {
            "schema": "agent-browser/step@1",
            "step_id": step_id,
            "observation": "acting on the returned bundle",
            "intention": "test step",
            "script": script,
            "observation_ref": ref,
        }
        env.update(kw)
        return env


    def test_01_happy_path_step_bundle_and_facts(self):
        opened = self.open_session()
        sid, data = opened
        self.assertTrue(data["hud"], "initial HUD must not be empty")
        apply_uid = self.uid_for(data["hud"], "Apply coupon")
        coupon_uid = self.uid_for(data["hud"], "Coupon")
        for e in data["hud"]:
            if e["at"] is not None:
                self.assertTrue(0 <= e["at"][0] <= 1000 and 0 <= e["at"][1] <= 1000, e)
        session_dir = Path(data["session_dir"])
        self.assertTrue((session_dir / data["screenshot"]).is_file())

        rc, out = self.step(sid, self.envelope(
            1, data["observation_ref"],
            f"await fillUid('{coupon_uid}', 'SAVE10'); await clickUid('{apply_uid}'); "
            "await expectText('Total $43.29');",
            session_id=sid,
        ))
        self.assertEqual(rc, 0, out)
        self.assertEqual(out["status"], "ok")
        self.assertIn(f"clicked {apply_uid}", out["effects"])
        shot = session_dir / out["screenshot"]
        self.assertTrue(shot.is_file())

        pw_uid = self.uid_for(out["hud"], "Password")
        rc, out2 = self.step(sid, self.envelope(
            2, out["observation_ref"],
            "await fillUid('%s', 's3cret-value');" % pw_uid,
            session_id=sid,
        ))
        self.assertEqual(rc, 0, out2)
        self.assertTrue(any("redacted" in e for e in out2["effects"]), out2["effects"])
        facts_raw = (session_dir / "host-facts.json").read_text(encoding="utf-8")
        self.assertNotIn("s3cret-value", facts_raw)
        facts = json.loads(facts_raw)
        entry = next(s for s in facts["steps"] if s["step_id"] == 1)
        self.assertEqual(entry["screenshot_sha256"], hashlib.sha256(shot.read_bytes()).hexdigest())
        self.assertIn(f"http://127.0.0.1:{self.port_a}", [o["origin"] for o in facts["origins_visited"]])

        rc, out3 = self.step(sid, self.envelope(3, out2["observation_ref"], None, session_id=sid))
        self.assertEqual(rc, 0, out3)
        self.uid_for(out3["hud"], "Apply coupon")

    def test_02_page_changed_refuses_then_same_id_retry(self):
        sid, data = self.open_session()
        apply_uid = self.uid_for(data["hud"], "Apply coupon")
        rc, out = self.step(sid, self.envelope(
            1, "0000000000000000", f"await clickUid('{apply_uid}');", session_id=sid
        ))
        self.assertEqual(rc, 2, out)
        self.assertEqual(out["status"], "page_changed")
        self.assertEqual(out["effects"], [])

        rc, out2 = self.step(sid, self.envelope(
            1, out["observation_ref"],
            f"await clickUid('{apply_uid}'); await expectText('Total $43.29');",
            session_id=sid,
        ))
        self.assertEqual(rc, 0, out2)
        self.assertEqual(out2["status"], "ok")

    def test_03_stale_uid_refused_in_observation_and_script(self):
        sid, data = self.open_session()
        env = self.envelope(1, data["observation_ref"], None, session_id=sid)
        env["observation"] = "I will click e999 now"
        rc, out = self.step(sid, env)
        self.assertEqual(rc, 2, out)
        self.assertEqual(out["status"], "stale_uid")

        rc, out = self.step(sid, self.envelope(
            2, out["observation_ref"], "await clickUid('e999');", session_id=sid
        ))
        self.assertEqual(rc, 2, out)
        self.assertEqual(out["status"], "stale_uid")

    def test_04_eval_forbidden_scripted_allowed_privileged_and_recorded(self):
        sid, data = self.open_session()
        script = "await page.evaluate(() => { document.getElementById('status').textContent = 'eval ran'; });"
        rc, out = self.step(sid, self.envelope(1, data["observation_ref"], script, session_id=sid))
        self.assertEqual(rc, 5, out)
        self.assertEqual(out["status"], "script_error")
        self.assertIn("forbidden", out["error"]["message"])
        self.assertEqual(out["effects"], [])

        rc, out = self.step(sid, self.envelope(
            2, out["observation_ref"], "await expectText('Total $48.10');", session_id=sid
        ))
        self.assertEqual(rc, 0, out)

        rc, out = self.step(
            sid, self.envelope(3, out["observation_ref"], script, session_id=sid), "--allow-eval"
        )
        self.assertEqual(rc, 0, out)
        facts = self.facts((sid, data))
        self.assertIn(3, facts["privileged_steps"])

        rc, out = self.step(sid, self.envelope(
            4, out["observation_ref"], "await expectText('eval ran');", session_id=sid
        ))
        self.assertEqual(rc, 0, out)

    def test_05_localhost_cross_port_and_redirect_blocked(self):
        sid, data = self.open_session()
        rc, out = self.step(sid, self.envelope(
            1, data["observation_ref"],
            f"await goto('http://127.0.0.1:{self.port_b}/form.html');",
            session_id=sid,
        ))
        self.assertEqual(rc, 3, out)
        self.assertEqual(out["status"], "policy_blocked")
        self.assertEqual(out["error"]["policy_code"], "LOCALHOST_PORT")

        rc, out = self.step(sid, self.envelope(
            2, out["observation_ref"],
            f"await goto('http://127.0.0.1:{self.port_a}/redirect');",
            session_id=sid,
        ))
        self.assertEqual(rc, 3, out)
        self.assertEqual(out["status"], "policy_blocked")
        facts = self.facts((sid, data))
        codes = [b["code"] for b in facts["blocked"]]
        self.assertIn("LOCALHOST_PORT", codes, facts["blocked"])

    def test_06_protected_host_blocked_and_query_masked(self):
        sid, data = self.open_session()
        rc, out = self.step(sid, self.envelope(
            1, data["observation_ref"],
            "await goto('https://accounts.google.com/signin?token=SECRETQUERY');",
            session_id=sid,
        ))
        self.assertEqual(rc, 3, out)
        self.assertEqual(out["error"]["policy_code"], "PROTECTED_HOST")
        facts_raw = (Path(data["session_dir"]) / "host-facts.json").read_text(encoding="utf-8")
        self.assertIn("accounts.google.com", facts_raw)
        self.assertNotIn("SECRETQUERY", facts_raw)

    def test_07_download_consent_then_granted_retry(self):
        sid, data = self.open_session()
        dl_uid = self.uid_for(data["hud"], "Download note")
        script = f"await clickUid('{dl_uid}'); await waitForDownload();"
        session_dir = Path(data["session_dir"])

        rc, out = self.step(sid, self.envelope(1, data["observation_ref"], script, session_id=sid))
        self.assertEqual(rc, 4, out)
        self.assertEqual(out["status"], "consent_required")
        self.assertEqual(out["error"]["consent_kind"], "download")
        self.assertFalse((session_dir / "downloads" / "note.txt").exists())

        rc, out = self.step(
            sid,
            self.envelope(1, out["observation_ref"], script, session_id=sid),
            "--consent", "download:1",
        )
        self.assertEqual(rc, 0, out)
        saved = session_dir / "downloads" / "note.txt"
        self.assertTrue(saved.is_file())
        self.assertEqual(saved.read_text(encoding="utf-8"), "hello download\n")
        facts = self.facts((sid, data))
        granted = [d for d in facts["downloads"] if d.get("consent") == "granted"]
        self.assertTrue(granted, facts["downloads"])

    def test_08_popup_tab_owned_and_per_tab_digest(self):
        sid, data = self.open_session()
        pop_uid = self.uid_for(data["hud"], "Open popup")
        script = (
            f"await clickUid('{pop_uid}'); const t = await waitForPopup(); "
            "await switchTab(t); await expectText('Cart');"
        )
        rc, out = self.step(sid, self.envelope(1, data["observation_ref"], script, session_id=sid))
        self.assertEqual(rc, 0, out)
        self.assertTrue(any("popup captured as tab-2" in e for e in out["effects"]), out["effects"])
        self.assertEqual(out["tab_id"], "tab-2")
        facts = self.facts((sid, data))
        self.assertEqual(facts["tab_ownership"].get("tab-2"), "agent_owned")

        apply_uid = self.uid_for(data["hud"], "Apply coupon")
        env = self.envelope(
            2, data["observation_ref"],
            f"await clickUid('{apply_uid}'); await expectText('Total $43.29');",
            session_id=sid, tab_id="tab-1",
        )
        rc, out = self.step(sid, env)
        self.assertEqual(rc, 0, out)
        self.assertEqual(out["tab_id"], "tab-1")

    def test_09_upload_consent(self):
        sid, data = self.open_session("/upload.html")
        file_entries = [e for e in data["hud"] if e.get("input_type") == "file"]
        if not file_entries:
            self.skipTest(f"file input not in HUD on this browser: {[e.get('name') for e in data['hud']]}")
        uid = file_entries[0]["uid"]
        payload = Path(self.tmp.name) / "payload.txt"
        payload.write_text("upload me\n", encoding="utf-8")
        script = f"await fillUid('{uid}', '{payload}');"

        rc, out = self.step(sid, self.envelope(1, data["observation_ref"], script, session_id=sid))
        self.assertEqual(rc, 4, out)
        self.assertEqual(out["error"]["consent_kind"], "upload")

        rc, out = self.step(
            sid, self.envelope(1, out["observation_ref"], script, session_id=sid),
            "--consent", "upload:1",
        )
        self.assertEqual(rc, 0, out)
        facts = self.facts((sid, data))
        self.assertTrue(any(u.get("filename") == "payload.txt" for u in facts["uploads"]), facts["uploads"])

    def test_10_closed_session_refuses_steps(self):
        sid, data = self.open_session()
        res = self.run_bin("session", "close", "--session", sid)
        self.assertEqual(res.returncode, 0, res.stdout or res.stderr)
        rc, out = self.step(sid, self.envelope(1, data["observation_ref"], None, session_id=sid))
        self.assertEqual(rc, 1, out)
        self.assertEqual(out["status"], "error")


if __name__ == "__main__":
    unittest.main(verbosity=2)
