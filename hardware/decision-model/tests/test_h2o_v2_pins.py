#!/usr/bin/env python3
"""v2 pins, mode defaults and revision-scoped Vulkan paths for h2o_serve.py.

    python3 hardware/decision-model/tests/test_h2o_v2_pins.py -v

No network, no GPU, no downloads: only the module's constants, path helpers
and argument parser are exercised.
"""
import sys
import unittest
from pathlib import Path

MODULES = Path(__file__).resolve().parents[1] / "modules"
sys.path.insert(0, str(MODULES))

import h2o_serve


class TestV2Pins(unittest.TestCase):
    def test_bootstrap_pin(self):
        self.assertEqual(h2o_serve.BOOTSTRAP_REVISION, "8a15e8470b3b98f10fa2aa3f9567f8db57bbe4fb")
        self.assertEqual(h2o_serve.BOOTSTRAP_SHA256,
                         "7705586566dd032170355e281188970a1428147ec732ab8144448f0a34a27225")

    def test_package_and_artifact_revisions(self):
        self.assertEqual(h2o_serve.PACKAGE_REVISION, "c76cf6b36f4ac7cd2648b9226b8b74f7685e61eb")
        self.assertEqual(h2o_serve.ARTIFACT_REVISION, "d8787d8be339849d1228f638cf8a6895f88f78e0")

    def test_pinned_llamacpp_is_build_11773(self):
        self.assertEqual(h2o_serve.PINNED_LLAMACPP, "7e3eeee0480902c90cbdff172f407dc063cf0770")

    def test_model_pin(self):
        self.assertEqual(h2o_serve.MODEL_FILE, "h2o-lightning-4b-stock-Q5_K_M.gguf")
        self.assertEqual(h2o_serve.MODEL_SHA256,
                         "84fa0afc3d27e1a390659bc16a2606f06e734fb1b867bb3573918d95ceef3753")
        self.assertEqual(h2o_serve.MODEL_BYTES, 3_074_987_072)

    def test_projector_pin(self):
        self.assertEqual(h2o_serve.PROJECTOR_FILE, "mmproj-lightning-f16.gguf")
        self.assertEqual(h2o_serve.PROJECTOR_SHA256,
                         "ff1270df723c5b4d5d47667749a3689fd3bcd15181388b42cc8bdf41b96b1298")
        self.assertEqual(h2o_serve.PROJECTOR_BYTES, 672_423_424)


class TestModeAndVariants(unittest.TestCase):
    def test_default_mode_is_jevbench(self):
        self.assertEqual(h2o_serve.DEFAULT_MODE, "jevbench")
        self.assertEqual(h2o_serve.MODES, ("aa", "decision_index", "jevbench"))

    def test_variants_are_the_v2_set(self):
        self.assertEqual(
            h2o_serve.VARIANTS,
            ("BF16", "Q8_0", "Q5_K_M", "Q4_K_M", "IQ3_XXS", "mixed-IQ3_XXS"),
        )

    def test_parser_defaults(self):
        args = h2o_serve.parser().parse_args([])
        self.assertEqual(args.mode, "jevbench")
        self.assertEqual(args.variant, "Q5_K_M")
        self.assertEqual(args.context, 40960)

    def test_parser_mode_choices(self):
        parser = h2o_serve.parser()
        for mode in h2o_serve.MODES:
            self.assertEqual(parser.parse_args(["--mode", mode]).mode, mode)
        with self.assertRaises(SystemExit):
            parser.parse_args(["--mode", "auto"])

    def test_parser_variant_choices(self):
        parser = h2o_serve.parser()
        for variant in h2o_serve.VARIANTS:
            self.assertEqual(parser.parse_args(["--variant", variant]).variant, variant)
        with self.assertRaises(SystemExit):
            parser.parse_args(["--variant", "IQ2_XXS"])


class TestRevisionScopedPaths(unittest.TestCase):
    cache = Path("/tmp/h2o-cache")

    def test_source_is_revision_scoped(self):
        self.assertEqual(
            h2o_serve.vulkan_source_dir(self.cache),
            self.cache / "backend-vulkan-source-7e3eeee04" / "llama.cpp",
        )

    def test_build_and_receipt_are_revision_scoped(self):
        self.assertEqual(h2o_serve.vulkan_build_dir(self.cache), self.cache / "backend-vulkan-7e3eeee04")
        self.assertEqual(h2o_serve.vulkan_receipt_path(self.cache),
                         self.cache / "backend-vulkan-7e3eeee04-receipt.json")

    def test_old_directories_are_never_reused(self):
        legacy = {self.cache / "backend", self.cache / "backend" / "llama.cpp",
                  self.cache / "backend-vulkan", self.cache / "backend-vulkan-receipt.json"}
        for path in (h2o_serve.vulkan_source_dir(self.cache), h2o_serve.vulkan_build_dir(self.cache),
                     h2o_serve.vulkan_receipt_path(self.cache)):
            self.assertIn("7e3eeee04", path.relative_to(self.cache).parts[0])
            self.assertNotIn(path, legacy)
            self.assertNotEqual(path, self.cache / "backend-vulkan")
            self.assertNotEqual(path.parent, self.cache / "backend")


class TestVulkanCmakeArgs(unittest.TestCase):
    def test_spirv_headers_flag_shape(self):
        if not (h2o_serve.SPIRV_HEADERS / "share" / "cmake" / "SPIRV-Headers").is_dir():
            self.skipTest("SPIRV-Headers not installed")
        args = h2o_serve.vulkan_cmake_args()
        self.assertIn(f"-DSPIRV-Headers_DIR={h2o_serve.SPIRV_HEADERS}/share/cmake/SPIRV-Headers", args)
        self.assertIn(f"-DCMAKE_PREFIX_PATH={h2o_serve.SPIRV_HEADERS}", args)
        self.assertIn(f"-DGGML_VULKAN_SPIRV_INCLUDE_DIR={h2o_serve.SPIRV_HEADERS}/include", args)
        self.assertIn(f"-DCMAKE_CXX_FLAGS=-isystem {h2o_serve.SPIRV_HEADERS}/include", args)


if __name__ == "__main__":
    unittest.main()
