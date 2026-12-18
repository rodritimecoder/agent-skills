#!/usr/bin/env python3
"""Unit tests for colbert_scorer.py — pure helpers, no ONNX/model download."""

import sys
import unittest
from pathlib import Path

import numpy as np

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import colbert_scorer as cs  # noqa: E402


class TestPrefix(unittest.TestCase):
    def test_query_prefix_id(self):
        cfg = cs.ColbertConfig()
        self.assertEqual(cs.apply_prefix([10, 11, 12], True, cfg), [50368, 10, 11, 12])

    def test_document_prefix_id(self):
        cfg = cs.ColbertConfig()
        self.assertEqual(cs.apply_prefix([10, 11], False, cfg), [50369, 10, 11])

    def test_no_mask_padding(self):
        cfg = cs.ColbertConfig()
        tokens = list(range(100, 130))  # 30 tokens
        out = cs.apply_prefix(tokens, True, cfg)
        self.assertNotIn(50284, out)  # no [MASK]/pad token inserted
        self.assertEqual(len(out), len(tokens) + 1)  # prefix only, never padded to 32


class TestTruncation(unittest.TestCase):
    def test_query_cap(self):
        cfg = cs.ColbertConfig()
        tokens = list(range(1000, 1100))  # 100 tokens
        prefixed = cs.apply_prefix(tokens, True, cfg)
        self.assertEqual(len(cs.truncate_tokens(prefixed, cfg.query_length)), 48)

    def test_document_cap(self):
        cfg = cs.ColbertConfig()
        tokens = list(range(1000, 1400))  # 400 tokens
        prefixed = cs.apply_prefix(tokens, False, cfg)
        self.assertEqual(len(cs.truncate_tokens(prefixed, cfg.document_length)), 300)

    def test_no_truncation_when_short(self):
        cfg = cs.ColbertConfig()
        self.assertEqual(cs.truncate_tokens([1, 2, 3], cfg.query_length), [1, 2, 3])


class TestAttentionMask(unittest.TestCase):
    def test_skiplist_and_pad_masked(self):
        cfg = cs.ColbertConfig(skiplist_ids=frozenset({7, 9}), pad_id=50284)
        mask = cs.build_attention_mask([1, 7, 2, 50284, 9, 3], cfg)
        self.assertEqual(mask, [1, 0, 1, 0, 0, 1])

    def test_prefix_not_masked(self):
        cfg = cs.ColbertConfig()
        self.assertEqual(cs.build_attention_mask([50368, 5, 6], cfg), [1, 1, 1])


class TestL2Normalize(unittest.TestCase):
    def test_row_norms_are_one(self):
        rng = np.random.default_rng(0)
        x = rng.standard_normal((5, 128)).astype(np.float32)
        y = cs.l2_normalize(x)
        np.testing.assert_allclose(np.linalg.norm(y, axis=1), np.ones(5), atol=1e-5)

    def test_zero_row_is_finite(self):
        y = cs.l2_normalize(np.zeros((2, 4), dtype=np.float32))
        self.assertTrue(np.all(np.isfinite(y)))


class TestMaxSim(unittest.TestCase):
    def test_hand_computed(self):
        # L2-normalized rows so dot product == cosine similarity.
        q = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
        d = np.array([[1.0, 0.0], [0.0, 1.0], [0.6, 0.8]], dtype=np.float32)
        # q0 max dot = 1.0 (d0); q1 max dot = 1.0 (d1); sum = 2.0
        self.assertAlmostEqual(cs.maxsim_matrix(q, d), 2.0, places=6)
        self.assertAlmostEqual(cs.ColbertScorer.maxsim(q, d), 2.0, places=6)


class TestNormalize(unittest.TestCase):
    def test_minmax(self):
        out = cs.normalize_scores([2.0, 4.0, 10.0])
        np.testing.assert_allclose(out, np.array([0.0, 0.25, 1.0], dtype=np.float32), atol=1e-6)

    def test_staticmethod_path(self):
        self.assertEqual(cs.ColbertScorer.normalize([0.0, 2.0]).shape, (2,))


class TestAbstain(unittest.TestCase):
    def test_below_above_floor(self):
        norm = np.array([0.1, 0.49, 0.5, 0.51, 0.9], dtype=np.float32)
        out = cs.should_abstain(norm, 0.5)
        np.testing.assert_array_equal(out, np.array([True, True, False, False, False]))


if __name__ == "__main__":
    unittest.main()
