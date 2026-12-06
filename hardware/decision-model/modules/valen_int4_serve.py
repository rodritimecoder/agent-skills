#!/usr/bin/env python3
"""valen_int4_serve — System One API for the stock-llama.cpp Valen-Decision-1.5 int4 GGUF.

The arlenecc int4 conversion is not the custom `valen` architecture: it is a
Qwen3.5-0.8B backbone in a stock GGUF plus a separate fp32 MixerHead
(`decision_head.safetensors`). llama.cpp can run the backbone in embeddings mode
but knows nothing about the head, so it cannot answer /v1/systemone.

This shim supplies the missing half:

    client --/v1/systemone--> valen_int4_serve --/embeddings--> llama-server
                                    |
                                    +-- MixerHead over context/instruction/candidate/decision

It reproduces the vendor's `example_decision.py`: one shared forward pass for
every question, four role-pooled vectors per candidate, then the mixer.

Semantics caveat: the official runtime uses block-bidirectional attention in the
full-attention layers. Stock llama.cpp is causal-only, so probabilities track the
vendor's published *causal* reference, not the official block reference.

    valen_int4_serve                         # :8083 front, Vulkan backend
    valen_int4_serve --status | --stop
    valen_int4_serve --port 8083 --restart
"""
from __future__ import annotations

import argparse
import json
import math
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from safetensors.numpy import load_file
from tokenizers import Tokenizer

DRIVE = Path("/run/media/rodri/AI")
DEFAULT_MODEL_DIR = DRIVE / "models/arlenecc/Valen-Decision-1.5-0.8B-gguf-int4"
DEFAULT_MODEL = "Valen-Decision-1.5-0.8B-Q4_K_M.gguf"
DEFAULT_HEAD = "decision_head.safetensors"
DEFAULT_TOKENIZER = "tokenizer.json"
DEFAULT_SERVER = DRIVE / "llama.cpp/build/bin/llama-server"
DEFAULT_PORT = 8083
DEFAULT_BACKEND_PORT = 8625
DEFAULT_MODEL_NAME = "Valen-Decision-1.5-0.8B-int4"
READ_ROW = 2
NOUL = [("true", "True / 是：满足问题中的条件。"),
        ("false", "False / 否：不满足问题中的条件。")]


def _ln(x: np.ndarray, weight: np.ndarray, bias: np.ndarray, eps: float = 1e-5) -> np.ndarray:
    mean = x.mean(-1, keepdims=True)
    var = x.var(-1, keepdims=True)
    return (x - mean) / np.sqrt(var + eps) * weight + bias


def _gelu(x: np.ndarray) -> np.ndarray:
    erf = np.vectorize(math.erf)
    return x * 0.5 * (1.0 + erf(x / math.sqrt(2.0)))


def head_logits(features: np.ndarray, head: dict) -> np.ndarray:
    x = features.astype(np.float32)
    x = _ln(x, head["head.input_norm.weight"], head["head.input_norm.bias"])
    x = x @ head["head.projection.weight"].T + head["head.projection.bias"]
    x = x + head["head.roles"]
    blocks = len({k.split(".")[2] for k in head if k.startswith("head.blocks.")})
    for i in range(blocks):
        p = f"head.blocks.{i}."
        t = _ln(x, head[p + "token_norm.weight"], head[p + "token_norm.bias"]).transpose(0, 2, 1)
        t = _gelu(t @ head[p + "token_mlp.0.weight"].T + head[p + "token_mlp.0.bias"])
        t = t @ head[p + "token_mlp.2.weight"].T + head[p + "token_mlp.2.bias"]
        x = x + t.transpose(0, 2, 1)
        c = _ln(x, head[p + "channel_norm.weight"], head[p + "channel_norm.bias"])
        c = _gelu(c @ head[p + "channel_mlp.0.weight"].T + head[p + "channel_mlp.0.bias"])
        c = c @ head[p + "channel_mlp.2.weight"].T + head[p + "channel_mlp.2.bias"]
        x = x + c
    y = _ln(x, head["head.output.0.weight"], head["head.output.0.bias"])
    return (y[:, READ_ROW] @ head["head.output.1.weight"].T + head["head.output.1.bias"]).squeeze(-1)


def softmax(values) -> np.ndarray:
    v = np.asarray(values, dtype=np.float64)
    exps = np.exp(v - v.max())
    return exps / exps.sum()


def _pairs(kind: str, criteria) -> list[tuple[str, str]]:
    if kind == "noul":
        return NOUL
    if kind == "score":
        return [(str(i), str(text)) for i, text in enumerate(criteria or [])]
    return [(str(k), str(v)) for k, v in (criteria or {}).items()]


def build_prompt(tok: Tokenizer, state: str, questions: dict) -> tuple[np.ndarray, list[dict]]:
    base_encoding = tok.encode("<|im_start|>user\n" + state + "<|im_end|>\n", add_special_tokens=False)
    base = list(base_encoding.ids)
    base_len = len(base)
    suffix: list[int] = []
    metas: list[dict] = []

    def append(text: str, span=None):
        start = base_len + len(suffix)
        encoded = tok.encode(text, add_special_tokens=False)
        suffix.extend(encoded.ids)
        if span is None:
            return None
        idx = [i for i, (a, b) in enumerate(encoded.offsets) if a < span[1] and b > span[0]]
        if not idx:
            raise ValueError(f"span {span} does not cover any token of {text!r}")
        return start + idx[0], start + idx[-1] + 1

    append("<|im_start|>user\n")
    for i, (qid, question) in enumerate(questions.items()):
        kind = question.get("type")
        instructions = str(question.get("instructions", ""))
        if kind == "noul" and question.get("criteria"):
            crit = question["criteria"]
            instructions += ("\nTrue criterion: " + str(crit.get("true"))
                             + "\nFalse criterion: " + str(crit.get("false")))
        head = f"Question {i + 1}\nTask: {kind}\nQuestion: "
        instruction = append(head + instructions + "\nCandidates:\n",
                             (len(head), len(head) + len(instructions)))
        spans, keys, descriptions = [], [], []
        for key, description in _pairs(kind, question.get("criteria")):
            lead = key + ": " if kind != "score" else ""
            spans.append(append(lead + description, (len(lead), len(lead) + len(description))))
            append("\n")
            keys.append(key)
            descriptions.append(description)
        metas.append({"qid": qid, "kind": kind, "keys": keys, "descriptions": descriptions,
                      "instruction_span": instruction, "candidate_spans": spans,
                      "context_span": (0, base_len)})
    append("<|im_end|>\n<|im_start|>assistant\n")
    for i, meta in enumerate(metas):
        append(f"Question {i + 1} Decision:")
        meta["decision_position"] = base_len + len(suffix) - 1
        append("\n")
    return np.asarray(base + suffix, dtype=np.int64), metas


def features_from_hidden(hidden: np.ndarray, meta: dict) -> np.ndarray:
    ctx = hidden[meta["context_span"][0]:meta["context_span"][1]].mean(0)
    ins = hidden[meta["instruction_span"][0]:meta["instruction_span"][1]].mean(0)
    dec = hidden[meta["decision_position"]]
    rows = [np.stack([ctx, ins, hidden[s[0]:s[1]].mean(0), dec]) for s in meta["candidate_spans"]]
    return np.stack(rows).astype(np.float32)


def answer(meta: dict, probs: list[float]) -> dict:
    if meta["kind"] == "noul":
        return {"type": "noul", "noul": probs[meta["keys"].index("true")]}
    result = {"type": meta["kind"], "probabilities": dict(zip(meta["keys"], probs))}
    best = int(np.argmax(probs))
    if meta["kind"] == "choice":
        n = len(probs)
        result["choice"] = meta["keys"][best]
        result["confidence"] = max(0.0, (probs[best] - 1 / n) / (1 - 1 / n)) if n > 1 else 1.0
    else:
        n = len(probs)
        result["score"] = float(sum(i * p for i, p in enumerate(probs)))
        result["legend"] = dict(zip(meta["keys"], meta["descriptions"]))
        dist = sum(p * abs(i - best) for i, p in enumerate(probs))
        uniform = sum(abs(i - (n - 1) / 2) for i in range(n)) / n if n else 1.0
        result["confidence"] = max(0.0, 1.0 - dist / uniform) if uniform else 1.0
    return result


def state_text(state) -> str:
    if isinstance(state, str):
        return state
    if not isinstance(state, dict):
        return json.dumps(state, ensure_ascii=False)
    if "context" in state:
        value = state["context"]
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    parts: list[str] = []
    for message in state.get("messages") or []:
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") in ("text", "input_text"):
                    parts.append(str(item.get("text", "")))
                elif isinstance(item, dict) and "image" in str(item.get("type", "")):
                    raise ValueError("images are not supported by this int4 text-only deployment")
    return "\n".join(part for part in parts if part)


class ValenInt4:
    def __init__(self, args) -> None:
        self.args = args
        self.model_dir = Path(args.model_dir)
        self.model = Path(args.model) if args.model else self.model_dir / DEFAULT_MODEL
        self.head_path = Path(args.head) if args.head else self.model_dir / DEFAULT_HEAD
        self.tokenizer_path = Path(args.tokenizer) if args.tokenizer else self.model_dir / DEFAULT_TOKENIZER
        self.head: dict = {}
        self.tokenizer: Tokenizer | None = None
        self.backend = f"http://127.0.0.1:{args.backend_port}"
        self.process: subprocess.Popen | None = None

    def load(self) -> None:
        for path in (self.model, self.head_path, self.tokenizer_path):
            if not path.is_file():
                raise SystemExit(f"missing file: {path}")
        self.head = load_file(str(self.head_path))
        self.tokenizer = Tokenizer.from_file(str(self.tokenizer_path))

    def start_backend(self) -> None:
        server = Path(self.args.server)
        if not server.is_file():
            raise SystemExit(f"missing llama-server: {server}")
        ctx = str(self.args.ctx)
        command = [
            str(server), "-m", str(self.model),
            "--embedding", "--pooling", "none",
            "--host", "127.0.0.1", "--port", str(self.args.backend_port),
            "-ngl", str(self.args.ngl), "-c", ctx, "-b", ctx, "-ub", ctx,
            "-np", "1", "--no-ui",
        ]
        device = (self.args.device or "").strip()
        if int(self.args.ngl) == 0 or device.lower() == "none":
            command += ["--device", "none", "--no-op-offload"]
        elif device and device.lower() != "all":
            command += ["--device", device]
        log = Path(self.args.log)
        log.parent.mkdir(parents=True, exist_ok=True)
        handle = log.open("ab")
        self.process = subprocess.Popen(command, stdout=handle, stderr=subprocess.STDOUT,
                                        start_new_session=True)
        deadline = time.time() + 120
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise SystemExit(f"llama-server exited ({self.process.returncode}); see {log}")
            if self.health(self.args.backend_port):
                print(f"backend ready: {self.backend} (ngl={self.args.ngl}, ctx={ctx})")
                return
            time.sleep(0.3)
        raise SystemExit(f"llama-server did not become healthy; see {log}")

    @staticmethod
    def health(port: int) -> bool:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                return response.status == 200
        except (urllib.error.URLError, OSError):
            return False

    def call(self, path: str, payload: dict, timeout: float = 120.0):
        request = urllib.request.Request(self.backend + path, data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)

    def embeddings(self, ids: list[int]) -> np.ndarray:
        response = self.call("/embeddings", {"input": ids})
        item = response[0] if isinstance(response, list) else response["data"][0]
        return np.asarray(item["embedding"], dtype=np.float32)

    def decide(self, body: dict) -> dict:
        if "state" not in body:
            raise ValueError("missing 'state'")
        if body.get("files") or body.get("images") or body.get("assets"):
            raise ValueError("images are not supported by this int4 text-only deployment")
        questions = body.get("questions", {})
        if not isinstance(questions, dict) or not questions:
            raise ValueError("'questions' must be a non-empty object")
        for question in questions.values():
            if not isinstance(question, dict):
                raise ValueError("each question must be an object")
            if question.get("type") not in ("noul", "choice", "score"):
                raise ValueError(f"unsupported question type {question.get('type')!r}")
        started = time.perf_counter()
        ids, metas = build_prompt(self.tokenizer, state_text(body["state"]), questions)
        if len(ids) > self.args.ctx:
            raise ValueError(f"prompt is {len(ids)} tokens, above ctx {self.args.ctx}")
        hidden = self.embeddings(ids.tolist())
        if hidden.shape[0] != len(ids):
            raise RuntimeError(f"backend returned {hidden.shape[0]} vectors for {len(ids)} tokens")
        answers = {}
        for meta in metas:
            logits = head_logits(features_from_hidden(hidden, meta), self.head).astype(np.float64)
            answers[meta["qid"]] = answer(meta, softmax(logits).tolist())
        return {
            "model": self.args.model_name,
            "answers": answers,
            "usage": {"input_tokens": len(ids), "output_tokens": 0},
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
        }


def make_handler(service: ValenInt4):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def send_json(self, status: int, payload: dict) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path in ("/health", "/health/"):
                self.send_json(200, {"status": "ok", "model": service.args.model_name,
                                     "backend": service.backend,
                                     "head": str(service.head_path)})
            elif self.path in ("/v1/models", "/models"):
                self.send_json(200, {"object": "list", "data": [{
                    "id": service.args.model_name, "object": "model",
                    "created": int(time.time()), "owned_by": "llamacpp",
                    "architecture": {"input_modalities": ["text"],
                                     "output_modalities": ["decisions"]},
                }]})
            else:
                self.send_json(404, {"error": "not found"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError as exc:
                self.send_json(400, {"error": f"invalid JSON: {exc}"})
                return
            if self.path.rstrip("/") != "/v1/systemone":
                self.send_json(404, {"error": "not found"})
                return
            try:
                self.send_json(200, service.decide(body))
            except ValueError as exc:
                self.send_json(422, {"error": str(exc)})
            except urllib.error.HTTPError as exc:
                self.send_json(502, {"error": f"backend HTTP {exc.code}: "
                                              f"{exc.read().decode(errors='replace')[:500]}"})
            except (urllib.error.URLError, TimeoutError) as exc:
                self.send_json(504, {"error": f"backend unavailable: {exc}"})
            except Exception as exc:  # noqa: BLE001 - report, never crash the server
                self.send_json(500, {"error": f"{type(exc).__name__}: {exc}"})

    return Handler


def port_pids(port: int) -> list[int]:
    output = subprocess.run(["lsof", "-ti", f"tcp:{port}"], capture_output=True, text=True).stdout
    return [int(value) for value in output.split() if value.strip().isdigit()]


def stop(ports: list[int]) -> None:
    for port in ports:
        for pid in port_pids(port):
            try:
                os.kill(pid, signal.SIGTERM)
                print(f"stopped pid {pid} on :{port}")
            except ProcessLookupError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Valen-Decision-1.5 int4 System One shim")
    parser.add_argument("--model-dir", default=os.environ.get("VALEN_INT4_MODEL_DIR", str(DEFAULT_MODEL_DIR)))
    parser.add_argument("--model", default=os.environ.get("VALEN_INT4_MODEL"))
    parser.add_argument("--head", default=os.environ.get("VALEN_INT4_HEAD"))
    parser.add_argument("--tokenizer", default=os.environ.get("VALEN_INT4_TOKENIZER"))
    parser.add_argument("--server", default=os.environ.get("VALEN_INT4_SERVER", str(DEFAULT_SERVER)))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", DEFAULT_PORT)))
    parser.add_argument("--backend-port", type=int,
                        default=int(os.environ.get("VALEN_INT4_BACKEND_PORT", DEFAULT_BACKEND_PORT)))
    parser.add_argument("--ngl", default=os.environ.get("VALEN_INT4_NGL", "99"))
    parser.add_argument("--ctx", type=int, default=int(os.environ.get("VALEN_INT4_CTX", "4096")))
    parser.add_argument("--device", default=os.environ.get("VALEN_INT4_DEVICE", "Vulkan0"))
    parser.add_argument("--model-name", default=os.environ.get("VALEN_INT4_MODEL_NAME", DEFAULT_MODEL_NAME))
    parser.add_argument("--log", default=os.environ.get("VALEN_INT4_LOG",
                                                        "/tmp/opencode/valen-int4-backend.log"))
    parser.add_argument("--restart", action="store_true", help="stop whatever holds the ports first")
    parser.add_argument("--status", action="store_true", help="report whether the slot is up")
    parser.add_argument("--stop", action="store_true", help="stop the shim and its backend")
    args = parser.parse_args()
    args.ctx = int(args.ctx)

    if args.status:
        for port in (args.port, args.backend_port):
            print(f":{port} {'UP' if ValenInt4.health(port) else 'DOWN'}")
        return 0
    if args.stop:
        stop([args.port, args.backend_port])
        return 0
    if args.restart:
        stop([args.port, args.backend_port])
    elif ValenInt4.health(args.port):
        print(f":{args.port} is already serving — pass --restart to replace it")
        return 1

    service = ValenInt4(args)
    service.load()
    service.start_backend()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(service))
    httpd.daemon_threads = True
    print(f"Valen-Decision-1.5 int4 on http://127.0.0.1:{args.port}  "
          f"(POST /v1/systemone, backend {service.backend})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        if service.process is not None:
            service.process.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
