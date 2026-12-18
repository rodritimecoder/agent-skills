#!/usr/bin/env python3
"""Gate tests for design-pack verify (static) and check (runtime behaviour)."""

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import design_pack

DESIGN_PACK = SCRIPTS / "design_pack.py"
LOOK = ROOT / "looks" / "glitch-console"
FAIL_CONTROL = ROOT / "tests" / "fail_control.html"
M3_LOOK = ROOT / "looks" / "material3-expressive"
FAIL_CONTROL_M3 = ROOT / "tests" / "fail_control_m3.html"


def run_check(files: list[str], *extra: str) -> subprocess.CompletedProcess:
    """Run the runtime check, skipping when this host has no browser runner.

    `check` exits 3 when playwright is not importable — a runner the checkout
    cannot install for itself. The static `verify` gates still run everywhere.
    """
    proc = subprocess.run(
        [sys.executable, str(DESIGN_PACK), "check", *files, *extra, "--json"],
        capture_output=True,
        text=True,
    )
    if proc.returncode == 3:
        raise unittest.SkipTest((proc.stderr or proc.stdout).strip()[:200])
    return proc


def _load_look_config(look_name: str):
    for fn_name in (
        "load_look_config",
        "load_look",
        "load_config",
        "get_look_config",
        "read_look_config",
    ):
        loader = getattr(design_pack, fn_name, None)
        if callable(loader):
            return loader(look_name)
    cfg_path = design_pack.LOOKS / look_name / "look.json"
    if cfg_path.exists():
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    return {}


class TestDesignPackGates(unittest.TestCase):
    def test_verify_passes_glitch_console(self):
        proc = subprocess.run(
            [sys.executable, str(DESIGN_PACK), "verify", str(LOOK), "--json"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["pass"])
        self.assertEqual(data["fail_count"], 0)
        self.assertEqual(data["warn_count"], 0)

    def test_verify_fails_on_control(self):
        proc = subprocess.run(
            [sys.executable, str(DESIGN_PACK), "verify", str(FAIL_CONTROL), "--json"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 1)
        data = json.loads(proc.stdout)
        self.assertFalse(data["pass"])
        self.assertGreaterEqual(data["fail_count"], 4)

    def test_check_passes_glitch_console(self):
        proc = run_check([str(LOOK)])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["pass"])

    def test_check_fails_on_control(self):
        proc = run_check(
            [str(FAIL_CONTROL)],
            "--look",
            "glitch-console",
            "--viewports",
            "375x812,1280x800",
        )
        self.assertEqual(proc.returncode, 1)
        data = json.loads(proc.stdout)
        self.assertFalse(data["pass"])
        checks_hit = {iss["check"] for iss in data["targets"][0]["issues"]}
        self.assertTrue(
            {"viewport", "overlap", "primitive", "type-floor", "contrast", "latency"}.issubset(
                checks_hit
            ),
            f"Expected all defect checks to trigger, got {checks_hit}",
        )

    def test_verify_rejects_border_width_as_radius(self):
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / "bad_radius.html"
            page.write_text(
                "<!doctype html><html><head><style>"
                ".box { border-radius: 3px; }"
                "</style></head><body></body></html>\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(DESIGN_PACK), "verify", str(page), "--json"],
                capture_output=True,
                text=True,
            )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertFalse(data["pass"])
        self.assertTrue(
            any("corner radius outside the look: 3px" in msg for msg in data["files"][0]["fail"]),
            data,
        )

    def test_verify_rejects_implicit_ease_and_allows_stepped(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "implicit_ease.html"
            bad.write_text(
                "<!doctype html><html><head><style>"
                ".fade { transition: opacity 200ms; }"
                "</style></head><body></body></html>\n",
                encoding="utf-8",
            )
            good = Path(d) / "stepped.html"
            good.write_text(
                "<!doctype html><html><head><style>"
                ".snap { transition: none; animation: blink 1s steps(2, start) infinite; }"
                "</style></head><body></body></html>\n",
                encoding="utf-8",
            )
            bad_proc = subprocess.run(
                [sys.executable, str(DESIGN_PACK), "verify", str(bad), "--json"],
                capture_output=True,
                text=True,
            )
            good_proc = subprocess.run(
                [sys.executable, str(DESIGN_PACK), "verify", str(good), "--json"],
                capture_output=True,
                text=True,
            )
        self.assertEqual(bad_proc.returncode, 1, bad_proc.stdout + bad_proc.stderr)
        bad_data = json.loads(bad_proc.stdout)
        self.assertFalse(bad_data["pass"])
        self.assertTrue(
            any("eased motion" in msg for msg in bad_data["files"][0]["fail"]),
            bad_data,
        )
        self.assertEqual(good_proc.returncode, 0, good_proc.stdout + good_proc.stderr)
        good_data = json.loads(good_proc.stdout)
        self.assertTrue(good_data["pass"])

    def test_sprite_all_only_lists_maps_without_ragged_rows(self):
        proc = subprocess.run(
            [sys.executable, str(DESIGN_PACK), "sprite", "all"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("conductor", proc.stdout)
        self.assertNotIn("walk", proc.stdout)
        self.assertNotIn("ragged", proc.stdout)

    def test_verify_autodetects_look_from_path(self):
        proc = subprocess.run(
            [sys.executable, str(DESIGN_PACK), "verify", str(LOOK / "pack.html"), "--json"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["look"], "glitch-console")
        self.assertTrue(data["pass"])

    def test_load_tokens_preserves_light_and_dark_values_and_exact_func_colours(self):
        with tempfile.TemporaryDirectory() as d:
            tmp_looks = Path(d)
            look_name = "synth-theme"
            look_dir = tmp_looks / look_name
            look_dir.mkdir()
            (look_dir / "tokens.css").write_text(
                ":root {\n"
                "  --md-primary: #6750a4;\n"
                "  --md-shadow-key: rgba(29, 27, 32, 0.16);\n"
                "  --fs-md: 14px;\n"
                "  --r-md: 12px;\n"
                "}\n"
                '[data-theme="dark"] {\n'
                "  --md-primary: #d0bcff;\n"
                "}\n",
                encoding="utf-8",
            )
            (look_dir / "look.json").write_text(
                json.dumps(
                    {
                        "tokens": {
                            "font_prefixes": ["--font-"],
                            "size_prefixes": ["--fs-"],
                            "radius_prefixes": ["--r-"],
                            "allow_color_mix_with_vars": False,
                        },
                        "motion": {
                            "mode": "stepped",
                            "allow_keywords": [
                                "none",
                                "inherit",
                                "initial",
                                "unset",
                                "revert",
                                "linear",
                            ],
                            "allow_steps": True,
                            "allow_linear": True,
                        },
                    }
                ),
                encoding="utf-8",
            )
            good = Path(d) / "good.html"
            good.write_text(
                "<!doctype html><html><head><style>\n"
                ".box {\n"
                "  color: #6750a4;\n"
                "  background: #d0bcff;\n"
                "  box-shadow: 0 2px 4px rgba(29, 27, 32, 0.16);\n"
                "  font-size: 14px;\n"
                "  border-radius: 12px;\n"
                "}\n"
                "</style></head><body></body></html>\n",
                encoding="utf-8",
            )
            bad = Path(d) / "bad.html"
            bad.write_text(
                "<!doctype html><html><head><style>\n"
                ".box {\n"
                "  color: #6750a4;\n"
                "  background: rgba(255, 0, 0, 0.5);\n"
                "}\n"
                "</style></head><body></body></html>\n",
                encoding="utf-8",
            )
            with mock.patch.object(design_pack, "LOOKS", tmp_looks):
                tokens = design_pack.load_tokens(look_name)
                look_config = _load_look_config(look_name)
                raw_primary = tokens["--md-primary"]
                primaries = (
                    {raw_primary.lower()}
                    if isinstance(raw_primary, str)
                    else {v.lower() for v in raw_primary}
                )
                self.assertIn("#6750a4", primaries)
                self.assertIn("#d0bcff", primaries)
                good_fail, good_warn = design_pack.check(good, tokens, look_config)
                self.assertEqual(good_fail + good_warn, [])
                bad_fail, _bad_warn = design_pack.check(bad, tokens, look_config)
                self.assertTrue(bad_fail)

    def test_declared_curves_policy_isolates_from_stepped(self):
        with tempfile.TemporaryDirectory() as d:
            tmp_looks = Path(d)
            look_name = "synth-curves"
            look_dir = tmp_looks / look_name
            look_dir.mkdir()
            (look_dir / "look.json").write_text(
                json.dumps(
                    {
                        "motion": {
                            "mode": "declared-curves",
                            "allow_keywords": [
                                "none",
                                "inherit",
                                "initial",
                                "unset",
                                "revert",
                                "linear",
                            ],
                            "allow_steps": False,
                            "allow_linear": True,
                            "curve_token_prefixes": ["--ease-"],
                            "duration_token_prefixes": ["--dur-"],
                        },
                        "tokens": {
                            "font_prefixes": ["--font-"],
                            "size_prefixes": ["--fs-"],
                            "radius_prefixes": ["--r-"],
                            "allow_color_mix_with_vars": True,
                        },
                    }
                ),
                encoding="utf-8",
            )
            (look_dir / "tokens.css").write_text(
                ":root {\n"
                "  --md-primary: #6750a4;\n"
                "  --ease-fast: cubic-bezier(0.42, 1.67, 0.21, 0.90);\n"
                "  --dur-fast: 350ms;\n"
                "  --r-full: 9999px;\n"
                "  --r-sm: 8px;\n"
                "  --fs-md: 14px;\n"
                "  --font-plain: Roboto, sans-serif;\n"
                "}\n",
                encoding="utf-8",
            )
            good = Path(d) / "good.html"
            good.write_text(
                "<!doctype html><html><head><style>\n"
                ".chip {\n"
                "  transition: border-radius var(--dur-fast) var(--ease-fast), color var(--dur-fast) linear;\n"
                "  background: color-mix(in srgb, var(--md-primary) 10%, transparent);\n"
                "  border-radius: var(--r-full) var(--r-sm);\n"
                "  --md-font-size: 9px;\n"
                "}\n"
                "</style></head><body><p>transition: hello; animation: fade</p></body></html>\n",
                encoding="utf-8",
            )
            bad_cases = [
                ("named-ease", "transition: opacity 200ms ease;", False),
                ("implicit-ease", "transition: opacity 200ms;", False),
                (
                    "undeclared-curve",
                    "transition: transform 350ms cubic-bezier(0.1, 0.2, 0.3, 0.4);",
                    False,
                ),
                ("off-ladder-duration", "transition: opacity 250ms var(--ease-fast);", False),
                ("stepped-rejected", "animation: blink 1s steps(2, start) infinite;", False),
                (
                    "undeclared-hex-in-color-mix",
                    "background: color-mix(in srgb, #ff00ff 10%, transparent);",
                    True,
                ),
            ]
            with mock.patch.object(design_pack, "LOOKS", tmp_looks):
                tokens = design_pack.load_tokens(look_name)
                look_config = _load_look_config(look_name)
                good_fail, good_warn = design_pack.check(good, tokens, look_config)
                self.assertEqual(good_fail + good_warn, [])
                for idx, (label, decl, hard_fail) in enumerate(bad_cases):
                    with self.subTest(case=label):
                        bad_page = Path(d) / f"bad_{idx}_{label}.html"
                        bad_page.write_text(
                            f"<!doctype html><html><head><style>.bad {{ {decl} }}</style></head><body></body></html>\n",
                            encoding="utf-8",
                        )
                        fail, warn = design_pack.check(bad_page, tokens, look_config)
                        if hard_fail:
                            self.assertTrue(fail, f"Expected hard fail for {label}: {decl}")
                        else:
                            self.assertTrue(
                                fail + warn,
                                f"Expected failure/warning for {label}: {decl}",
                            )

    def test_check_neutral_mode_does_not_leak_glitch_console_rules(self):
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / "neutral.html"
            page.write_text(
                "<!doctype html>\n"
                '<html lang="en">\n'
                "<head>\n"
                '<meta charset="utf-8">\n'
                '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
                "<title>neutral mode check</title>\n"
                "</head>\n"
                '<body style="margin:0;background:#ffffff;color:#111111;">\n'
                '<div class="win" style="background:#ffffff;color:#111111;padding:16px;">'
                '<button type="button" style="background:#111111;color:#ffffff;font-size:16px;padding:8px 16px;">OK</button>'
                "</div>\n"
                "</body>\n"
                "</html>\n",
                encoding="utf-8",
            )
            proc = run_check([str(page)], "--viewports", "375x812,1280x800")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["pass"])

    def test_no_hardcoded_glitch_selectors_in_engine(self):
        forbidden = (".win", ".keybar", ".stage", ".comm-dot", "vst3-min", "#0e1118")
        for filename in ("check_components.py", "check_runner.mjs"):
            content = (SCRIPTS / filename).read_text(encoding="utf-8").lower()
            for token in forbidden:
                self.assertNotIn(
                    token,
                    content,
                    f"Hardcoded glitch-console token {token!r} found in {filename}",
                )

    def test_sprite_command_handles_non_sprite_look(self):
        with tempfile.TemporaryDirectory() as d:
            tmp_looks = Path(d)
            look_dir = tmp_looks / "no-sprites"
            look_dir.mkdir()
            (look_dir / "tokens.css").write_text(":root { --c-bg: #ffffff; }\n", encoding="utf-8")
            (look_dir / "look.json").write_text(
                json.dumps({"sprites": {"enabled": False}}),
                encoding="utf-8",
            )
            stderr = io.StringIO()
            with mock.patch.object(design_pack, "LOOKS", tmp_looks):
                with mock.patch.object(
                    sys, "argv", ["design-pack", "sprite", "all", "--look", "no-sprites"]
                ):
                    with contextlib.redirect_stderr(stderr):
                        try:
                            rc = design_pack.main()
                        except SystemExit as exc:
                            rc = exc.code if isinstance(exc.code, int) else 1
        self.assertEqual(rc, 2, stderr.getvalue())
        self.assertIn("does not define sprites", stderr.getvalue())

    def test_verify_passes_material3_expressive(self):
        proc = subprocess.run(
            [sys.executable, str(DESIGN_PACK), "verify", str(M3_LOOK), "--json"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["look"], "material3-expressive")
        self.assertTrue(data["pass"])
        self.assertEqual(data["fail_count"], 0)
        self.assertEqual(data["warn_count"], 0)

    def test_verify_fails_on_m3_control(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(DESIGN_PACK),
                "verify",
                "--look",
                "material3-expressive",
                str(FAIL_CONTROL_M3),
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["look"], "material3-expressive")
        self.assertFalse(data["pass"])
        fails = data["files"][0]["fail"]
        self.assertTrue(any("undeclared colour #ff00ff" in msg for msg in fails), fails)
        self.assertTrue(any("undeclared colour rgba(" in msg for msg in fails), fails)
        self.assertTrue(any("color-mix()" in msg for msg in fails), fails)
        self.assertTrue(any("font not in the pack:" in msg for msg in fails), fails)
        self.assertTrue(any("type size off the scale: 9px" in msg for msg in fails), fails)
        self.assertTrue(
            any("corner radius outside the look: 13px" in msg for msg in fails), fails
        )
        self.assertTrue(any("ease-in-out" in msg for msg in fails), fails)
        self.assertTrue(
            any("stepped motion" in msg and "steps(" in msg for msg in fails), fails
        )

    def test_verify_fails_on_pi_console_control(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(DESIGN_PACK),
                "verify",
                "--look",
                "pi-console",
                str(ROOT / "tests" / "fail_control_pi.html"),
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["look"], "pi-console")
        self.assertFalse(data["pass"])
        fails = data["files"][0]["fail"]
        self.assertEqual(len(fails), 1, fails)
        self.assertTrue(any("undeclared colour #ff0000" in msg for msg in fails), fails)

    def test_check_passes_material3_expressive(self):
        proc = run_check([str(M3_LOOK)])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["look"], "material3-expressive")
        self.assertTrue(data["pass"])
        self.assertGreaterEqual(len(data["targets"]), 1)
        m3_vps = _load_look_config("material3-expressive")["check"]["viewports"]
        self.assertEqual(len(m3_vps), 7)
        expected = {f"{theme}:{vp}" for theme in ("light", "dark") for vp in m3_vps}
        for target in data["targets"]:
            vp_names = [v["viewport"] for v in target["viewports"]]
            self.assertEqual(len(vp_names), 14, vp_names)
            self.assertTrue(any(v.startswith("light:") for v in vp_names), vp_names)
            self.assertTrue(any(v.startswith("dark:") for v in vp_names), vp_names)
            self.assertEqual(set(vp_names), expected)

    def test_material3_pages_wire_the_motion_engine(self):
        engine = M3_LOOK / "motion.js"
        self.assertTrue(engine.exists(), "motion.js is missing from the look")
        pages = {
            M3_LOOK / "pack.html": 'src="motion.js"',
            M3_LOOK / "examples" / "workspace.html": 'src="../motion.js"',
            M3_LOOK / "examples" / "settings.html": 'src="../motion.js"',
            M3_LOOK / "examples" / "motion.html": 'src="../motion.js"',
        }
        for page, needle in pages.items():
            text = page.read_text(encoding="utf-8")
            self.assertIn(needle, text, f"{page.name} does not load the motion engine")
            self.assertNotIn("pack-poly-svg", text, f"{page.name} keeps the SMIL demo")
        engine_text = engine.read_text(encoding="utf-8")
        self.assertIn("window.M3Motion = M3Motion", engine_text)
        self.assertIn("module.exports = M3Motion", engine_text)
        pack = (M3_LOOK / "pack.html").read_text(encoding="utf-8")
        self.assertIn('data-engine="off"', pack)
        self.assertIn("m3-fab-menu__trigger", pack)
        self.assertIn("m3-progress-wavy", pack)

    def test_motion_engine_spring_and_shape_api(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        probe = (
            "const m = require(process.argv[1]);"
            "const css = m.sampleLinearCss('spatialFast');"
            "console.log(JSON.stringify({"
            "keys: Object.keys(m.SPRINGS).length,"
            "shapes: m.SHAPE_NAMES.length,"
            "spatial: m.evalSpring('spatialDefault', 10),"
            "effects: m.evalSpring('effectsDefault', 10),"
            "stops: (css.match(/,/g) || []).length + 1,"
            "morph: m.morphPoints(m.SHAPES.softBurst, m.SHAPES.pentagon, 0.5).length,"
            "path: m.pointsToSvgPath(m.SHAPES.softBurst).startsWith('M ')"
            "}));"
        )
        proc = subprocess.run(
            [node, "-e", probe, str(M3_LOOK / "motion.js")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(data["keys"], 6, data)
        self.assertEqual(data["shapes"], 7, data)
        self.assertAlmostEqual(data["spatial"], 1.0, delta=0.01)
        self.assertAlmostEqual(data["effects"], 1.0, delta=0.01)
        self.assertEqual(data["stops"], 17, data)
        self.assertGreaterEqual(data["morph"], 3)
        self.assertTrue(data["path"])

    def test_check_fails_on_m3_control(self):
        proc = run_check(
            [str(FAIL_CONTROL_M3)],
            "--look",
            "material3-expressive",
            "--viewports",
            "375x812,1280x800",
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["look"], "material3-expressive")
        self.assertFalse(data["pass"])
        checks_hit = {iss["check"] for iss in data["targets"][0]["issues"]}
        self.assertTrue(
            {"viewport", "overlap", "type-floor", "contrast", "latency"}.issubset(
                checks_hit
            ),
            f"Expected all M3 runtime defect checks to trigger, got {checks_hit}",
        )

    def test_cross_pack_isolation(self):
        m3_pack_as_glitch = subprocess.run(
            [
                sys.executable,
                str(DESIGN_PACK),
                "verify",
                "--look",
                "glitch-console",
                str(M3_LOOK / "pack.html"),
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            m3_pack_as_glitch.returncode,
            1,
            m3_pack_as_glitch.stdout + m3_pack_as_glitch.stderr,
        )
        d1 = json.loads(m3_pack_as_glitch.stdout)
        self.assertEqual(d1["look"], "glitch-console")
        self.assertFalse(d1["pass"])
        self.assertGreater(d1["fail_count"], 0)
        self.assertTrue(
            any(
                any(
                    kw in msg
                    for kw in (
                        "undeclared colour",
                        "corner radius",
                        "eased motion",
                        "color-mix()",
                    )
                )
                for msg in d1["files"][0]["fail"]
            ),
            d1,
        )

        glitch_pack_as_m3 = subprocess.run(
            [
                sys.executable,
                str(DESIGN_PACK),
                "verify",
                "--look",
                "material3-expressive",
                str(LOOK / "pack.html"),
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            glitch_pack_as_m3.returncode,
            1,
            glitch_pack_as_m3.stdout + glitch_pack_as_m3.stderr,
        )
        d2 = json.loads(glitch_pack_as_m3.stdout)
        self.assertEqual(d2["look"], "material3-expressive")
        self.assertFalse(d2["pass"])
        self.assertGreater(d2["fail_count"], 0)
        self.assertTrue(
            any(
                any(
                    kw in msg
                    for kw in (
                        "undeclared colour",
                        "font not in the pack",
                        "corner radius",
                        "stepped motion",
                    )
                )
                for msg in d2["files"][0]["fail"]
            ),
            d2,
        )

        m3_css_as_glitch = subprocess.run(
            [
                sys.executable,
                str(DESIGN_PACK),
                "verify",
                "--look",
                "glitch-console",
                str(M3_LOOK / "tokens.css"),
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            m3_css_as_glitch.returncode,
            1,
            m3_css_as_glitch.stdout + m3_css_as_glitch.stderr,
        )
        d3 = json.loads(m3_css_as_glitch.stdout)
        self.assertFalse(d3["pass"])
        f3 = d3["files"][0]["fail"]
        self.assertTrue(any("undeclared colour" in msg for msg in f3), f3)
        self.assertTrue(any("color-mix() not allowed" in msg for msg in f3), f3)
        self.assertTrue(any("eased motion" in msg for msg in f3), f3)

        glitch_css_as_m3 = subprocess.run(
            [
                sys.executable,
                str(DESIGN_PACK),
                "verify",
                "--look",
                "material3-expressive",
                str(LOOK / "tokens.css"),
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            glitch_css_as_m3.returncode,
            1,
            glitch_css_as_m3.stdout + glitch_css_as_m3.stderr,
        )
        d4 = json.loads(glitch_css_as_m3.stdout)
        self.assertFalse(d4["pass"])
        f4 = d4["files"][0]["fail"]
        self.assertTrue(any("undeclared colour" in msg for msg in f4), f4)
        self.assertTrue(any("stepped motion" in msg for msg in f4), f4)


class TestSpriteForgeParticles(unittest.TestCase):
    """sprite-forge particles: synthetic stepped frames must track, replay,
    and fail under mutation — the same discipline as `motion`/`verify`."""

    FORGE = SCRIPTS / "sprite_forge.py"
    TRACE = LOOK / "traces" / "conductor_tells_boot"

    def _synthetic_stage(self, tmp: str) -> Path:
        import sprite_forge
        from PIL import Image, ImageDraw

        frames = []
        positions = [100, 100, 100, 120, 120, 120, 140, 140, 140, 140, 140, 140]
        for i, x in enumerate(positions):
            im = Image.new("RGB", (220, 220), (18, 19, 28))
            dr = ImageDraw.Draw(im)
            dr.rectangle([40, 80, 200, 180], fill=(225, 124, 81))
            dr.rectangle([x, 30, x + 19, 49], fill=(238, 239, 240))
            p = Path(tmp) / f"f_{i:03d}.png"
            im.save(p)
            frames.append(p)
        pitch = 10.0
        per_frame = [sprite_forge.frame_particles(f, sprite_forge.BG_TOL, 12, 6.0, pitch)
                     for f in frames]
        summaries, series = sprite_forge.track_series(
            per_frame, [(40, 80)] * len(frames), pitch)
        steps = sprite_forge.steps_from_series(series)
        stage = Path(tmp) / "stage"
        stage.mkdir()
        (stage / "particles.json").write_text(json.dumps(
            {"pitch": pitch, "tracks": summaries, "steps": steps, "series": series}))
        return stage, steps, summaries

    def test_synthetic_steps_replay_and_mutate_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage, steps, summaries = self._synthetic_stage(tmp)
            self.assertEqual([s["holds"] for s in steps], [3, 3, 6])
            self.assertEqual(len(summaries), 1)
            ok = subprocess.run(
                [sys.executable, str(self.FORGE), "particles-verify", str(stage)],
                capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            bad = subprocess.run(
                [sys.executable, str(self.FORGE), "particles-verify", str(stage),
                 "--mutate", "1"],
                capture_output=True, text=True)
            self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)

    def test_shipped_later_traces_replay(self):
        for stage in ("halo", "ping"):
            trace = LOOK / "traces" / "conductor_tells_later" / stage
            ok = subprocess.run(
                [sys.executable, str(self.FORGE), "particles-verify", str(trace),
                 "--json"],
                capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertTrue(json.loads(ok.stdout)["pass"], stage)
            bad = subprocess.run(
                [sys.executable, str(self.FORGE), "particles-verify", str(trace),
                 "--mutate", "1"],
                capture_output=True, text=True)
            self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)

    def test_shipped_boot_trace_replays(self):
        ok = subprocess.run(
            [sys.executable, str(self.FORGE), "particles-verify", str(self.TRACE),
             "--json"],
            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        report = json.loads(ok.stdout)
        self.assertTrue(report["pass"], report)
        self.assertEqual(report["frames"], 225)
        bad = subprocess.run(
            [sys.executable, str(self.FORGE), "particles-verify", str(self.TRACE),
             "--mutate", "2"],
            capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)


class TestMotionForge(unittest.TestCase):
    """motion-forge: 30 fps extraction, procedural JS scaffolding, OpenFilm capture,
    and closed-loop + mutation negative controls."""

    MFORGE = SCRIPTS / "motion_forge.py"
    MOBIUS_DIR = ROOT / "examples" / "mobius_dg2k"

    def _run_mf(self, *args: str) -> subprocess.CompletedProcess:
        proc = subprocess.run(
            [sys.executable, str(self.MFORGE), *args],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 3:
            raise unittest.SkipTest((proc.stderr or proc.stdout).strip()[:200])
        return proc

    def test_synthetic_30fps_extract_scaffold_verify_and_mutations(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        import math
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            png_dir = tdir / "src_pngs"
            png_dir.mkdir()
            n_frames = 18
            for i in range(n_frames):
                phase = i / (n_frames - 1)
                rx = 90.0 * math.cos(phase * 1.15)
                ry = 90.0
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([120 - rx, 120 - ry, 120 + rx, 120 + ry], fill=(27, 26, 31))
                dr.ellipse([120 - rx * 0.45, 120 - ry * 0.45, 120 + rx * 0.45, 120 + ry * 0.45], fill=(228, 226, 224))
                im.save(png_dir / f"f_{i + 1:04d}.png")

            mp4 = tdir / "clip.mp4"
            enc = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y", "-framerate", "30",
                    "-i", str(png_dir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", str(mp4),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc.returncode, 0, enc.stderr)

            stage = tdir / "stage"
            ext = self._run_mf("extract", str(mp4), "--from", "0", "--to", "0.60", "-o", str(stage), "--json")
            self.assertEqual(ext.returncode, 0, ext.stdout + ext.stderr)
            trace = json.loads(ext.stdout)
            self.assertEqual(trace["window"]["frames"], n_frames)
            self.assertLess(trace["kinematics"]["aspect_min"], 0.55)
            self.assertGreater(trace["kinematics"]["aspect_max"], 0.90)
            heroes = trace.get("heroes") or []
            self.assertGreaterEqual(len(heroes), 3)
            self.assertLessEqual(len(heroes), 5)
            for hero in heroes:
                hpath = stage / hero["file"]
                self.assertTrue(hpath.is_file(), f"missing hero file: {hpath}")
                with Image.open(hpath) as him:
                    self.assertEqual(him.size, (240, 240))

            inspection = trace.get("inspection") or {}
            for key in ("sheet", "heroes_dir", "zooms_dir", "zoom_sheet", "bbox_sheet"):
                self.assertIn(key, inspection)
                self.assertTrue((stage / inspection[key]).exists(), f"missing inspection {key}: {inspection[key]}")
            zooms = trace.get("zooms") or []
            self.assertGreaterEqual(len(zooms), 3)
            self.assertLessEqual(len(zooms), 5)
            for zoom in zooms:
                zpath = stage / zoom["file"]
                self.assertTrue(zpath.is_file(), f"missing zoom file: {zpath}")
                rect = zoom["crop_rect"]
                self.assertTrue(0 <= rect[0] < rect[2] <= 240 and 0 <= rect[1] < rect[3] <= 240, rect)
                with Image.open(zpath) as zim:
                    self.assertGreaterEqual(zim.size[0], 480)
            bbox_im = Image.open(stage / "bbox_sheet.jpg").convert("RGB")
            bpx = bbox_im.load()
            red_px = 0
            cyan_px = 0
            for by in range(bbox_im.size[1]):
                for bx in range(bbox_im.size[0]):
                    pr, pg, pb = bpx[bx, by]
                    if pr > 180 and pg < 120 and pb < 120:
                        red_px += 1
                    elif pg > 150 and pb > 180 and pr < 120:
                        cyan_px += 1
            self.assertGreater(red_px, 50, "bbox_sheet must draw red bbox outlines")
            self.assertGreater(cyan_px, 50, "bbox_sheet must draw cyan hole_bbox outlines")

            out_js = tdir / "out"
            scaf = self._run_mf(
                "scaffold", str(stage), "--name", "ring", "--mode", "keyframe",
                "--period-sec", "1.2", "-o", str(out_js), "--json",
            )
            self.assertEqual(scaf.returncode, 0, scaf.stdout + scaf.stderr)
            html_text = (out_js / "ring.html").read_text(encoding="utf-8")
            self.assertIn("window.film", html_text)

            diff_sheet = tdir / "diff.jpg"
            ok = self._run_mf(
                "verify", str(stage), "--html", str(out_js / "ring.html"),
                "--check-loop", "--period-sec", "1.2",
                "--sheet", str(diff_sheet), "--json",
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            rep = json.loads(ok.stdout)
            self.assertTrue(rep["pass"], rep)
            self.assertEqual(rep["source_mode"], "raw-frames")
            self.assertLessEqual(rep["metrics"]["loop_seam_mae"], 0.03)
            self.assertEqual(rep["metrics"]["determinism_mae"], 0.0)
            self.assertEqual(rep["metrics"]["determinism_frame"], 9)
            self.assertIsNotNone(rep["metrics"]["velocity_mae"])
            self.assertLessEqual(rep["metrics"]["velocity_mae"], 0.35)
            self.assertTrue(diff_sheet.is_file())

            for mut in ("phase", "palette", "seam", "determinism", "velocity"):
                mut_args = [
                    "verify", str(stage), "--html", str(out_js / "ring.html"),
                    "--check-loop", "--period-sec", "1.2", "--mutate", mut, "--json",
                ]
                phase_sheet = tdir / "phase_diff.jpg"
                if mut == "phase":
                    mut_args.extend(["--sheet", str(phase_sheet)])
                bad = self._run_mf(*mut_args)
                self.assertEqual(bad.returncode, 1, f"--mutate {mut} must fail: {bad.stdout}")
                self.assertFalse(json.loads(bad.stdout)["pass"])
                if mut == "phase":
                    with Image.open(phase_sheet) as sim:
                        sim_rgb = sim.convert("RGB")
                        sw, sh = sim_rgb.size
                        spx = sim_rgb.load()
                        has_red = False
                        has_cyan = False
                        for sy in range(24, sh):
                            for sx in range(sw * 2 // 3, sw):
                                r, g, b = spx[sx, sy]
                                if r > 180 and g < 110 and b < 110:
                                    has_red = True
                                elif r < 110 and g > 160 and b > 180:
                                    has_cyan = True
                                if has_red and has_cyan:
                                    break
                            if has_red and has_cyan:
                                break
                        self.assertTrue(has_red and has_cyan, (has_red, has_cyan))

    def test_shipped_mobius_example_verifies_and_mutates_fail(self):
        html = self.MOBIUS_DIR / "mobius.html"
        ok = self._run_mf(
            "verify", str(self.MOBIUS_DIR), "--html", str(html),
            "--check-loop", "--period-sec", "12.0", "--json",
        )
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        rep = json.loads(ok.stdout)
        self.assertTrue(rep["pass"], rep)
        self.assertLessEqual(rep["metrics"]["loop_seam_mae"], 0.03)
        self.assertEqual(rep["metrics"]["determinism_mae"], 0.0)
        self.assertIsNotNone(rep["metrics"]["velocity_mae"])
        self.assertLessEqual(rep["metrics"]["velocity_mae"], 0.35)
        self.assertGreaterEqual(rep["metrics"]["silhouette_iou"], 0.71)

        reqpix = self._run_mf(
            "verify", str(self.MOBIUS_DIR), "--html", str(html),
            "--check-loop", "--period-sec", "12.0", "--require-pixels", "--json",
        )
        self.assertEqual(reqpix.returncode, 1, reqpix.stdout + reqpix.stderr)
        req_rep = json.loads(reqpix.stdout)
        self.assertFalse(req_rep["pass"])
        self.assertEqual(req_rep["source_mode"], "trace-synthetic")
        self.assertIsNone(req_rep["metrics"]["pixel_mae"])
        self.assertTrue(
            any("pixel_mae unavailable" in f for f in req_rep["failed_checks"]),
            req_rep["failed_checks"],
        )

        with tempfile.TemporaryDirectory() as tmp:
            cap = self._run_mf(
                "capture", str(html), "-o", tmp,
                "--fps", "30", "--frames", "89", "--width", "420", "--height", "420",
                "--loop-end-sec", "12.0", "--check-determinism", "--json",
            )
            self.assertEqual(cap.returncode, 0, cap.stdout + cap.stderr)
            rend_dir = Path(tmp) / "rendered"
            for mut in ("phase", "palette", "seam", "determinism", "velocity"):
                bad = self._run_mf(
                    "verify", str(self.MOBIUS_DIR), "--rendered", str(rend_dir),
                    "--check-loop", "--period-sec", "12.0", "--mutate", mut, "--json",
                )
                self.assertEqual(bad.returncode, 1, f"mobius --mutate {mut} must fail: {bad.stdout}")
                self.assertFalse(json.loads(bad.stdout)["pass"])

        chk = run_check([str(html)])
        self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)
        self.assertTrue(json.loads(chk.stdout)["pass"])

    def test_fit3d_shifts_mutation_and_pose_smoke(self):
        import math
        from PIL import Image, ImageChops, ImageDraw

        fit3d = Path(__file__).resolve().parent.parent / "scripts" / "fit3d.py"
        self.assertTrue(fit3d.is_file(), f"missing shipped fitter: {fit3d}")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            frames_dir = stage / "frames"
            frames_dir.mkdir(parents=True)
            n = 8
            series = []
            for i in range(n):
                rx = 95.0 - 3.0 * i
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([120 - rx, 120 - 85, 120 + rx, 120 + 85], fill=(27, 26, 31))
                dr.ellipse([120 - rx * 0.45, 120 - 38, 120 + rx * 0.45, 120 + 38], fill=(228, 226, 224))
                im.save(frames_dir / f"f_{i + 1:05d}.png")
                series.append({"frame": i + 1, "t_sec": round(i / 30.0, 4), "cx_norm": 0.5, "cy_norm": 0.5})
            trace = {
                "schema": "motion-forge.trace.v1",
                "window": {"crop_wh": [240, 240], "fps": 30.0, "frames": n, "duration_sec": n / 30.0},
                "params": {"bg_tol": 35, "close_px": 5, "work_width": 210},
                "series": series,
            }
            (stage / "trace.json").write_text(json.dumps(trace), encoding="utf-8")

            def run_fit3d(*argv):
                cp = subprocess.run([sys.executable, str(fit3d), *argv], capture_output=True, text=True, timeout=600)
                self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
                return json.loads(cp.stdout)

            ident = run_fit3d("shifts", str(stage), "--rendered", str(frames_dir), "--stride", "2")
            for s in ident["shifts"]:
                self.assertLessEqual(abs(s["dx_px210"]), 2, s)
                self.assertLessEqual(abs(s["dy_px210"]), 2, s)

            rend2 = root / "rend2"
            rend2.mkdir()
            for p in sorted(frames_dir.glob("f_*.png")):
                ImageChops.offset(Image.open(p).convert("RGB"), 6, -4).save(rend2 / p.name)
            shifted = run_fit3d("shifts", str(stage), "--rendered", str(rend2), "--stride", "2")
            dxs = sorted(s["dx_px210"] for s in shifted["shifts"])
            dys = sorted(s["dy_px210"] for s in shifted["shifts"])
            med_dx = dxs[len(dxs) // 2]
            med_dy = dys[len(dys) // 2]
            self.assertTrue(-8 <= med_dx <= -3, f"render offset +6px@240 must measure correction dx~-5@210, got {med_dx}: {shifted['shifts']}")
            self.assertTrue(2 <= med_dy <= 6, f"render offset -4px@240 must measure correction dy~+3@210, got {med_dy}: {shifted['shifts']}")

            pose = run_fit3d("pose", str(stage), "--stride", "3", "--nu", "48", "--max-evals", "80")
            diag = pose["diagnostics"]
            self.assertIsNotNone(diag["loop_safe"])
            self.assertLessEqual(diag["total_mismatch"], min(diag["init_mismatch"]))
            yaw_k = pose["params_js"]["yawRate"] * 12.0 / (2 * math.pi)
            self.assertAlmostEqual(yaw_k, round(yaw_k), places=3)

    def test_stateful_js_fails_out_of_order_determinism(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            png_dir = tdir / "src_pngs"
            png_dir.mkdir()
            n_frames = 6
            for i in range(n_frames):
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([120 - 75, 120 - 75, 120 + 75, 120 + 75], fill=(27, 26, 31))
                im.save(png_dir / f"f_{i + 1:04d}.png")

            mp4 = tdir / "clip.mp4"
            enc = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y", "-framerate", "30",
                    "-i", str(png_dir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", str(mp4),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc.returncode, 0, enc.stderr)

            stage = tdir / "stage"
            ext = self._run_mf("extract", str(mp4), "--from", "0", "--to", "0.20", "-o", str(stage), "--json")
            self.assertEqual(ext.returncode, 0, ext.stdout + ext.stderr)
            trace = json.loads(ext.stdout)
            actual_n = trace["window"]["frames"]
            self.assertGreaterEqual(actual_n, 4)

            stateful_html = tdir / "stateful.html"
            stateful_html.write_text(
                f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>stateful</title></head>
<body style="margin:0;background:#18181c;">
  <canvas id="stage" width="420" height="420" style="display:block;border:none;"></canvas>
  <script>
    const canvas = document.getElementById("stage");
    const ctx = canvas.getContext("2d", {{ willReadFrequently: true }});
    let calls = 0;
    window.film = {{
      frame(tSec) {{
        calls += 1;
        const shift = calls > {actual_n} ? 110 : 0;
        ctx.fillStyle = "#e4e2e0";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = "#1b1a1f";
        ctx.beginPath();
        ctx.arc(210 + shift, 210, 131.25, 0, Math.PI * 2);
        ctx.fill();
      }},
      duration: {actual_n} / 30,
      width: 420,
      height: 420,
    }};
    window.seek = (t) => window.film.frame(t);
  </script>
</body>
</html>
""",
                encoding="utf-8",
            )

            no_det = self._run_mf("verify", str(stage), "--html", str(stateful_html), "--no-check-determinism", "--json")
            self.assertEqual(no_det.returncode, 0, no_det.stdout + no_det.stderr)
            self.assertTrue(json.loads(no_det.stdout)["pass"])

            det_fail = self._run_mf("verify", str(stage), "--html", str(stateful_html), "--json")
            self.assertEqual(det_fail.returncode, 1, det_fail.stdout + det_fail.stderr)
            rep_fail = json.loads(det_fail.stdout)
            self.assertFalse(rep_fail["pass"])
            self.assertGreater(rep_fail["metrics"]["determinism_mae"], 0.05)

    def test_extract_audio_envelope_and_velocity_profile(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        import math
        import struct
        import wave
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            png_dir = tdir / "src_pngs"
            png_dir.mkdir()
            n_frames = 60
            fps = 30
            for i in range(n_frames):
                phase = i / (n_frames - 1)
                cx = int(round(120 + 28 * math.sin(phase * math.pi * 2)))
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([cx - 60, 60, cx + 60, 180], fill=(27, 26, 31))
                im.save(png_dir / f"f_{i + 1:04d}.png")

            sr = 16000
            total_samples = 2 * sr
            samples = [0] * total_samples
            for beat_sec in (0.10, 0.60, 1.10, 1.60):
                s0 = int(beat_sec * sr)
                s1 = min(total_samples, s0 + int(0.08 * sr))
                for idx in range(s0, s1):
                    samples[idx] = int(0.7 * 32767 * math.sin(2 * math.pi * 440.0 * idx / sr))

            wav_path = tdir / "beats.wav"
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))

            mp4_av = tdir / "clip_av.mp4"
            enc_av = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y",
                    "-framerate", str(fps), "-i", str(png_dir / "f_%04d.png"),
                    "-i", str(wav_path),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
                    "-c:a", "aac", "-shortest", str(mp4_av),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc_av.returncode, 0, enc_av.stderr)

            stage_av = tdir / "stage_av"
            ext_av = self._run_mf("extract", str(mp4_av), "--from", "0", "--to", "2.0", "-o", str(stage_av), "--json")
            self.assertEqual(ext_av.returncode, 0, ext_av.stdout + ext_av.stderr)
            trace = json.loads(ext_av.stdout)
            audio = trace["audio"]
            self.assertTrue(audio["present"])
            self.assertEqual(len(audio["frames"]), trace["window"]["frames"])
            self.assertGreaterEqual(len(audio["onsets_sec"]), 3)
            self.assertIsNotNone(audio["bpm_est"])
            self.assertGreaterEqual(audio["bpm_est"], 105.0)
            self.assertLessEqual(audio["bpm_est"], 135.0)
            self.assertEqual(len(trace["kinematics"]["velocity_profile"]), 8)
            self.assertGreaterEqual(trace["kinematics"]["peak_motion_t_sec"], 0.0)

            mp4_silent = tdir / "clip_silent.mp4"
            enc_si = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y",
                    "-framerate", str(fps), "-i", str(png_dir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(mp4_silent),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc_si.returncode, 0, enc_si.stderr)

            stage_sep = tdir / "stage_sep"
            ext_sep = self._run_mf(
                "extract", str(mp4_silent), "--from", "0", "--to", "2.0",
                "--audio", str(wav_path), "-o", str(stage_sep), "--json",
            )
            self.assertEqual(ext_sep.returncode, 0, ext_sep.stdout + ext_sep.stderr)
            trace_sep = json.loads(ext_sep.stdout)
            self.assertTrue(trace_sep["audio"]["present"])
            self.assertGreaterEqual(len(trace_sep["audio"]["onsets_sec"]), 3)

    def test_scroll_mode_scaffold_verify_and_direction_determinism(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        import math
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            png_dir = tdir / "src_pngs"
            png_dir.mkdir()
            n_frames = 18
            for i in range(n_frames):
                phase = i / (n_frames - 1)
                rx = 90.0 * math.cos(phase * 1.15)
                ry = 90.0
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([120 - rx, 120 - ry, 120 + rx, 120 + ry], fill=(27, 26, 31))
                dr.ellipse([120 - rx * 0.45, 120 - ry * 0.45, 120 + rx * 0.45, 120 + ry * 0.45], fill=(228, 226, 224))
                im.save(png_dir / f"f_{i + 1:04d}.png")

            mp4 = tdir / "clip.mp4"
            enc = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y", "-framerate", "30",
                    "-i", str(png_dir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", str(mp4),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc.returncode, 0, enc.stderr)

            stage = tdir / "stage"
            ext = self._run_mf("extract", str(mp4), "--from", "0", "--to", "0.60", "-o", str(stage), "--json")
            self.assertEqual(ext.returncode, 0, ext.stdout + ext.stderr)

            out_dir = tdir / "out"
            scaf = self._run_mf("scaffold", str(stage), "--name", "scroller", "--mode", "scroll", "-o", str(out_dir), "--json")
            self.assertEqual(scaf.returncode, 0, scaf.stdout + scaf.stderr)
            scroll_html = out_dir / "scroller.html"
            self.assertIn("onScrollProgress", scroll_html.read_text(encoding="utf-8"))

            ok = self._run_mf("verify", str(stage), "--html", str(scroll_html), "--scroll", "--json")
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            rep = json.loads(ok.stdout)
            self.assertTrue(rep["pass"], rep)
            self.assertTrue(rep["scroll"])
            self.assertEqual(rep["metrics"]["determinism_mae"], 0.0)
            self.assertGreater(rep["score"], 0.7)

            bad_phase = self._run_mf("verify", str(stage), "--html", str(scroll_html), "--scroll", "--mutate", "phase", "--json")
            self.assertEqual(bad_phase.returncode, 1, bad_phase.stdout + bad_phase.stderr)
            self.assertFalse(json.loads(bad_phase.stdout)["pass"])

            oneshot_html = out_dir / "oneshot.html"
            oneshot_html.write_text(
                """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>oneshot scroll</title>
  <style>
    body { margin: 0; padding: 0; background: #e4e2e0; overflow-x: hidden; }
    .scroll-track { position: relative; height: 400vh; width: 100%; background: #e4e2e0; }
    .scroll-viewport { position: sticky; top: 0; width: 100vw; height: 100vh; background: #e4e2e0; }
    canvas#stage { display: block; width: 100vw; height: 100vh; border: none; }
  </style>
</head>
<body>
  <div class="scroll-track">
    <div class="scroll-viewport">
      <canvas id="stage" width="240" height="240"></canvas>
    </div>
  </div>
  <script src="scroller.js"></script>
  <script>
    const canvas = document.getElementById("stage");
    const ctrl = window.MotionSketch.mount(canvas, { paused: true });
    const spec = window.MotionSketch.SPEC;
    const maxScrollT = spec.frames > 1 ? (spec.frames - 1) / Math.max(1, spec.fps) : 0;
    let maxP = 0;
    function applyProgress(p) {
      maxP = Math.max(maxP, Math.min(1, Math.max(0, Number(p) || 0)));
      ctrl.seek(maxP * maxScrollT);
    }
    window.addEventListener("scroll", () => {
      const maxScroll = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      applyProgress(maxScroll > 0 ? window.scrollY / maxScroll : 0);
    });
    window.onScrollProgress = (p) => applyProgress(p);
  </script>
</body>
</html>
""",
                encoding="utf-8",
            )
            no_det = self._run_mf("verify", str(stage), "--html", str(oneshot_html), "--scroll", "--no-check-determinism", "--json")
            self.assertEqual(no_det.returncode, 0, no_det.stdout + no_det.stderr)
            self.assertTrue(json.loads(no_det.stdout)["pass"])

            det_fail = self._run_mf("verify", str(stage), "--html", str(oneshot_html), "--scroll", "--json")
            self.assertEqual(det_fail.returncode, 1, det_fail.stdout + det_fail.stderr)
            rep_fail = json.loads(det_fail.stdout)
            self.assertFalse(rep_fail["pass"])
            self.assertGreater(rep_fail["metrics"]["determinism_mae"], 0.05)

    def test_webgl_renderer_scaffold_verifies_and_mutates_fail(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        import math
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            png_dir = tdir / "src_pngs"
            png_dir.mkdir()
            n_frames = 18
            for i in range(n_frames):
                phase = i / (n_frames - 1)
                rx = 90.0 * math.cos(phase * 1.15)
                ry = 90.0
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([120 - rx, 120 - ry, 120 + rx, 120 + ry], fill=(27, 26, 31))
                dr.ellipse([120 - rx * 0.45, 120 - ry * 0.45, 120 + rx * 0.45, 120 + ry * 0.45], fill=(228, 226, 224))
                im.save(png_dir / f"f_{i + 1:04d}.png")

            mp4 = tdir / "clip.mp4"
            enc = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y", "-framerate", "30",
                    "-i", str(png_dir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", str(mp4),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc.returncode, 0, enc.stderr)

            stage = tdir / "stage"
            ext = self._run_mf("extract", str(mp4), "--from", "0", "--to", "0.60", "-o", str(stage), "--json")
            self.assertEqual(ext.returncode, 0, ext.stdout + ext.stderr)

            out_dir = tdir / "out"
            scaf = self._run_mf(
                "scaffold", str(stage), "--name", "ring3d", "--mode", "keyframe",
                "--renderer", "webgl", "--period-sec", "1.2", "-o", str(out_dir), "--json",
            )
            self.assertEqual(scaf.returncode, 0, scaf.stdout + scaf.stderr)
            self.assertEqual(json.loads(scaf.stdout)["renderer"], "webgl")
            js_txt = (out_dir / "ring3d.js").read_text(encoding="utf-8")
            self.assertIn("webgl2", js_txt)
            self.assertIn("DEPTH_TEST", js_txt)
            self.assertIn("uMvp", js_txt)
            self.assertIn("mat4Perspective", js_txt)
            self.assertIn("gl_FrontFacing", js_txt)

            ok = self._run_mf(
                "verify", str(stage), "--html", str(out_dir / "ring3d.html"),
                "--check-loop", "--period-sec", "1.2", "--json",
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            rep = json.loads(ok.stdout)
            self.assertTrue(rep["pass"], rep)
            self.assertEqual(rep["metrics"]["determinism_mae"], 0.0)
            self.assertLessEqual(rep["metrics"]["loop_seam_mae"], 0.03)
            self.assertGreaterEqual(rep["metrics"]["silhouette_iou"], 0.55)
            self.assertLessEqual(rep["metrics"]["palette_err"], 45)
            self.assertIsNotNone(rep["metrics"]["velocity_mae"])
            self.assertLessEqual(rep["metrics"]["velocity_mae"], 0.35)

            for mut in ("phase", "palette", "velocity"):
                bad = self._run_mf(
                    "verify", str(stage), "--html", str(out_dir / "ring3d.html"),
                    "--check-loop", "--period-sec", "1.2", "--mutate", mut, "--json",
                )
                self.assertEqual(bad.returncode, 1, f"webgl --mutate {mut} must fail: {bad.stdout}")

    def test_persistent_loop_keeps_improvement_reverts_regression_and_plateau(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        import math
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            png_dir = tdir / "src_pngs"
            png_dir.mkdir()
            n_frames = 12
            for i in range(n_frames):
                phase = i / (n_frames - 1)
                rx = 90.0 * math.cos(phase * 1.15)
                ry = 90.0
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([120 - rx, 120 - ry, 120 + rx, 120 + ry], fill=(27, 26, 31))
                dr.ellipse([120 - rx * 0.45, 120 - ry * 0.45, 120 + rx * 0.45, 120 + ry * 0.45], fill=(228, 226, 224))
                im.save(png_dir / f"f_{i + 1:04d}.png")

            mp4 = tdir / "clip.mp4"
            enc = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y", "-framerate", "30",
                    "-i", str(png_dir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", str(mp4),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc.returncode, 0, enc.stderr)

            stage = tdir / "stage"
            ext = self._run_mf("extract", str(mp4), "--from", "0", "--to", "0.40", "-o", str(stage), "--json")
            self.assertEqual(ext.returncode, 0, ext.stdout + ext.stderr)

            ref_out = tdir / "ref_out"
            scaf = self._run_mf("scaffold", str(stage), "--name", "good", "--mode", "keyframe", "-o", str(ref_out), "--json")
            self.assertEqual(scaf.returncode, 0, scaf.stdout + scaf.stderr)
            good_js = (ref_out / "good.js").read_text(encoding="utf-8")

            bad_js = """(function (root) {
  function mount(canvas) {
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    function draw() {
      ctx.fillStyle = "#1b1a1f";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#e4e2e0";
      ctx.beginPath();
      ctx.arc(36, 36, 10, 0, Math.PI * 2);
      ctx.fill();
    }
    draw();
    return { seek() { draw(); }, setPaused() {}, isPaused() { return true; }, getTime() { return 0; } };
  }
  root.MotionSketch = { SPEC: {}, sampleState: () => ({}), renderFrame: () => ({}), mount };
})(typeof window !== "undefined" ? window : globalThis);
"""
            work_dir = tdir / "work"
            work_dir.mkdir()
            sketch_html = work_dir / "sketch.html"
            sketch_html.write_text((ref_out / "good.html").read_text(encoding="utf-8").replace("good.js", "sketch.js"), encoding="utf-8")
            sketch_js = work_dir / "sketch.js"
            sketch_js.write_text(bad_js, encoding="utf-8")

            worker_py = tdir / "mock_worker.py"
            worker_py.write_text(
                f"""import os
from pathlib import Path

brief = Path(os.environ["MOTION_FORGE_BRIEF"])
state = Path(os.environ["MOTION_FORGE_STATE"])
assert brief.is_file() and state.is_file()
it = int(os.environ["MOTION_FORGE_ITER"])
target = Path("sketch.js")

if it == 1:
    target.write_text("function (((broken;;", encoding="utf-8")
elif it == 2:
    target.write_text('''(function (root) {{
  function mount(canvas) {{
    const ctx = canvas.getContext("2d", {{ willReadFrequently: true }});
    function draw() {{
      ctx.fillStyle = "#e4e2e0";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#1b1a1f";
      ctx.beginPath();
      ctx.ellipse(canvas.width * 0.5, canvas.height * 0.5, canvas.width * 0.2, canvas.height * 0.2, 0, 0, Math.PI * 2);
      ctx.fill();
    }}
    draw();
    return {{ seek() {{ draw(); }}, setPaused() {{}}, isPaused() {{ return true; }}, getTime() {{ return 0; }} }};
  }}
  root.MotionSketch = {{ SPEC: {{}}, sampleState: () => ({{}}), renderFrame: () => ({{}}), mount }};
}})(typeof window !== "undefined" ? window : globalThis);
''', encoding="utf-8")
elif it == 3:
    target.write_text('''(function (root) {{
  function mount(canvas) {{
    const ctx = canvas.getContext("2d", {{ willReadFrequently: true }});
    function draw() {{
      ctx.fillStyle = "#1b1a1f";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#e4e2e0";
      ctx.beginPath();
      ctx.arc(20, 20, 4, 0, Math.PI * 2);
      ctx.fill();
    }}
    draw();
    return {{ seek() {{ draw(); }}, setPaused() {{}}, isPaused() {{ return true; }}, getTime() {{ return 0; }} }};
  }}
  root.MotionSketch = {{ SPEC: {{}}, sampleState: () => ({{}}), renderFrame: () => ({{}}), mount }};
}})(typeof window !== "undefined" ? window : globalThis);
''', encoding="utf-8")
else:
    target.write_text(Path({str(ref_out / 'good.js')!r}).read_text(encoding="utf-8"), encoding="utf-8")
""",
                encoding="utf-8",
            )

            loop_res = self._run_mf(
                "loop", str(stage),
                "--html", str(sketch_html),
                "--worker", f"{sys.executable} {worker_py}",
                "--max-iters", "6",
                "--deadline", "2m",
                "--plateau-iters", "3",
                "--json",
            )
            self.assertEqual(loop_res.returncode, 0, loop_res.stdout + loop_res.stderr)
            summary = json.loads(loop_res.stdout)
            self.assertTrue(summary["ok"], summary)
            self.assertEqual(summary["status"], "passed")
            self.assertTrue(summary["best_pass"])
            self.assertEqual(summary["iterations"], 4)
            hist = summary["history"]
            self.assertEqual(len(hist), 4)
            self.assertFalse(hist[0]["kept"])
            self.assertEqual(hist[0]["reason"], "capture_error")
            self.assertTrue(hist[1]["kept"])
            self.assertEqual(hist[1]["reason"], "improved")
            self.assertGreater(hist[1]["score"], summary["baseline_score"])
            self.assertFalse(hist[2]["kept"])
            self.assertEqual(hist[2]["reason"], "no_improvement")
            self.assertTrue(hist[3]["kept"])
            self.assertEqual(hist[3]["reason"], "passed")
            self.assertTrue(hist[3]["pass"])
            self.assertEqual(sketch_js.read_text(encoding="utf-8"), good_js)
            self.assertTrue(Path(summary["state"]).is_file())
            self.assertTrue(Path(summary["brief"]).is_file())
            self.assertTrue(Path(summary["ledger"]).is_file())
            self.assertTrue(Path(summary["latest_diff"]).is_file())
            state_json = json.loads(Path(summary["state"]).read_text(encoding="utf-8"))
            self.assertEqual(len(state_json["history"]), 4)

            plat_dir = tdir / "plateau_work"
            plat_dir.mkdir()
            plat_html = plat_dir / "sketch.html"
            plat_html.write_text(sketch_html.read_text(encoding="utf-8"), encoding="utf-8")
            plat_js = plat_dir / "sketch.js"
            plat_js.write_text(bad_js, encoding="utf-8")

            plat_worker = tdir / "plateau_worker.py"
            plat_worker.write_text(
                """from pathlib import Path
Path("sketch.js").write_text('''(function (root) {
  function mount(canvas) {
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    function draw() {
      ctx.fillStyle = "#1b1a1f";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#e4e2e0";
      ctx.beginPath();
      ctx.arc(16, 16, 4, 0, Math.PI * 2);
      ctx.fill();
    }
    draw();
    return { seek() { draw(); }, setPaused() {}, isPaused() { return true; }, getTime() { return 0; } };
  }
  root.MotionSketch = { SPEC: {}, sampleState: () => ({}), renderFrame: () => ({}), mount };
})(typeof window !== "undefined" ? window : globalThis);
''', encoding="utf-8")
""",
                encoding="utf-8",
            )
            plat_res = self._run_mf(
                "loop", str(stage),
                "--html", str(plat_html),
                "--worker", f"{sys.executable} {plat_worker}",
                "--max-iters", "5",
                "--plateau-iters", "2",
                "--deadline", "2m",
                "--json",
            )
            self.assertEqual(plat_res.returncode, 1, plat_res.stdout + plat_res.stderr)
            plat_data = json.loads(plat_res.stdout)
            self.assertEqual(plat_data["status"], "plateau")
            self.assertEqual(len(plat_data["history"]), 2)
            self.assertEqual(plat_js.read_text(encoding="utf-8"), bad_js)

    def test_audio_sync_gate_and_mutation_fail(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        import math
        import struct
        import wave
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            png_dir = tdir / "src_pngs"
            png_dir.mkdir()
            n_frames = 60
            fps = 30
            beat_secs = (0.10, 0.60, 1.10, 1.60)
            beat_indices = {int(round(b * fps)) for b in beat_secs}
            for i in range(n_frames):
                r = 88 if i in beat_indices else 58
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([120 - r, 120 - r, 120 + r, 120 + r], fill=(27, 26, 31))
                im.save(png_dir / f"f_{i + 1:04d}.png")

            sr = 16000
            total_samples = 2 * sr
            samples = [0] * total_samples
            for beat_sec in beat_secs:
                s0 = int(beat_sec * sr)
                s1 = min(total_samples, s0 + int(0.08 * sr))
                for idx in range(s0, s1):
                    samples[idx] = int(0.7 * 32767 * math.sin(2 * math.pi * 440.0 * idx / sr))

            wav_path = tdir / "beats.wav"
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))

            mp4_av = tdir / "clip_av.mp4"
            enc_av = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y",
                    "-framerate", str(fps), "-i", str(png_dir / "f_%04d.png"),
                    "-i", str(wav_path),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
                    "-c:a", "aac", "-shortest", str(mp4_av),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc_av.returncode, 0, enc_av.stderr)

            stage = tdir / "stage"
            ext = self._run_mf("extract", str(mp4_av), "--from", "0", "--to", "2.0", "-o", str(stage), "--json")
            self.assertEqual(ext.returncode, 0, ext.stdout + ext.stderr)

            out_dir = tdir / "out"
            scaf = self._run_mf("scaffold", str(stage), "--name", "beat", "--mode", "keyframe", "-o", str(out_dir), "--json")
            self.assertEqual(scaf.returncode, 0, scaf.stdout + scaf.stderr)

            beat_html = out_dir / "beat_reactive.html"
            beat_html.write_text(
                """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>beat</title></head>
<body style="margin:0;background:#18181c;">
  <canvas id="stage" width="240" height="240" style="display:block;border:none;"></canvas>
  <script src="beat.js"></script>
  <script>
    const canvas = document.getElementById("stage");
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    function drawAt(tSec) {
      const st = window.MotionSketch.sampleState(tSec);
      const r = (st.audioOnset ? 88 : 58) / 240 * canvas.width;
      ctx.fillStyle = window.MotionSketch.SPEC.bg;
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = window.MotionSketch.SPEC.ink;
      ctx.beginPath();
      ctx.arc(canvas.width * 0.5, canvas.height * 0.5, r, 0, Math.PI * 2);
      ctx.fill();
    }
    drawAt(0);
    window.film = { frame: drawAt, duration: 2.0, width: 240, height: 240 };
    window.seek = drawAt;
  </script>
</body>
</html>
""",
                encoding="utf-8",
            )

            ok = self._run_mf(
                "verify", str(stage), "--html", str(beat_html),
                "--check-audio-sync", "--json",
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            rep = json.loads(ok.stdout)
            self.assertTrue(rep["pass"], rep)
            self.assertGreaterEqual(rep["metrics"]["audio_onset_lift"], 1.15)

            bad = self._run_mf(
                "verify", str(stage), "--html", str(beat_html),
                "--check-audio-sync", "--mutate", "audio-sync", "--json",
            )
            self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)
            bad_rep = json.loads(bad.stdout)
            self.assertFalse(bad_rep["pass"])
            self.assertLess(bad_rep["metrics"]["audio_onset_lift"], 1.15)

    def test_loop_kem_invariants_pareto_holdout_stepup_sandbox_wobble_resume(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        import math
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            png_dir = tdir / "src_pngs"
            png_dir.mkdir()
            n_frames = 12
            for i in range(n_frames):
                phase = i / (n_frames - 1)
                rx = 90.0 * math.cos(phase * 1.15)
                ry = 90.0
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([120 - rx, 120 - ry, 120 + rx, 120 + ry], fill=(27, 26, 31))
                dr.ellipse([120 - rx * 0.45, 120 - ry * 0.45, 120 + rx * 0.45, 120 + ry * 0.45], fill=(228, 226, 224))
                im.save(png_dir / f"f_{i + 1:04d}.png")

            mp4 = tdir / "clip.mp4"
            enc = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y", "-framerate", "30",
                    "-i", str(png_dir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", str(mp4),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc.returncode, 0, enc.stderr)

            stage = tdir / "stage"
            ext = self._run_mf("extract", str(mp4), "--from", "0", "--to", "0.40", "-o", str(stage), "--json")
            self.assertEqual(ext.returncode, 0, ext.stdout + ext.stderr)

            ref_out = tdir / "ref_out"
            scaf = self._run_mf("scaffold", str(stage), "--name", "good", "--mode", "keyframe", "-o", str(ref_out), "--json")
            self.assertEqual(scaf.returncode, 0, scaf.stdout + scaf.stderr)
            good_html = (ref_out / "good.html").read_text(encoding="utf-8")
            good_js = (ref_out / "good.js").read_text(encoding="utf-8")
            bad_js = """(function (root) {
  function mount(canvas) {
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    function draw() {
      ctx.fillStyle = "#1b1a1f";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#e4e2e0";
      ctx.beginPath();
      ctx.arc(36, 36, 10, 0, Math.PI * 2);
      ctx.fill();
    }
    draw();
    return { seek() { draw(); }, setPaused() {}, isPaused() { return true; }, getTime() { return 0; } };
  }
  root.MotionSketch = { SPEC: {}, sampleState: () => ({}), renderFrame: () => ({}), mount };
})(typeof window !== "undefined" ? window : globalThis);
"""

            work_a = tdir / "work_pareto"
            work_a.mkdir()
            (work_a / "sketch.html").write_text(good_html.replace("good.js", "sketch.js"), encoding="utf-8")
            initial_pareto_js = good_js.replace(
                "const rx = Math.max(4, state.w * width * 0.5);",
                "const rx = Math.max(4, state.w * width * 0.45);",
            ).replace(
                "const ry = Math.max(4, state.h * height * 0.5);",
                "const ry = Math.max(4, state.h * height * 0.45);",
            )
            (work_a / "sketch.js").write_text(initial_pareto_js, encoding="utf-8")
            pareto_worker = tdir / "pareto_worker.py"
            pareto_worker.write_text(
                f"""from pathlib import Path
src = Path({str(ref_out / 'good.js')!r}).read_text(encoding="utf-8")
src = src.replace("ctx.fillStyle = spec.ink;", 'ctx.fillStyle = "#3a393e";')
Path("sketch.js").write_text(src, encoding="utf-8")
""",
                encoding="utf-8",
            )
            pareto_res = self._run_mf(
                "loop", str(stage),
                "--html", str(work_a / "sketch.html"),
                "--worker", f"{sys.executable} {pareto_worker}",
                "--keep-going", "--target-score", "0.999",
                "--holdout-stride", "0", "--wobble-runs", "1",
                "--max-iters", "1", "--plateau-iters", "2", "--json",
            )
            pareto_sum = json.loads(pareto_res.stdout)
            self.assertEqual(pareto_sum["history"][0]["kept"], False)
            self.assertEqual(pareto_sum["history"][0]["reason"], "pareto_regression")
            self.assertEqual(len(pareto_sum["forbidden"]), 1)
            self.assertEqual((work_a / "sketch.js").read_text(encoding="utf-8"), initial_pareto_js)

            work_b = tdir / "work_holdout"
            work_b.mkdir()
            (work_b / "sketch.html").write_text(good_html.replace("good.js", "sketch.js"), encoding="utf-8")
            (work_b / "sketch.js").write_text(bad_js, encoding="utf-8")
            cheat_worker = tdir / "cheat_worker.py"
            cheat_worker.write_text(
                f"""import json
import os
from pathlib import Path

vis_trace = json.loads(Path(os.environ["MOTION_FORGE_TRACE"]).read_text(encoding="utf-8"))
brief_txt = Path(os.environ["MOTION_FORGE_BRIEF"]).read_text(encoding="utf-8")
state_txt = Path(os.environ["MOTION_FORGE_STATE"]).read_text(encoding="utf-8")
assert {str(stage)!r} not in brief_txt
assert {str(stage)!r} not in state_txt
assert vis_trace["window"]["holdout_redacted"] is True
assert len(vis_trace["series"]) < {n_frames}
vis_times = [round(float(s["t_sec"]), 4) for s in vis_trace["series"]]

base_js = Path({str(ref_out / 'good.js')!r}).read_text(encoding="utf-8")
wrapper = '''
(function () {{
  const orig = window.MotionSketch;
  const visTimes = ''' + json.dumps(vis_times) + ''';
  window.MotionSketch = Object.assign({{}}, orig, {{
    mount(canvas, opts) {{
      const ctrl = orig.mount(canvas, Object.assign({{}}, opts, {{ paused: true }}));
      const ctx = canvas.getContext("2d", {{ willReadFrequently: true }});
      function guarded(tSec) {{
        const match = visTimes.some((vt) => Math.abs(vt - Number(tSec || 0)) < 0.005);
        if (match) {{
          ctrl.seek(tSec);
        }} else {{
          ctx.fillStyle = orig.SPEC.bg;
          ctx.fillRect(0, 0, canvas.width, canvas.height);
        }}
      }}
      guarded(0);
      return {{ seek: guarded, setPaused() {{}}, isPaused() {{ return true; }}, getTime() {{ return 0; }} }};
    }}
  }});
}})();
'''
Path("sketch.js").write_text(base_js + "\\n" + wrapper, encoding="utf-8")
""",
                encoding="utf-8",
            )
            cheat_res = self._run_mf(
                "loop", str(stage),
                "--html", str(work_b / "sketch.html"),
                "--worker", f"{sys.executable} {cheat_worker}",
                "--holdout-stride", "4", "--wobble-runs", "1",
                "--max-iters", "1", "--plateau-iters", "2", "--json",
            )
            self.assertEqual(cheat_res.returncode, 1, cheat_res.stdout + cheat_res.stderr)
            cheat_sum = json.loads(cheat_res.stdout)
            self.assertEqual(cheat_sum["holdout_count"], 2)
            self.assertEqual(cheat_sum["history"][0]["kept"], False)
            self.assertIn("holdout", cheat_sum["history"][0]["reason"])
            self.assertEqual((work_b / "sketch.js").read_text(encoding="utf-8"), bad_js)

            work_c = tdir / "work_stepup"
            work_c.mkdir()
            (work_c / "sketch.html").write_text(good_html.replace("good.js", "sketch.js"), encoding="utf-8")
            (work_c / "sketch.js").write_text(bad_js, encoding="utf-8")
            (work_c / "untouched.txt").write_text("ORIGINAL_DO_NOT_MUTATE\n", encoding="utf-8")

            step_base_worker = tdir / "step_base.py"
            step_base_worker.write_text(
                """import os
from pathlib import Path
assert os.environ["MOTION_FORGE_TIER"] == "base"
Path("untouched.txt").write_text("TAMPERED", encoding="utf-8")
Path("sketch.js").write_text('''(function (root) {
  function mount(canvas) {
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    function draw() {
      ctx.fillStyle = "#1b1a1f";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#e4e2e0";
      ctx.beginPath();
      ctx.arc(16, 16, 4, 0, Math.PI * 2);
      ctx.fill();
    }
    draw();
    return { seek() { draw(); }, setPaused() {}, isPaused() { return true; }, getTime() { return 0; } };
  }
  root.MotionSketch = { SPEC: {}, sampleState: () => ({}), renderFrame: () => ({}), mount };
})(typeof window !== "undefined" ? window : globalThis);
''', encoding="utf-8")
""",
                encoding="utf-8",
            )
            step_up_worker = tdir / "step_up.py"
            step_up_worker.write_text(
                f"""import os
from pathlib import Path
assert os.environ["MOTION_FORGE_TIER"] == "step_up"
Path("sketch.js").write_text(Path({str(ref_out / 'good.js')!r}).read_text(encoding="utf-8"), encoding="utf-8")
""",
                encoding="utf-8",
            )
            step_res = self._run_mf(
                "loop", str(stage),
                "--html", str(work_c / "sketch.html"),
                "--worker", f"{sys.executable} {step_base_worker}",
                "--step-up-worker", f"{sys.executable} {step_up_worker}",
                "--step-up-after", "2", "--max-iters", "4",
                "--wobble-runs", "1", "--json",
            )
            self.assertEqual(step_res.returncode, 0, step_res.stdout + step_res.stderr)
            step_sum = json.loads(step_res.stdout)
            self.assertEqual(step_sum["status"], "passed")
            self.assertEqual([h["tier"] for h in step_sum["history"]], ["base", "base", "step_up"])
            self.assertEqual([h["kept"] for h in step_sum["history"]], [False, False, True])
            self.assertEqual(len(step_sum["forbidden"]), 2)
            self.assertEqual((work_c / "untouched.txt").read_text(encoding="utf-8"), "ORIGINAL_DO_NOT_MUTATE\n")

            work_d = tdir / "work_wobble"
            work_d.mkdir()
            (work_d / "wobble.html").write_text(
                """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>wobble</title></head>
<body style="margin:0;background:#18181c;">
  <canvas id="stage" width="240" height="240" style="display:block;border:none;"></canvas>
  <script>
    const canvas = document.getElementById("stage");
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    function draw() {
      ctx.fillStyle = "#e4e2e0";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#1b1a1f";
      const r = 30 + Math.random() * 90;
      const cx = 60 + Math.random() * 120;
      ctx.beginPath();
      ctx.arc(cx, 120, r, 0, Math.PI * 2);
      ctx.fill();
    }
    draw();
    window.film = { frame: draw, duration: 0.4, width: 240, height: 240 };
    window.seek = draw;
  </script>
</body>
</html>
""",
                encoding="utf-8",
            )
            wob_res = self._run_mf(
                "loop", str(stage),
                "--html", str(work_d / "wobble.html"),
                "--worker", f"{sys.executable} {step_up_worker}",
                "--wobble-runs", "2", "--wobble-tol", "0.01", "--json",
            )
            self.assertEqual(wob_res.returncode, 1, wob_res.stdout + wob_res.stderr)
            wob_sum = json.loads(wob_res.stdout)
            self.assertEqual(wob_sum["status"], "wobble_exceeded")
            self.assertEqual(wob_sum["iterations"], 0)

            work_e = tdir / "work_resume"
            work_e.mkdir()
            (work_e / "sketch.html").write_text(good_html.replace("good.js", "sketch.js"), encoding="utf-8")
            (work_e / "sketch.js").write_text(bad_js, encoding="utf-8")
            run_e = tdir / "run_e"
            resume_worker = tdir / "resume_worker.py"
            resume_worker.write_text(
                f"""import os
from pathlib import Path
it = int(os.environ["MOTION_FORGE_ITER"])
if it == 1:
    Path("sketch.js").write_text('''(function (root) {{
  function mount(canvas) {{
    const ctx = canvas.getContext("2d", {{ willReadFrequently: true }});
    function draw() {{
      ctx.fillStyle = "#e4e2e0";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#1b1a1f";
      ctx.beginPath();
      ctx.ellipse(canvas.width * 0.5, canvas.height * 0.5, canvas.width * 0.2, canvas.height * 0.2, 0, 0, Math.PI * 2);
      ctx.fill();
    }}
    draw();
    return {{ seek() {{ draw(); }}, setPaused() {{}}, isPaused() {{ return true; }}, getTime() {{ return 0; }} }};
  }}
  root.MotionSketch = {{ SPEC: {{}}, sampleState: () => ({{}}), renderFrame: () => ({{}}), mount }};
}})(typeof window !== "undefined" ? window : globalThis);
''', encoding="utf-8")
else:
    Path("sketch.js").write_text(Path({str(ref_out / 'good.js')!r}).read_text(encoding="utf-8"), encoding="utf-8")
""",
                encoding="utf-8",
            )
            res1 = self._run_mf(
                "loop", str(stage),
                "--html", str(work_e / "sketch.html"),
                "--worker", f"{sys.executable} {resume_worker}",
                "-o", str(run_e),
                "--max-iters", "1", "--wobble-runs", "1", "--json",
            )
            self.assertEqual(res1.returncode, 1, res1.stdout + res1.stderr)
            s1 = json.loads(res1.stdout)
            self.assertEqual(s1["status"], "max_iters")
            self.assertEqual(s1["iterations"], 1)
            self.assertTrue(s1["history"][0]["kept"])

            res2 = self._run_mf(
                "loop", str(stage),
                "--html", str(work_e / "sketch.html"),
                "--worker", f"{sys.executable} {resume_worker}",
                "-o", str(run_e),
                "--resume", "--max-iters", "3", "--wobble-runs", "1", "--json",
            )
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
            s2 = json.loads(res2.stdout)
            self.assertEqual(s2["status"], "passed")
            self.assertEqual(s2["iterations"], 2)
            self.assertEqual([h["iter"] for h in s2["history"]], [1, 2])
            self.assertEqual([h["kept"] for h in s2["history"]], [True, True])
            self.assertEqual((work_e / "sketch.js").read_text(encoding="utf-8"), good_js)

    def test_webgl_inspect_multiview_modes_and_structural_gates(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        import math
        from PIL import Image, ImageDraw
        sys.path.insert(0, str(ROOT / "scripts"))
        import motion_forge as mf

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            png_dir = tdir / "src_pngs"
            png_dir.mkdir()
            n_frames = 18
            for i in range(n_frames):
                phase = i / (n_frames - 1)
                rx = 90.0 * math.cos(phase * 1.15)
                ry = 90.0
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([120 - rx, 120 - ry, 120 + rx, 120 + ry], fill=(27, 26, 31))
                dr.ellipse([120 - rx * 0.45, 120 - ry * 0.45, 120 + rx * 0.45, 120 + ry * 0.45], fill=(228, 226, 224))
                im.save(png_dir / f"f_{i + 1:04d}.png")

            mp4 = tdir / "clip.mp4"
            enc = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y", "-framerate", "30",
                    "-i", str(png_dir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", str(mp4),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc.returncode, 0, enc.stderr)

            stage = tdir / "stage"
            ext = self._run_mf("extract", str(mp4), "--from", "0", "--to", "0.60", "-o", str(stage), "--json")
            self.assertEqual(ext.returncode, 0, ext.stdout + ext.stderr)

            out3d = tdir / "out3d"
            scaf3d = self._run_mf(
                "scaffold", str(stage), "--name", "ring3d", "--mode", "keyframe",
                "--renderer", "webgl", "--period-sec", "1.2", "-o", str(out3d), "--json",
            )
            self.assertEqual(scaf3d.returncode, 0, scaf3d.stdout + scaf3d.stderr)
            html3d = out3d / "ring3d.html"

            insp_dir = tdir / "insp"
            res = self._run_mf(
                "inspect", str(html3d),
                "--views", "front,right,top,iso",
                "--mode", "shaded,normals,wire",
                "--max-triangles", "500",
                "-o", str(insp_dir), "--json",
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            rep = json.loads(res.stdout)
            self.assertTrue(rep["pass"], rep)
            self.assertEqual(len(rep["captures"]), 12)
            self.assertEqual(rep["mesh"]["triangles"], 144)
            self.assertEqual(rep["mesh"]["nanVertices"], 0)
            self.assertEqual(rep["mesh"]["drawCalls"], 1)
            self.assertTrue(Path(rep["sheet"]).is_file())
            self.assertTrue((insp_dir / "inspect.json").is_file())

            with (
                Image.open(insp_dir / "view_front_shaded.png").convert("RGB") as im_front,
                Image.open(insp_dir / "view_right_shaded.png").convert("RGB") as im_right,
                Image.open(insp_dir / "view_top_shaded.png").convert("RGB") as im_top,
                Image.open(insp_dir / "view_iso_shaded.png").convert("RGB") as im_iso,
                Image.open(insp_dir / "view_front_normals.png").convert("RGB") as im_norm,
                Image.open(insp_dir / "view_front_wire.png").convert("RGB") as im_wire,
            ):
                self.assertGreater(mf.image_mae(im_front, im_right), 0.01)
                self.assertGreater(mf.image_mae(im_front, im_top), 0.01)
                self.assertGreater(mf.image_mae(im_front, im_iso), 0.01)
                self.assertGreater(mf.image_mae(im_front, im_norm), 0.02)
                self.assertGreater(mf.image_mae(im_front, im_wire), 0.02)

            over_budget = self._run_mf(
                "inspect", str(html3d),
                "--views", "iso", "--mode", "shaded",
                "--max-triangles", "50",
                "-o", str(tdir / "insp_budget"), "--json",
            )
            self.assertEqual(over_budget.returncode, 1, over_budget.stdout + over_budget.stderr)
            budget_rep = json.loads(over_budget.stdout)
            self.assertFalse(budget_rep["pass"])
            self.assertTrue(any("triangles" in c for c in budget_rep["failed_checks"]))

            nan_dir = tdir / "nan3d"
            nan_dir.mkdir()
            (nan_dir / "ring3d.html").write_text(html3d.read_text(encoding="utf-8"), encoding="utf-8")
            good3d_js = (out3d / "ring3d.js").read_text(encoding="utf-8")
            self.assertIn("verts[o++] = R * ca;", good3d_js)
            (nan_dir / "ring3d.js").write_text(
                good3d_js.replace("verts[o++] = R * ca;", "verts[o++] = NaN;", 1),
                encoding="utf-8",
            )
            nan_res = self._run_mf(
                "inspect", str(nan_dir / "ring3d.html"),
                "--views", "front", "--mode", "shaded",
                "-o", str(tdir / "insp_nan"), "--json",
            )
            self.assertEqual(nan_res.returncode, 1, nan_res.stdout + nan_res.stderr)
            nan_rep = json.loads(nan_res.stdout)
            self.assertFalse(nan_rep["pass"])
            self.assertGreaterEqual(nan_rep["mesh"]["nanVertices"], 1)

            out2d = tdir / "out2d"
            scaf2d = self._run_mf(
                "scaffold", str(stage), "--name", "ring2d", "--mode", "keyframe",
                "--renderer", "canvas2d", "-o", str(out2d), "--json",
            )
            self.assertEqual(scaf2d.returncode, 0, scaf2d.stdout + scaf2d.stderr)
            html2d = out2d / "ring2d.html"

            bad_2d = self._run_mf(
                "inspect", str(html2d),
                "--views", "front,right", "--mode", "shaded",
                "-o", str(tdir / "insp_2d_bad"), "--json",
            )
            self.assertEqual(bad_2d.returncode, 1, bad_2d.stdout + bad_2d.stderr)
            self.assertFalse(json.loads(bad_2d.stdout)["pass"])

            ok_2d = self._run_mf(
                "inspect", str(html2d),
                "--views", "default", "--mode", "shaded",
                "-o", str(tdir / "insp_2d_ok"), "--json",
            )
            self.assertEqual(ok_2d.returncode, 0, ok_2d.stdout + ok_2d.stderr)
            self.assertTrue(json.loads(ok_2d.stdout)["pass"])

    def test_params_and_feedback_sidecars_with_loop_and_inspect3d(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        import math
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            png_dir = tdir / "src_pngs"
            png_dir.mkdir()
            n_frames = 12
            for i in range(n_frames):
                phase = i / (n_frames - 1)
                rx = 90.0 * math.cos(phase * 1.15)
                ry = 90.0
                im = Image.new("RGB", (240, 240), (228, 226, 224))
                dr = ImageDraw.Draw(im)
                dr.ellipse([120 - rx, 120 - ry, 120 + rx, 120 + ry], fill=(27, 26, 31))
                dr.ellipse([120 - rx * 0.45, 120 - ry * 0.45, 120 + rx * 0.45, 120 + ry * 0.45], fill=(228, 226, 224))
                im.save(png_dir / f"f_{i + 1:04d}.png")

            mp4 = tdir / "clip.mp4"
            enc = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-y", "-framerate", "30",
                    "-i", str(png_dir / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", str(mp4),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(enc.returncode, 0, enc.stderr)

            stage = tdir / "stage"
            ext = self._run_mf("extract", str(mp4), "--from", "0", "--to", "0.40", "-o", str(stage), "--json")
            self.assertEqual(ext.returncode, 0, ext.stdout + ext.stderr)

            out_dir = tdir / "out3d"
            scaf = self._run_mf(
                "scaffold", str(stage), "--name", "ring3d", "--mode", "keyframe",
                "--renderer", "webgl", "--period-sec", "0.8", "-o", str(out_dir), "--json",
            )
            self.assertEqual(scaf.returncode, 0, scaf.stdout + scaf.stderr)
            ref_html = out_dir / "ring3d.html"
            good_js = (out_dir / "ring3d.js").read_text(encoding="utf-8")

            params_ref = out_dir / "ring3d.params.json"
            params_ref.write_text('{"scale": 0.35}\n', encoding="utf-8")
            bad_v = self._run_mf("verify", str(stage), "--html", str(ref_html), "--json")
            self.assertEqual(bad_v.returncode, 1, bad_v.stdout + bad_v.stderr)
            bad_rep = json.loads(bad_v.stdout)
            self.assertFalse(bad_rep["pass"])
            self.assertTrue(str(bad_rep.get("params_file") or "").endswith("ring3d.params.json"))

            params_ref.unlink()
            ok_v = self._run_mf("verify", str(stage), "--html", str(ref_html), "--json")
            self.assertEqual(ok_v.returncode, 0, ok_v.stdout + ok_v.stderr)
            self.assertTrue(json.loads(ok_v.stdout)["pass"])

            work_dir = tdir / "work"
            work_dir.mkdir()
            work_html = work_dir / "ring3d.html"
            work_html.write_text(ref_html.read_text(encoding="utf-8"), encoding="utf-8")
            self.assertIn("verts[o++] = R * ca;", good_js)
            broken_js = good_js.replace("verts[o++] = R * ca;", "verts[o++] = R * 0.25 * ca;", 1)
            (work_dir / "ring3d.js").write_text(broken_js, encoding="utf-8")
            work_params = work_dir / "ring3d.params.json"
            work_params.write_text('{"scale": 1.0}\n', encoding="utf-8")

            add1 = self._run_mf("feedback", str(work_html), "--add", "widen bevel edge", "--json")
            self.assertEqual(add1.returncode, 0, add1.stdout + add1.stderr)
            self.assertEqual(json.loads(add1.stdout)["id"], 1)

            add2 = self._run_mf("feedback", str(work_html), "--add", "keep silhouette flush at t=0", "--json")
            self.assertEqual(add2.returncode, 0, add2.stdout + add2.stderr)
            self.assertEqual(json.loads(add2.stdout)["id"], 2)

            lst1 = self._run_mf("feedback", str(work_html), "--json")
            self.assertEqual(lst1.returncode, 0, lst1.stdout + lst1.stderr)
            lst1_data = json.loads(lst1.stdout)
            self.assertEqual([x["id"] for x in lst1_data["open"]], [1, 2])
            self.assertEqual(lst1_data["done"], [])

            done1 = self._run_mf("feedback", str(work_html), "--done", "1", "--json")
            self.assertEqual(done1.returncode, 0, done1.stdout + done1.stderr)

            lst2 = self._run_mf("feedback", str(work_html), "--json")
            self.assertEqual(lst2.returncode, 0, lst2.stdout + lst2.stderr)
            lst2_data = json.loads(lst2.stdout)
            self.assertEqual([x["id"] for x in lst2_data["open"]], [2])
            self.assertEqual([x["id"] for x in lst2_data["done"]], [1])

            worker_py = tdir / "sidecar_worker.py"
            worker_py.write_text(
                f"""import os
from pathlib import Path

it = int(os.environ["MOTION_FORGE_ITER"])
fb_path = Path(os.environ["MOTION_FORGE_FEEDBACK"])
prm_path = Path(os.environ["MOTION_FORGE_PARAMS"])
insp_path = Path(os.environ["MOTION_FORGE_INSPECT_SHEET"])
brief_txt = Path(os.environ["MOTION_FORGE_BRIEF"]).read_text(encoding="utf-8")
good_src = Path({str(out_dir / 'ring3d.js')!r}).read_text(encoding="utf-8")

assert fb_path.is_file(), "missing MOTION_FORGE_FEEDBACK"
assert prm_path.is_file(), "missing MOTION_FORGE_PARAMS"
assert insp_path.is_file(), "missing MOTION_FORGE_INSPECT_SHEET"
assert "keep silhouette flush at t=0" in brief_txt
assert "widen bevel edge" not in brief_txt

if it == 1:
    Path("ring3d.js").write_text(good_src.replace("verts[o++] = R * ca;", "verts[o++] = NaN;", 1), encoding="utf-8")
    Path("ring3d.params.json").write_text('{{"hacked": true}}\\n', encoding="utf-8")
    Path("ring3d.feedback.md").write_text("wiped\\n", encoding="utf-8")
else:
    Path("ring3d.js").write_text(good_src, encoding="utf-8")
""",
                encoding="utf-8",
            )

            loop_res = self._run_mf(
                "loop", str(stage),
                "--html", str(work_html),
                "--worker", f"{sys.executable} {worker_py}",
                "--inspect-3d", "--max-triangles", "500",
                "--wobble-runs", "1",
                "--holdout-stride", "0",
                "--max-iters", "4",
                "--deadline", "2m",
                "--json",
            )
            self.assertEqual(loop_res.returncode, 0, loop_res.stdout + loop_res.stderr)
            summary = json.loads(loop_res.stdout)
            self.assertTrue(summary["ok"], summary)
            self.assertEqual(summary["status"], "passed")
            self.assertEqual(summary["iterations"], 2)
            self.assertFalse(summary["history"][0]["kept"])
            self.assertIn("inspect_3d", " ".join(summary["history"][0]["failed_checks"]))
            self.assertTrue(summary["history"][1]["kept"])
            self.assertTrue(summary["history"][1]["pass"])
            self.assertTrue(Path(summary["latest_inspect"]).is_file())
            self.assertEqual((work_dir / "ring3d.js").read_text(encoding="utf-8"), good_js)
            self.assertEqual(json.loads(work_params.read_text(encoding="utf-8")), {"scale": 1.0})
            self.assertIn("keep silhouette flush at t=0", (work_dir / "ring3d.feedback.md").read_text(encoding="utf-8"))


class TestRunnerAbsence(unittest.TestCase):
    """A host without the browser runner skips the runtime gate, never fails it."""

    def test_missing_runner_skips_with_its_reason(self):
        with tempfile.TemporaryDirectory() as d:
            stub = Path(d) / "design_pack.py"
            stub.write_text(
                "import sys\n"
                "sys.stderr.write('check_runner: could not load playwright module\\n')\n"
                "sys.exit(3)\n",
                encoding="utf-8",
            )
            with mock.patch.object(sys.modules[__name__], "DESIGN_PACK", stub):
                with self.assertRaises(unittest.SkipTest) as ctx:
                    run_check([str(LOOK)])
        self.assertIn("could not load playwright", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
