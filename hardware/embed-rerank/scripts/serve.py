#!/usr/bin/env python3
"""serve.py — loopback HTTP service for the colbert-router skill index.

Stdlib only (http.server.ThreadingHTTPServer + a small WSGI shim). Binds to
127.0.0.1 only (never 0.0.0.0). The scorer and index are injectable so tests
can exercise the handler without ONNX: `serve.build_app(scorer, index)`.

Endpoints:
  GET  /health  -> {"status", "skill_count", "model_id", "floor"}
  POST /maxsim  body {"query": str, "top_k": int}
                -> {"results": [{"skill", "score", "norm_score"}],
                    "abstain": bool, "floor": float}
"""
import argparse
import importlib.util
import io
import json
import os
import pathlib
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_PORT = 8791
DEFAULT_FLOOR = 0.5
SCHEMA_VERSION = 1
_LOOPBACK_ONLY = {"0.0.0.0", "::", ""}


def load_colbert_scorer():
    """Import ColbertScorer from the sibling colbert_scorer.py (slice 2 contract)."""
    scorer_path = pathlib.Path(__file__).with_name("colbert_scorer.py")
    spec = importlib.util.spec_from_file_location("colbert_scorer", str(scorer_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {scorer_path}")
    mod = importlib.util.module_from_spec(spec)
    # dataclass resolves cls.__module__ through sys.modules at exec time.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.ColbertScorer


def load_index(path):
    """Load the .npz cache into a list of {skill, rel_path, tokens} dicts."""
    import numpy as np

    data = np.load(path, allow_pickle=True)
    if int(data["schema_version"]) != SCHEMA_VERSION:
        raise ValueError(
            f"index schema {int(data['schema_version'])} != {SCHEMA_VERSION}"
        )
    skill_ids = [str(s) for s in data["skill_ids"]]
    rel_paths = [str(s) for s in data["rel_paths"]]
    offsets = np.asarray(data["offsets"], dtype=np.int64)
    tokens = np.asarray(data["tokens"])
    index = []
    for i, sid in enumerate(skill_ids):
        index.append({
            "skill": sid,
            "rel_path": rel_paths[i],
            "tokens": tokens[offsets[i]:offsets[i + 1]],
        })
    return index


def _json(start_response, status, obj):
    body = json.dumps(obj).encode("utf-8")
    start_response(status, [
        ("Content-Type", "application/json"),
        ("Content-Length", str(len(body))),
    ])
    return [body]


def _handle_maxsim(environ, start_response, scorer, index, floor):
    try:
        raw = environ["wsgi.input"].read()
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        return _json(start_response, "400 Bad Request", {"error": "invalid JSON body"})
    if not isinstance(payload, dict):
        return _json(start_response, "400 Bad Request", {"error": "body must be a JSON object"})

    query = payload.get("query")
    if not isinstance(query, str) or not query.strip():
        return _json(start_response, "400 Bad Request", {"error": "query must be a non-empty string"})

    top_k = payload.get("top_k", len(index))
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        return _json(start_response, "400 Bad Request", {"error": "top_k must be a positive integer"})

    try:
        query_vec = scorer.encode_query(query)
        scored = []
        for entry in index:
            s = float(scorer.maxsim(query_vec, entry["tokens"]))
            scored.append({"skill": entry["skill"], "score": s})
        norm = [float(x) for x in scorer.normalize([r["score"] for r in scored])]
    except Exception as exc:
        return _json(start_response, "500 Internal Server Error", {"error": f"scoring failed: {exc}"})

    for r, n in zip(scored, norm):
        r["norm_score"] = n
    scored.sort(key=lambda r: r["norm_score"], reverse=True)
    results = scored[:top_k]
    best = results[0]["norm_score"] if results else 0.0
    abstain = best < floor
    return _json(start_response, "200 OK", {
        "results": results,
        "abstain": abstain,
        "floor": floor,
    })


def build_app(scorer, index, floor=None, model_id=None):
    """Return a WSGI application (environ, start_response) -> iterable[bytes]."""
    if floor is None:
        floor = float(os.environ.get("COLBERT_FLOOR", DEFAULT_FLOOR))
    if model_id is None:
        model_id = (
            os.environ.get("COLBERT_MODEL_ID")
            or getattr(scorer, "model_id", None)
            or "colbert"
        )

    def app(environ, start_response):
        method = environ.get("REQUEST_METHOD", "GET")
        path = environ.get("PATH_INFO", "/")
        if path == "/health" and method == "GET":
            return _json(start_response, "200 OK", {
                "status": "ok",
                "skill_count": len(index),
                "model_id": model_id,
                "floor": floor,
            })
        if path == "/maxsim" and method == "POST":
            return _handle_maxsim(environ, start_response, scorer, index, floor)
        if path == "/maxsim":
            return _json(start_response, "405 Method Not Allowed", {"error": "method not allowed"})
        return _json(start_response, "404 Not Found", {"error": "not found"})

    return app


def make_handler(app):
    """Build a BaseHTTPRequestHandler subclass that dispatches to a WSGI app."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "colbert-router/1.0"

        def do_GET(self):
            self._dispatch()

        def do_POST(self):
            self._dispatch()

        def _dispatch(self):
            length = 0
            cl = self.headers.get("Content-Length")
            if cl:
                try:
                    length = int(cl)
                except ValueError:
                    length = 0
            body = self.rfile.read(length) if length else b""
            path, _, query = self.path.partition("?")
            environ = {
                "REQUEST_METHOD": self.command,
                "PATH_INFO": path,
                "QUERY_STRING": query,
                "SERVER_NAME": "127.0.0.1",
                "SERVER_PORT": str(self.server.server_address[1]),
                "CONTENT_TYPE": self.headers.get("Content-Type", ""),
                "CONTENT_LENGTH": str(length),
                "wsgi.input": io.BytesIO(body),
                "wsgi.errors": sys.stderr,
                "wsgi.version": (1, 0),
                "wsgi.url_scheme": "http",
                "wsgi.multithread": True,
                "wsgi.multiprocess": False,
                "wsgi.run_once": False,
            }
            state = {}

            def start_response(status, headers):
                state["status"] = status
                state["headers"] = headers

            try:
                chunks = app(environ, start_response)
                status = state.get("status", "500 Internal Server Error")
                headers = state.get("headers", [])
                code = int(status.split(" ", 1)[0])
                self.send_response(code)
                for k, v in headers:
                    self.send_header(k, v)
                self.end_headers()
                for chunk in chunks:
                    self.wfile.write(chunk)
            except Exception:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error": "internal server error"}')

        def log_message(self, format, *args):
            pass

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description="colbert-router loopback HTTP service")
    parser.add_argument("--index", default=os.environ.get("COLBERT_INDEX"),
                        help="path to the index .npz cache")
    parser.add_argument("--model-dir", default=os.environ.get("COLBERT_MODEL_DIR"),
                        help="ColBERT model directory (ONNX)")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("COLBERT_PORT", DEFAULT_PORT)))
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args(argv)

    if args.host in _LOOPBACK_ONLY:
        parser.error("refusing to bind to 0.0.0.0/:: — loopback only")
    if not args.index or not args.model_dir:
        parser.error("--index and --model-dir are required (or set COLBERT_INDEX/COLBERT_MODEL_DIR)")
    if not pathlib.Path(args.index).exists():
        print(f"index not found: {args.index} — run launcher.sh --rebuild first", file=sys.stderr)
        return 2

    scorer = load_colbert_scorer()(args.model_dir)
    index = load_index(args.index)
    app = build_app(scorer, index)
    httpd = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    model_id = getattr(scorer, "model_id", None) or "colbert"
    print(
        f"colbert-router listening on http://{args.host}:{args.port} "
        f"(model={model_id}, skills={len(index)})",
        file=sys.stderr,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
