#!/usr/bin/env python3
"""test_service.py — stdlib unittest for serve.py (no ONNX, no numpy needed).

Exercises the HTTP service through an ephemeral loopback port (port 0) with a
stub scorer/index, so it needs neither the 150MB ONNX model nor colbert_scorer.py.
"""
import http.client
import json
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import serve  # noqa: E402


class StubScorer:
    """Deterministic stand-in for ColbertScorer (list-based, no numpy)."""

    model_id = "stub-colbert"

    def encode_query(self, query):
        # Single query token [1.0, 0.0]; mirrors the [n_q, 128] contract shape.
        return [[1.0, 0.0]]

    @staticmethod
    def maxsim(q, d):
        # Token-level MaxSim over plain lists. With the query token [1.0, 0.0],
        # the first doc token's x-component is the raw score.
        total = 0.0
        for qt in q:
            total += max(sum(a * b for a, b in zip(qt, dt)) for dt in d)
        return total

    @staticmethod
    def normalize(scores):
        return [max(0.0, min(1.0, s)) for s in scores]


INDEX_HIGH = [
    {"skill": "alpha", "tokens": [[0.95, 0.0]]},
    {"skill": "beta", "tokens": [[0.40, 0.0]]},
    {"skill": "gamma", "tokens": [[0.20, 0.0]]},
]
INDEX_LOW = [
    {"skill": "alpha", "tokens": [[0.10, 0.0]]},
    {"skill": "beta", "tokens": [[0.05, 0.0]]},
]


def _start_server(app):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(app))
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port


class TestService(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd_high, cls.high_port = _start_server(
            serve.build_app(StubScorer(), INDEX_HIGH, floor=0.5, model_id="stub")
        )
        cls.httpd_low, cls.low_port = _start_server(
            serve.build_app(StubScorer(), INDEX_LOW, floor=0.5, model_id="stub")
        )

    @classmethod
    def tearDownClass(cls):
        cls.httpd_high.shutdown()
        cls.httpd_high.server_close()
        cls.httpd_low.shutdown()
        cls.httpd_low.server_close()

    def _request(self, port, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(method, path, body=body,
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        return resp.status, data

    def _post(self, port, payload):
        return self._request(port, "POST", "/maxsim", body=json.dumps(payload))

    def _get(self, port, path):
        return self._request(port, "GET", path)

    def test_health(self):
        status, data = self._get(self.high_port, "/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["skill_count"], 3)
        self.assertEqual(data["model_id"], "stub")
        self.assertEqual(data["floor"], 0.5)

    def test_maxsim_topk_ordering_and_fields(self):
        status, data = self._post(self.high_port, {"query": "route me", "top_k": 2})
        self.assertEqual(status, 200)
        self.assertEqual(len(data["results"]), 2)
        self.assertEqual(data["results"][0]["skill"], "alpha")
        self.assertEqual(data["results"][1]["skill"], "beta")
        for r in data["results"]:
            self.assertIsInstance(r["score"], float)
            self.assertIsInstance(r["norm_score"], float)
        self.assertFalse(data["abstain"])
        self.assertEqual(data["floor"], 0.5)

    def test_maxsim_abstain_true_on_low_scores(self):
        status, data = self._post(self.low_port, {"query": "whatever"})
        self.assertEqual(status, 200)
        self.assertTrue(data["abstain"])

    def test_maxsim_abstain_false_on_high_scores(self):
        status, data = self._post(self.high_port, {"query": "whatever"})
        self.assertEqual(status, 200)
        self.assertFalse(data["abstain"])

    def test_malformed_json_400(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.high_port, timeout=5)
        conn.request("POST", "/maxsim", body=b"{not json",
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        self.assertEqual(resp.status, 400)
        resp.read()
        conn.close()

    def test_missing_query_400(self):
        status, data = self._post(self.high_port, {"top_k": 3})
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_topk_not_int_400(self):
        status, data = self._post(self.high_port, {"query": "x", "top_k": "lots"})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
