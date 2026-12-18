#!/usr/bin/env python3
"""Control probe: a judge in the request path (artefact 06).

The Celsius collision: a cached "Celsius to Fahrenheit" answer scored 0.998
against "What's the formula for converting Fahrenheit to Celsius?" -- higher
than the best true rewording (0.990). No threshold separates correctness from
similarity. These probes reproduce that setup with a direction-blind embedder
so the collision clears any threshold, then prove:

  * with the judge in the path, the opposite-direction collision is NOT served;
  * an equivalent paraphrase IS served;
  * a negative control: without the judge the collision WOULD be served (the
    gate can fail -- this is the bug the judge exists to prevent);
  * the small-model judge parses YES/NO and fails closed on garbage/errors.

Run with stdlib unittest (pytest is not installed on this box):
    python3 -m unittest discover -s glitch-cat/semantic-cache/tests \
        -p 'test_judge_in_path.py' -v
    python3 glitch-cat/semantic-cache/tests/test_judge_in_path.py
"""
import hashlib
import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SKILL = TESTS.parent
sys.path.insert(0, str(SKILL / "modules"))

from cache_engine import SemanticCache
from judge import DirectionalJudge, SmallModelJudge, build_judge, direction

# Words that carry no direction and no distinguishing content. Conversion
# verbs are dropped so a true paraphrase lands on the same vector as the seed.
_STOP = {
    "what", "s", "the", "formula", "for", "convert", "converting", "conversion",
    "how", "do", "i", "to", "into", "of", "is", "a", "in", "equivalent",
    "degrees", "degree", "deg", "and", "add", "multiply", "by", "please",
}
_UNIT = {"fahrenheit": "F", "f": "F", "celsius": "C", "centigrade": "C",
         "c": "C", "kelvin": "K"}


class DirectionBlindEmbedder:
    """Simulates a dense embedder that ignores word order (artefact 06's model).

    Built from the SET of content tokens, so "Celsius to Fahrenheit",
    "Fahrenheit to Celsius", and "How do I convert Celsius to Fahrenheit?"
    all collapse to {C, F} and score cosine 1.0. Direction is invisible to the
    vector; only the judge can separate the collision from a real rewording.
    """

    def __init__(self):
        self.last_source = "test-direction-blind"

    def embed(self, text):
        toks = set()
        for w in __import__("re").findall(r"[a-z0-9]+", (text or "").lower()):
            core = w.lstrip("0123456789")  # "100F" -> "F"
            if not core or core in _STOP:
                continue
            toks.add(_UNIT.get(core, core))
        vec = [0.0] * 32
        for tok in toks:
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            vec[int.from_bytes(digest, "big") % len(vec)] += 1.0
        norm = math.sqrt(sum(x * x for x in vec))
        if norm:
            vec = [x / norm for x in vec]
        return vec


COLLISION = "What's the formula for converting Fahrenheit to Celsius?"
PARAPHRASE = "How do I convert Celsius to Fahrenheit?"
SEED = "Celsius to Fahrenheit"
ANSWER = "Multiply by 9/5 and add 32: 100 C = 212 F."
THRESHOLD = 0.90  # every probe below clears this on similarity alone


class JudgeInPathTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="judge_in_path_")
        self.cache = SemanticCache(Path(self.td) / "cache.db", embedder=DirectionBlindEmbedder())
        self.cache.set(SEED, ANSWER)
        self.judge = DirectionalJudge()

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_01_collision_not_served_before_hit(self):
        """Near-identical, opposite meaning: candidate clears threshold, judge rejects."""
        res = self.cache.get(COLLISION, threshold=THRESHOLD, judge=self.judge)
        self.assertGreaterEqual(res["similarity"], THRESHOLD,
                                "the collision must clear the threshold for the judge to matter")
        self.assertFalse(res["hit"])
        self.assertEqual(res["reason"], "judge_rejected")
        self.assertEqual(res["judge_reason"], "direction_flip")
        self.assertEqual(res["rejected_id"], 1)
        self.assertEqual(res["matched_query"], SEED)
        self.assertNotIn("answer", res, "a rejected candidate must not be served")
        self.assertEqual(self.cache.stats()["total_cache_hits"], 0,
                         "a refusal is not a hit: the row stays cold")

    def test_02_equivalent_paraphrase_served(self):
        """Same meaning, different words: the judge accepts the cached answer."""
        res = self.cache.get(PARAPHRASE, threshold=THRESHOLD, judge=self.judge)
        self.assertTrue(res["hit"])
        self.assertEqual(res["answer"], ANSWER)
        self.assertEqual(res["matched_query"], SEED)
        self.assertEqual(res["hit_count"], 1)
        self.assertEqual(self.cache.stats()["total_cache_hits"], 1)

    def test_03_negative_control_without_judge_would_serve_wrong_answer(self):
        """Gate that cannot fail is not a gate: prove the bug the judge prevents."""
        res = self.cache.get(COLLISION, threshold=THRESHOLD, judge=None)
        self.assertTrue(res["hit"],
                        "without a judge the 1.0 collision is served -- that is the gap in artefact 06")
        self.assertEqual(res["answer"], ANSWER,
                         "the inverted formula would be handed to the user")
        self.assertEqual(self.cache.stats()["total_cache_hits"], 1)

    def test_04_direction_flips_all_rejected(self):
        flips = [
            "Fahrenheit to Celsius",
            "Convert Fahrenheit into Celsius",
            "What's the Celsius equivalent of 100F",
            "100 F to C conversion",
        ]
        for q in flips:
            with self.subTest(q=q):
                self.assertEqual(direction(q), ("F", "C"), q)
                res = self.cache.get(q, threshold=THRESHOLD, judge=self.judge)
                self.assertFalse(res["hit"], f"direction flip served from cache: {q}")
                self.assertEqual(res["judge_reason"], "direction_flip")

    def test_05_true_paraphrases_all_served(self):
        paras = [
            "Celsius to Fahrenheit",
            "How do I convert Celsius to Fahrenheit?",
            "What is the formula for Celsius -> Fahrenheit?",
            "Convert Celsius into Fahrenheit please",
        ]
        for q in paras:
            with self.subTest(q=q):
                self.assertEqual(direction(q), ("C", "F"), q)
                res = self.cache.get(q, threshold=THRESHOLD, judge=self.judge)
                self.assertTrue(res["hit"], f"true paraphrase missed: {q}")
                self.assertEqual(res["answer"], ANSWER)

    def test_06_small_model_judge_parses_verdict_and_fails_closed(self):
        yes = SmallModelJudge(client=lambda payload: "YES.")
        self.assertTrue(yes("q", "c", "a").accept)
        no = SmallModelJudge(client=lambda payload: "NO - opposite direction.")
        v = no("q", "c", "a")
        self.assertFalse(v.accept)
        self.assertEqual(v.reason, "model_rejected")
        junk = SmallModelJudge(client=lambda payload: "maybe, probably")
        self.assertEqual(junk("q", "c", "a").reason, "unparseable")

        def boom(payload):
            raise RuntimeError("model down")

        err = SmallModelJudge(client=boom)
        v = err("q", "c", "a")
        self.assertFalse(v.accept)
        self.assertEqual(v.reason, "judge_error")

        # No endpoint and no client is a miss, not an accidental hit.
        offline = SmallModelJudge(endpoint=None, timeout=0.2)
        self.assertFalse(offline("q", "c", "a").accept)

    def test_07_model_judge_wired_into_the_request_path(self):
        """SmallModelJudge works as the cache's before-hit callable."""
        mj = SmallModelJudge(client=lambda payload: "NO")
        res = self.cache.get(COLLISION, threshold=THRESHOLD, judge=mj)
        self.assertFalse(res["hit"])
        self.assertEqual(res["judge_reason"], "model_rejected")

        mj = SmallModelJudge(client=lambda payload: "YES")
        res = self.cache.get(PARAPHRASE, threshold=THRESHOLD, judge=mj)
        self.assertTrue(res["hit"])

    def test_08_judge_never_called_without_a_candidate(self):
        calls = []

        def spy(query, cached, answer):
            calls.append((query, cached, answer))
            return True

        res = self.cache.get("What is the capital city of Australia?",
                             threshold=THRESHOLD, judge=spy)
        self.assertFalse(res["hit"])
        self.assertNotIn("reason", res)
        self.assertEqual(calls, [], "judge must not run on a clean miss")

    def test_09_auto_factory_offline_default_is_a_real_judge(self):
        self.assertIsInstance(build_judge(endpoint=None), DirectionalJudge)
        self.assertIsInstance(build_judge(endpoint="http://127.0.0.1:1/v1/chat/completions"),
                              SmallModelJudge)


if __name__ == "__main__":
    print("\nRunning judge-in-path control probes (artefact 06):")
    suite = unittest.TestLoader().loadTestsFromTestCase(JudgeInPathTest)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
