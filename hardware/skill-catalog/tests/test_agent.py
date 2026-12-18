#!/usr/bin/env python3
"""Unit tests for the agentic skill-search loop (``agent_search.run``).

Stdlib-only. A stub ``HTTPServer`` returns canned JSON chat-completions and a
stub retriever records the terms it is asked to ripgrep, so no real model and
no ripgrep binary are needed. The endpoint is loopback and shut down in
``tearDown``.
"""

import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import agent_search  # noqa: E402


class _StubHandler(BaseHTTPRequestHandler):
    """Serve scripted responses, one JSON content string per request."""

    server: "_StubServer"

    def do_POST(self):  # noqa: N802 - HTTP method name
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        body = json.dumps({
            "choices": [{
                "message": {"role": "assistant", "content": self.server.next()},
            }],
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # silence request logging
        pass


class _StubServer(HTTPServer):
    def __init__(self, responses):
        self._responses = list(responses)
        self._idx = 0
        self._lock = threading.Lock()
        super().__init__(("127.0.0.1", 0), _StubHandler)

    def next(self):
        with self._lock:
            if self._idx < len(self._responses):
                resp = self._responses[self._idx]
                self._idx += 1
                return resp
            return json.dumps({"skill": "ABSTAIN"})


class RecordingRetriever:
    """Stub retriever matching the ``rg_retrieve.search`` contract."""

    def __init__(self, hits=None):
        self.hits = hits if hits is not None else []
        self.calls = []

    def __call__(self, terms, catalog_path, top_k):
        self.calls.append({"terms": list(terms), "catalog": str(catalog_path),
                           "top_k": top_k})
        return list(self.hits)


class AgentSearchTest(unittest.TestCase):
    def setUp(self):
        self.catalog = Path("/tmp/opencode/fixture-skills.jsonl")

    def _start(self, responses):
        server = _StubServer(responses)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        # Daemon thread + bound socket: shut the socket down without blocking
        # the test process. `server.shutdown()` can hang under unittest when
        # the serve thread has not yet entered its select loop, so we rely on
        # daemon-thread exit instead of an explicit shutdown/join.
        self.addCleanup(server.server_close)
        return server

    def _run(self, responses, query="build a graph of memories", retriever=None,
             max_steps=6):
        server = self._start(responses)
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
        return agent_search.run(
            query, self.catalog, llm_url=url, max_steps=max_steps,
            retriever=retriever or RecordingRetriever(),
        )

    def test_stops_on_final_skill(self):
        retriever = RecordingRetriever([{"name": "graph-memory", "description": "graph", "path": "p"}])
        result = self._run([
            json.dumps({"search_terms": ["graph", "memory"]}),
            json.dumps({"skill": "graph-memory"}),
        ], retriever=retriever)

        self.assertEqual(result["skill"], "graph-memory")
        self.assertFalse(result["abstain"])
        self.assertEqual(result["steps"], 2)
        self.assertEqual(len(retriever.calls), 1)
        self.assertEqual(retriever.calls[0]["terms"], ["graph", "memory"])
        self.assertEqual(result["hits"][0]["name"], "graph-memory")

    def test_returns_abstain(self):
        result = self._run([json.dumps({"skill": "ABSTAIN"})])

        self.assertEqual(result["skill"], "ABSTAIN")
        self.assertTrue(result["abstain"])
        self.assertEqual(result["steps"], 1)

    def test_never_exceeds_max_steps(self):
        # The model keeps asking for more terms; the loop must cap out at
        # max_steps and abstain rather than run forever.
        always_terms = [json.dumps({"search_terms": ["x"]})] * 50
        result = self._run(always_terms, max_steps=4)

        self.assertLessEqual(result["steps"], 4)
        self.assertTrue(result["abstain"])
        self.assertEqual(result["skill"], "ABSTAIN")

    def test_malformed_json_does_not_crash(self):
        retriever = RecordingRetriever()
        result = self._run([
            "not json at all {",
            json.dumps({"search_terms": ["memory"]}),
            json.dumps({"skill": "graph-memory"}),
        ], retriever=retriever)

        self.assertEqual(result["skill"], "graph-memory")
        self.assertFalse(result["abstain"])
        self.assertEqual(result["steps"], 3)
        # One malformed step was skipped, then terms, then final pick.
        self.assertTrue(any("malformed" in t for t in result["trace"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
