"""ColBERT scorer core: token-embedding encoder + MaxSim scoring.

The class wraps an int8 ONNX encoder and a HF ``tokenizers`` tokenizer. The
token-level helpers (prefix, attention mask, MaxSim matrix, min-max normalize,
abstention) are plain numpy and importable without onnxruntime/tokenizers so
the unit tests can exercise them with no model present.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

import numpy as np

# Default token ids / lengths from onnx_config.json (see shared contract).
QUERY_PREFIX_ID = 50368
DOCUMENT_PREFIX_ID = 50369
MASK_PAD_ID = 50284
QUERY_LENGTH = 48
DOCUMENT_LENGTH = 300
EMBEDDING_DIM = 128


@dataclass
class ColbertConfig:
    query_prefix_id: int = QUERY_PREFIX_ID
    document_prefix_id: int = DOCUMENT_PREFIX_ID
    pad_id: int = MASK_PAD_ID
    mask_id: int = MASK_PAD_ID
    query_length: int = QUERY_LENGTH
    document_length: int = DOCUMENT_LENGTH
    embedding_dim: int = EMBEDDING_DIM
    do_query_expansion: bool = False
    skiplist_words: tuple = ()
    skiplist_ids: frozenset = field(default_factory=frozenset)
    do_lower_case: bool = False

    @classmethod
    def from_json(cls, path: Path | str) -> "ColbertConfig":
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return cls(
            query_prefix_id=data.get("query_prefix_id", QUERY_PREFIX_ID),
            document_prefix_id=data.get("document_prefix_id", DOCUMENT_PREFIX_ID),
            pad_id=data.get("pad_id", data.get("mask_id", MASK_PAD_ID)),
            mask_id=data.get("mask_id", data.get("pad_id", MASK_PAD_ID)),
            query_length=data.get("query_length", QUERY_LENGTH),
            document_length=data.get("document_length", DOCUMENT_LENGTH),
            embedding_dim=data.get("embedding_dim", EMBEDDING_DIM),
            do_query_expansion=data.get("do_query_expansion", False),
            skiplist_words=tuple(data.get("skiplist_words", [])),
            do_lower_case=data.get("do_lower_case", False),
        )


def apply_prefix(token_ids: Sequence[int], is_query: bool, cfg: ColbertConfig) -> list[int]:
    """Prepend the [Q] / [D] prefix id. No [MASK] padding is ever inserted."""
    prefix = cfg.query_prefix_id if is_query else cfg.document_prefix_id
    return [prefix, *token_ids]


def truncate_tokens(token_ids: Sequence[int], max_len: int) -> list[int]:
    """Truncate a prefixed token list to ``max_len`` (already includes prefix)."""
    return list(token_ids[:max_len])


def build_attention_mask(ids: Sequence[int], cfg: ColbertConfig) -> list[int]:
    """1 for real tokens, 0 for skiplist punctuation tokens and pad tokens."""
    skiplist = set(cfg.skiplist_ids)
    pad = cfg.pad_id
    return [0 if (i == pad or i in skiplist) else 1 for i in ids]


def l2_normalize(x: np.ndarray) -> np.ndarray:
    """L2-normalize each row of ``x`` to unit length."""
    x = np.asarray(x, dtype=np.float32)
    if x.size == 0:
        return x
    norms = np.linalg.norm(x, axis=-1, keepdims=True)
    norms = np.maximum(norms, 1e-12)
    return x / norms


def maxsim_matrix(q: np.ndarray, d: np.ndarray) -> float:
    """MaxSim: sum over query tokens of the max dot product against document tokens."""
    q = np.asarray(q, dtype=np.float32)
    d = np.asarray(d, dtype=np.float32)
    if q.size == 0 or d.size == 0:
        return 0.0
    sims = q @ d.T  # [n_q, n_d]
    return float(sims.max(axis=1).sum())


def normalize_scores(scores: Sequence[float]) -> np.ndarray:
    """Min-max normalize ``scores`` into [0, 1]."""
    arr = np.asarray(scores, dtype=np.float32)
    if arr.size == 0:
        return arr
    lo = float(arr.min())
    hi = float(arr.max())
    if hi - lo < 1e-12:
        return np.zeros_like(arr)
    return (arr - lo) / (hi - lo)


def should_abstain(norm_scores: Sequence[float], floor: float) -> np.ndarray:
    """True where the normalized score falls below ``floor`` (do not route)."""
    arr = np.asarray(norm_scores, dtype=np.float32)
    return arr < floor


class ColbertScorer:
    """Encodes queries/documents into L2-normalized token embeddings and scores them."""

    def __init__(self, model_dir: Path | str, threads: int | None = None):
        model_dir = Path(model_dir)
        self.cfg = ColbertConfig.from_json(model_dir / "onnx_config.json")

        import onnxruntime as ort
        from tokenizers import Tokenizer

        self._tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))

        so = ort.SessionOptions()
        if threads is not None:
            so.intra_op_num_threads = threads
            so.inter_op_num_threads = 1
        self._session = ort.InferenceSession(
            str(model_dir / "model_int8.onnx"), so, providers=["CPUExecutionProvider"]
        )

        self.cfg.skiplist_ids = self._skiplist_ids()

        self._input_ids_name = self._input_name("input_ids", 0)
        self._mask_name = self._input_name("attention_mask", 1)
        self._output_names = [o.name for o in self._session.get_outputs()]

    def _input_name(self, key: str, fallback: int) -> str:
        for i in self._session.get_inputs():
            if key in i.name:
                return i.name
        return self._session.get_inputs()[fallback].name

    def _skiplist_ids(self) -> frozenset:
        ids: set[int] = set()
        for word in self.cfg.skiplist_words:
            enc = self._tokenizer.encode(word, add_special_tokens=False)
            ids.update(enc.ids)
        return frozenset(ids)

    def _encode(self, text: str, is_query: bool) -> np.ndarray:
        enc = self._tokenizer.encode(text, add_special_tokens=False)
        ids = apply_prefix(enc.ids, is_query, self.cfg)
        max_len = self.cfg.query_length if is_query else self.cfg.document_length
        ids = truncate_tokens(ids, max_len)
        # Pad to the model's configured length exactly like probe_onnx.py does;
        # padded positions get attention 0 and are dropped before MaxSim.
        padded_ids = list(ids) + [self.cfg.pad_id] * (max_len - len(ids))
        attention_ids = [1] * len(ids) + [0] * (max_len - len(ids))
        score_mask = build_attention_mask(padded_ids, self.cfg)

        input_ids = np.asarray([padded_ids], dtype=np.int64)
        attention_mask = np.asarray([attention_ids], dtype=np.int64)
        feeds = {self._input_ids_name: input_ids, self._mask_name: attention_mask}
        outputs = self._session.run(self._output_names, feeds)
        token_emb = np.asarray(outputs[0][0], dtype=np.float32)  # [n_tok, dim]
        # The ONNX graph emits a vector at every position, including pad and
        # skiplist tokens. Those positions are masked out of attention, so they
        # must also be excluded from MaxSim or an unrelated suffix inflates the
        # score. Keep only active positions (probe_onnx.py does the same).
        keep = np.asarray(score_mask, dtype=bool)[: token_emb.shape[0]]
        token_emb = token_emb[keep]
        return l2_normalize(token_emb)

    def encode_query(self, text: str) -> np.ndarray:
        """Return [n_q, dim] float32 token embeddings with L2-normalized rows."""
        return self._encode(text, is_query=True)

    def encode_documents(self, texts: Sequence[str]) -> list[np.ndarray]:
        """Return one [n_d, dim] embedding per document."""
        return [self._encode(t, is_query=False) for t in texts]

    @staticmethod
    def maxsim(q: np.ndarray, d: np.ndarray) -> float:
        return maxsim_matrix(q, d)

    @staticmethod
    def normalize(scores: Sequence[float]) -> np.ndarray:
        return normalize_scores(scores)
