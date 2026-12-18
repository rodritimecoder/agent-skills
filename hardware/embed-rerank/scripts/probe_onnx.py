#!/usr/bin/env python3
"""ONNX runtime + asset probe for GTE-ModernColBERT-v1 (ColBERT router, slice 1)."""

import argparse
import json
import sys
import urllib.request
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

ASSETS_PATH = Path(__file__).resolve().parent.parent / "config" / "assets.json"
RESULT_PATH = Path("/tmp/opencode/colbert_probe.json")

QUERY_TEXT = "Mars is the Red Planet."
DOC_TEXT = "Mars, known for its reddish appearance, is often referred to as the Red Planet."


def load_assets():
    with open(ASSETS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def download_assets(cfg):
    cache = Path(cfg["cache_dir"])
    cache.mkdir(parents=True, exist_ok=True)
    base = cfg["base_url"]
    report = {}
    for rel, expected in cfg["files"].items():
        dest = cache / rel
        if dest.exists() and dest.stat().st_size == expected:
            report[rel] = {"status": "skipped", "bytes": expected}
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(dest) + ".part")
        req = urllib.request.Request(
            base + rel, headers={"User-Agent": "colbert-router-probe/1.0"}
        )
        got = 0
        with urllib.request.urlopen(req) as resp, open(tmp, "wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                got += len(chunk)
        if got != expected:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(
                f"size mismatch for {rel}: downloaded {got}, expected {expected}"
            )
        tmp.replace(dest)
        report[rel] = {"status": "downloaded", "bytes": got}
    return report


def build_session(cfg):
    cache = Path(cfg["cache_dir"])
    return ort.InferenceSession(
        str(cache / "model_int8.onnx"), providers=["CPUExecutionProvider"]
    )


def describe(session):
    inputs = [
        {"name": i.name, "shape": list(i.shape), "type": i.type}
        for i in session.get_inputs()
    ]
    outputs = [
        {"name": o.name, "shape": list(o.shape), "type": o.type}
        for o in session.get_outputs()
    ]
    return inputs, outputs


def encode(text, prefix_id, max_len, pad_id, tokenizer):
    ids = tokenizer.encode(text, add_special_tokens=False).ids
    ids = [prefix_id] + list(ids)
    ids = ids[:max_len]
    n_pad = max_len - len(ids)
    mask = [1] * len(ids) + [0] * n_pad
    ids = ids + [pad_id] * n_pad
    return np.asarray(ids, dtype=np.int64), np.asarray(mask, dtype=np.int64)


def skiplist_token_ids(tokenizer, skiplist_words):
    skip = set()
    for word in skiplist_words:
        for tok_id in tokenizer.encode(word, add_special_tokens=False).ids:
            skip.add(tok_id)
    return skip


def active_token_mask(ids, attn, skip_ids, pad_id):
    mask = np.asarray(attn, dtype=bool)
    for i, tok_id in enumerate(ids):
        if int(tok_id) == pad_id or int(tok_id) in skip_ids:
            mask[i] = False
    return mask


def maxsim(q_emb, d_emb, q_mask, d_mask):
    q = q_emb[q_mask]
    d = d_emb[d_mask]
    if q.size == 0 or d.size == 0:
        return 0.0
    qn = q / np.linalg.norm(q, axis=-1, keepdims=True)
    dn = d / np.linalg.norm(d, axis=-1, keepdims=True)
    sim = qn @ dn.T
    return float(np.max(sim, axis=-1).sum())


def run_probe():
    cfg = load_assets()
    assets = download_assets(cfg)
    cache = Path(cfg["cache_dir"])

    with open(cache / "onnx_config.json", "r", encoding="utf-8") as f:
        onnx_cfg = json.load(f)
    with open(cache / "config.json", "r", encoding="utf-8") as f:
        model_cfg = json.load(f)

    query_prefix_id = onnx_cfg["query_prefix_id"]
    document_prefix_id = onnx_cfg["document_prefix_id"]
    pad_id = int(onnx_cfg.get("pad_token_id", onnx_cfg.get("mask_token_id", 50284)))
    query_length = int(onnx_cfg["query_length"])
    document_length = int(onnx_cfg["document_length"])
    do_query_expansion = bool(onnx_cfg.get("do_query_expansion", False))
    skiplist_words = onnx_cfg.get("skiplist_words", [])
    embedding_dim = int(onnx_cfg.get("embedding_dim", 128))
    hidden_size = int(model_cfg.get("hidden_size", 768))

    tokenizer = Tokenizer.from_file(str(cache / "tokenizer.json"))
    skip_ids = skiplist_token_ids(tokenizer, skiplist_words)

    q_ids, q_attn = encode(
        QUERY_TEXT, query_prefix_id, query_length, pad_id, tokenizer
    )
    d_ids, d_attn = encode(
        DOC_TEXT, document_prefix_id, document_length, pad_id, tokenizer
    )

    session = build_session(cfg)
    inputs, outputs = describe(session)

    def run_embedding(ids, attn):
        feeds = {}
        for inp in session.get_inputs():
            name = inp.name
            if "attention_mask" in name:
                feeds[name] = attn.reshape(1, -1)
            elif "input_ids" in name:
                feeds[name] = ids.reshape(1, -1)
            elif "token_type_ids" in name:
                feeds[name] = np.zeros((1, len(ids)), dtype=np.int64)
            else:
                raise RuntimeError(f"unexpected model input: {name}")
        out = session.run(None, feeds)
        return out[0][0]

    q_emb = run_embedding(q_ids, q_attn)
    d_emb = run_embedding(d_ids, d_attn)
    out_names = [o.name for o in session.get_outputs()]

    last_dim = int(q_emb.shape[-1])
    projection_folded = last_dim == embedding_dim

    q_mask = active_token_mask(q_ids, q_attn, skip_ids, pad_id)
    d_mask = active_token_mask(d_ids, d_attn, skip_ids, pad_id)
    ms = maxsim(q_emb, d_emb, q_mask, d_mask)

    result = {
        "repo_id": cfg["repo_id"],
        "model": "model_int8.onnx",
        "cache_dir": cfg["cache_dir"],
        "assets": assets,
        "onnx_config": {
            "query_prefix_id": query_prefix_id,
            "document_prefix_id": document_prefix_id,
            "pad_token_id": pad_id,
            "mask_token_id": int(onnx_cfg.get("mask_token_id", 50284)),
            "query_length": query_length,
            "document_length": document_length,
            "embedding_dim": embedding_dim,
            "do_query_expansion": do_query_expansion,
            "do_lower_case": bool(onnx_cfg.get("do_lower_case", False)),
            "skiplist_words": skiplist_words,
        },
        "inputs": inputs,
        "outputs": outputs,
        "output_names": out_names,
        "query": {
            "text": QUERY_TEXT,
            "prefix_id": query_prefix_id,
            "num_active_tokens": int(q_mask.sum()),
            "token_embedding_shape": list(q_emb.shape),
            "last_dim": last_dim,
        },
        "document": {
            "text": DOC_TEXT,
            "prefix_id": document_prefix_id,
            "num_active_tokens": int(d_mask.sum()),
            "token_embedding_shape": list(d_emb.shape),
            "last_dim": last_dim,
        },
        "maxsim": ms,
        "base_hidden_size": hidden_size,
        "projection_folded": projection_folded,
        "projection_folded_explanation": (
            f"ONNX output last dim is {last_dim}; embedding_dim is {embedding_dim}. "
            f"{'The 768->128 projection IS folded into the ONNX graph (output is already 128-dim).'
               if projection_folded
               else 'The 768->128 projection is NOT folded in: output is still the base hidden size, '
                    'so an explicit projection step would be required.'}"
        ),
    }

    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(RESULT_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    return result


def render_human(result):
    lines = []
    lines.append(f"repo_id: {result['repo_id']}")
    lines.append(f"model: {result['model']}")
    lines.append("assets:")
    for rel, info in result["assets"].items():
        lines.append(f"  {rel}: {info['status']} ({info['bytes']} bytes)")
    lines.append("inputs:")
    for inp in result["inputs"]:
        lines.append(f"  {inp['name']}: shape={inp['shape']} type={inp['type']}")
    lines.append("outputs:")
    for outp in result["outputs"]:
        lines.append(f"  {outp['name']}: shape={outp['shape']} type={outp['type']}")
    lines.append(
        f"query embedding shape: {result['query']['token_embedding_shape']} "
        f"(active tokens={result['query']['num_active_tokens']})"
    )
    lines.append(
        f"document embedding shape: {result['document']['token_embedding_shape']} "
        f"(active tokens={result['document']['num_active_tokens']})"
    )
    lines.append(f"last dim: {result['query']['last_dim']}")
    lines.append(f"MaxSim: {result['maxsim']}")
    lines.append(f"projection_folded: {result['projection_folded']}")
    lines.append(result["projection_folded_explanation"])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="probe_onnx.py", description="Probe GTE-ModernColBERT-v1 ONNX assets."
    )
    parser.add_argument("command", nargs="?", default="probe", choices=["probe"])
    parser.add_argument("--json", action="store_true", help="emit JSON to stdout")
    args = parser.parse_args(argv)

    result = run_probe()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(render_human(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
