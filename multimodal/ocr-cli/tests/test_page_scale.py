import sys
import unittest
from pathlib import Path
from unittest.mock import patch

MODULES = Path(__file__).resolve().parents[1] / "modules"
sys.path.insert(0, str(MODULES))

import ocr_engine


class TestPageScale(unittest.TestCase):
    def test_supersamples_an_a4_page_at_400_dpi(self):
        with patch.object(ocr_engine, "_pillow", return_value=object()):
            self.assertAlmostEqual(ocr_engine.page_scale(595, 842), 400 / 72, places=4)

    def test_never_drops_below_the_target_longest_edge(self):
        with patch.object(ocr_engine, "_pillow", return_value=object()):
            self.assertAlmostEqual(ocr_engine.page_scale(216, 216), 2048 / 216, places=4)

    def test_falls_back_to_the_target_without_pillow(self):
        with patch.object(ocr_engine, "_pillow", return_value=None):
            self.assertAlmostEqual(ocr_engine.page_scale(595, 842), 2048 / 842, places=4)

    def test_render_dpi_is_overridable(self):
        with patch.object(ocr_engine, "_pillow", return_value=object()), \
                patch.object(ocr_engine, "RENDER_DPI", 300):
            self.assertAlmostEqual(ocr_engine.page_scale(595, 842), 300 / 72, places=4)


if __name__ == "__main__":
    unittest.main()
