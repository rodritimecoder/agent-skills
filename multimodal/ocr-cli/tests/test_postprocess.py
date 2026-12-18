#!/usr/bin/env python3
"""CPU-only tests for the grounding parser and the Markdown cleanup profiles.

No model server, no GPU, no fixtures: these cover the pure text paths that the
integration suite in test_ocr.py cannot reach without :8082 up.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "modules"))

from grounding import HEADER_FOOTER, parse_blocks, to_markdown  # noqa: E402
from ocr_engine import (  # noqa: E402
    PAGE_LONGEST_EDGE,
    SAMPLING_TEMPERATURE,
    SAMPLING_TOP_P,
    OCREngine,
    page_matrix,
)
from postprocess_ocr_markdown import cleanup  # noqa: E402

GROUNDED = """\
![header](100,20,900,40) Journal of Things, vol. 4
![title](100,60,900,90) ## 2.2 Results
![text](100,100,480,200) The left column starts here.
![text+](500,100,880,200) and continues across the column break.
![footnote](100,940,900,960) 1. See appendix.
![page_number](490,970,510,990) 7
"""


class TestGrounding(unittest.TestCase):
    def test_parse_blocks_reads_marker_and_continuation(self):
        blocks = parse_blocks(GROUNDED)
        self.assertEqual([b["label"] for b in blocks],
                         ["header", "title", "text", "text", "footnote", "page_number"])
        self.assertEqual(blocks[0]["bbox"], [100, 20, 900, 40])
        self.assertFalse(blocks[2]["continues"])
        self.assertTrue(blocks[3]["continues"])

    def test_continuation_rejoins_the_paragraph(self):
        blocks = parse_blocks(GROUNDED)
        text = to_markdown(blocks)
        self.assertIn("The left column starts here. and continues across the column break.", text)
        self.assertEqual(text.count("\n\n"), 4)

    def test_drop_removes_chrome_but_keeps_the_body(self):
        blocks = parse_blocks(GROUNDED)
        text = to_markdown(blocks, drop=HEADER_FOOTER)
        self.assertNotIn("Journal of Things", text)
        self.assertNotIn("See appendix", text)
        self.assertNotIn("\n7", text)
        self.assertIn("2.2 Results", text)
        self.assertIn("continues across", text)

    def test_continuation_without_a_kept_predecessor_starts_a_part(self):
        blocks = parse_blocks("![header](0,0,10,10) Running head\n![text+](0,20,10,30) Body.")
        text = to_markdown(blocks, drop=HEADER_FOOTER)
        self.assertEqual(text, "Body.")

    def test_unknown_label_still_parses(self):
        blocks = parse_blocks("![signature](1,2,3,4) J. Doe")
        self.assertEqual(blocks[0]["label"], "signature")
        self.assertEqual(to_markdown(blocks), "J. Doe")


class TestCleanupProfiles(unittest.TestCase):
    def test_none_is_not_a_profile(self):
        with self.assertRaises(ValueError):
            cleanup("x", profile="none")

    def test_pp1_normalizes_table_spacing_and_leaders(self):
        src = "| metric | value |\n| --- | --- |\n| ratio | 12 : 5 |\n| name | Description .... |\n"
        out, counts = cleanup(src, profile="pp1")
        self.assertIn("12:5", out)
        self.assertNotIn("....", out)
        self.assertEqual(counts["normalized_table_spacing_cells"], 1)
        self.assertEqual(counts["removed_table_leaders"], 1)

    def test_pp1_normalizes_simple_prose_math_but_keeps_equations(self):
        src = ("The symbol $\\alpha$ appears in this sentence a lot.\n"
               "The rule is $a = b$ here.\n"
               "The word $alpha$ is an identifier, not Greek.\n")
        out, _ = cleanup(src, profile="pp1")
        self.assertIn("The symbol α appears", out)
        self.assertIn("$a = b$", out)          # equations keep their delimiters
        self.assertIn("$alpha$", out)          # a bare multi-letter word abstains

    def test_pp1_leaves_code_fences_alone(self):
        src = "```\n$alpha$ stays verbatim in code\n```\n"
        out, _ = cleanup(src, profile="pp1")
        self.assertEqual(out, src)

    def test_pp2_recovers_escaped_inline_math(self):
        src = "The value \\$x^2\\$ is positive in this sentence.\n"
        out, counts = cleanup(src, profile="pp2")
        self.assertIn("$x^2$", out)
        self.assertGreaterEqual(counts["repaired_pairs"], 1)

    def test_pp2_leaves_a_lone_escaped_price(self):
        src = "It costs \\$5 at the counter today.\n"
        out, _ = cleanup(src, profile="pp2")
        self.assertIn("\\$5", out)

    def test_pp3_keeps_leaders_and_repairs_dollars(self):
        src = ("| name | Description .... |\n| --- | --- |\n| ratio | 12 : 5 |\n\n"
               "The value \\$x^2\\$ is fine here.\n")
        out, _ = cleanup(src, profile="pp3")
        self.assertIn("....", out)          # PP3 preserves table leaders
        self.assertIn("$x^2$", out)         # PP3 still repairs escaped math
        self.assertIn("12:5", out)
        pp1_out, _ = cleanup(src, profile="pp1")
        self.assertNotIn("....", pp1_out)   # PP1 strips them: the profiles differ

    def test_pp1_fixes_html_table_cells(self):
        # The model emits HTML tables, not pipe tables, so this is the real path.
        src = ("<table>\n<tr><td>$\\diamond$ 4</td><td>$\\frac{1}{2}$</td>"
               "<td>12 : 5</td></tr>\n</table>\n")
        out, _ = cleanup(src, profile="pp1")
        self.assertIn("◊ 4", out)            # a bare glyph becomes text
        self.assertIn("$\\frac{1}{2}$", out)  # a real formula is preserved
        self.assertIn("12:5", out)

    def test_idempotent_on_clean_markdown(self):
        src = "# Title\n\nA plain paragraph with no math or tables.\n"
        for profile in ("pp1", "pp2", "pp3"):
            self.assertEqual(cleanup(src, profile=profile)[0], src, profile)


class TestGroundedRendering(unittest.TestCase):
    def engine(self):
        return OCREngine()

    def test_render_merges_continuations_and_drops_chrome(self):
        markdown, assets = self.engine()._render_grounded(
            GROUNDED, Path("unused.png"), None, "", drop=HEADER_FOOTER, postprocess="none"
        )
        self.assertEqual(assets, [])
        self.assertIn("# 2.2 Results", markdown)
        self.assertIn("here. and continues", markdown)
        self.assertNotIn("Journal of Things", markdown)

    def test_figure_description_survives_without_an_assets_dir(self):
        raw = "![title](0,0,10,10) Fig demo\n![image](0,10,10,20) A red bicycle."
        markdown, assets = self.engine()._render_grounded(raw, Path("unused.png"), None, "")
        self.assertEqual(assets, [])
        self.assertEqual(markdown, "# Fig demo\n\nA red bicycle.")

    def test_chart_html_is_kept_and_plain_chart_text_is_kept_without_assets(self):
        raw = ("![chart](0,0,10,10) <table><tr><td>a</td></tr></table>\n"
               "![chart](0,20,10,30) a rising line")
        markdown, _ = self.engine()._render_grounded(raw, Path("unused.png"), None, "")
        # With no assets directory there is nothing to crop, so a description is
        # the only thing keeping the block's content: it stays as text.
        self.assertIn("<table>", markdown)
        self.assertIn("a rising line", markdown)

    def test_postprocess_profile_is_applied(self):
        raw = "![table](0,0,10,10) | metric | value |\n| --- | --- |\n| ratio | 12 : 5 |"
        plain, _ = self.engine()._render_grounded(raw, Path("unused.png"), None, "", postprocess="none")
        cleaned, _ = self.engine()._render_grounded(raw, Path("unused.png"), None, "", postprocess="pp1")
        self.assertIn("12 : 5", plain)
        self.assertIn("12:5", cleaned)


class TestSamplingPayload(unittest.TestCase):
    """Greedy decoding is the failure mode this guards: temp 0 makes the model loop."""

    def test_request_is_not_greedy(self):
        import json

        captured = {}

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()

        def fake_urlopen(request, **kwargs):
            captured["body"] = json.loads(request.data.decode())
            return FakeResponse()

        from unittest import mock

        engine = OCREngine()
        with mock.patch.object(OCREngine, "is_lighton_online", return_value=True), \
                mock.patch("ocr_engine.urllib.request.urlopen", fake_urlopen):
            engine.ocr_image_lighton(b"not-an-image")

        body = captured["body"]
        self.assertEqual(body["temperature"], SAMPLING_TEMPERATURE)
        self.assertEqual(body["top_p"], SAMPLING_TOP_P)
        self.assertGreater(body["temperature"], 0.0)
        self.assertLessEqual(body["top_p"], 1.0)

    def test_defaults_match_the_model_card(self):
        import os

        if "OCR_TEMPERATURE" in os.environ or "OCR_TOP_P" in os.environ:
            self.skipTest("an OCR_TEMPERATURE/OCR_TOP_P override is set")
        self.assertEqual(SAMPLING_TEMPERATURE, 0.1)
        self.assertEqual(SAMPLING_TOP_P, 1.0)


class TestPageRender(unittest.TestCase):
    def setUp(self):
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("PyMuPDF lives in the skill venv (~/.venvs/ocr)")

    def test_pdf_page_renders_at_the_model_page_size(self):
        import pymupdf

        doc = pymupdf.open()
        page = doc.new_page()  # a default page is smaller than the model's page size
        pix = page.get_pixmap(matrix=page_matrix(page), alpha=False)
        self.assertEqual(max(pix.width, pix.height), PAGE_LONGEST_EDGE)

    def test_the_old_fixed_zoom_was_too_small(self):
        import pymupdf

        # 2.0 on a default page stays under 2048, so the projector had to upsample.
        doc = pymupdf.open()
        page = doc.new_page()
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2.0, 2.0), alpha=False)
        self.assertLess(max(pix.width, pix.height), PAGE_LONGEST_EDGE)


if __name__ == "__main__":
    unittest.main(verbosity=2)

