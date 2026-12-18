#!/usr/bin/env python3
"""Unit + live Kem gate tests for t3_locate.py."""
from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import urllib.request
import zlib
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "t3_locate.py"
sys.path.insert(0, str(SCRIPT.parent))
import t3_locate  # noqa: E402


def write_png(path: Path, width: int, height: int, rect: tuple[int, int, int, int] | None = None) -> None:
    """Write a minimal valid RGB PNG (with optional blue button rect) using stdlib only."""
    row_bytes = 1 + width * 3
    raw = bytearray(row_bytes * height)
    for y in range(height):
        base = y * row_bytes
        raw[base] = 0
        for x in range(width):
            px = base + 1 + x * 3
            if rect and rect[0] <= x < rect[2] and rect[1] <= y < rect[3]:
                raw[px : px + 3] = b"\x25\x63\xeb"  # vivid blue button
            else:
                raw[px : px + 3] = b"\xf8\xfa\xfc"  # light background

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.write_bytes(png)


def server_up(port: int = 8083) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


class T3LocateUnitTests(unittest.TestCase):
    def test_dpr_scaling_center(self) -> None:
        payload = {
            "found": True,
            "present": 0.92,
            "confidence": 0.81,
            "box": {"left": 0.25, "top": 0.5, "right": 0.75, "bottom": 0.75},
        }
        code, res = t3_locate.locate_from_payload(payload, (1280, 720))
        self.assertEqual(code, 0)
        self.assertEqual((res["x"], res["y"]), (640, 450))

    def test_anchor_and_offset(self) -> None:
        payload = {
            "found": True,
            "present": 0.9,
            "confidence": 0.7,
            "box": {"left": 0.1, "top": 0.2, "right": 0.3, "bottom": 0.4},
        }
        code, res = t3_locate.locate_from_payload(
            payload, (1000, 1000), anchor="bottom-right", offset=(10, -20)
        )
        self.assertEqual(code, 0)
        self.assertEqual((res["x"], res["y"]), (310, 380))

    def test_rejects_low_confidence_and_absent(self) -> None:
        low_conf = {
            "found": True,
            "present": 0.9,
            "confidence": 0.12,
            "box": {"left": 0.1, "top": 0.1, "right": 0.2, "bottom": 0.2},
        }
        code, _ = t3_locate.locate_from_payload(low_conf, (1000, 1000))
        self.assertEqual(code, 2)

        low_present = {
            "found": True,
            "present": 0.15,
            "confidence": 0.8,
            "box": {"left": 0.1, "top": 0.1, "right": 0.2, "bottom": 0.2},
        }
        code2, _ = t3_locate.locate_from_payload(low_present, (1000, 1000))
        self.assertEqual(code2, 2)

    def test_rejects_out_of_bounds_offset(self) -> None:
        payload = {
            "found": True,
            "present": 0.9,
            "confidence": 0.8,
            "box": {"left": 0.9, "top": 0.9, "right": 0.99, "bottom": 0.99},
        }
        code, _ = t3_locate.locate_from_payload(payload, (1000, 1000), offset=(150, 0))
        self.assertEqual(code, 2)

    def test_cli_offline_png_dpr_scale(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "hidpi.png"
            # 2560x1440 screenshot (2x DPR) for 1280x720 CSS viewport
            write_png(png, 2560, 1440)
            box_json = json.dumps({
                "found": True,
                "present": 0.95,
                "confidence": 0.88,
                "box": {"left": 0.5, "top": 0.5, "right": 0.5, "bottom": 0.5},
            })
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--image", str(png), "--viewport", "1280x720", "--box-json", box_json, "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual((out["x"], out["y"]), (640, 360))
            self.assertEqual(out["image_size"], [2560, 1440])
            self.assertEqual(out["viewport"], [1280, 720])

    def test_box_transport_is_decision_port_not_box_port(self) -> None:
        """--port travels as DECISION_PORT; BOX_PORT is not part of the contract."""
        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "ui.png"
            write_png(png, 100, 100)
            stub = Path(td) / "stub.sh"
            stub.write_text(
                "#!/usr/bin/env bash\n"
                "printf '{\"found\": false, \"decision_port\": \"%s\", \"box_port\": \"%s\", "
                "\"host\": \"%s\"}\\n' \"${DECISION_PORT}\" \"${BOX_PORT}\" \"${DECISION_HOST}\"\n"
                "exit 2\n",
                encoding="utf-8",
            )
            stub.chmod(0o755)
            env = {**os.environ, "CLIP_BOX_BIN": str(stub)}
            env.pop("BOX_PORT", None)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--image", str(png), "--target", "x",
                 "--port", "8083", "--json"],
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["decision_port"], "8083")
            self.assertEqual(out["box_port"], "", "BOX_PORT is no longer part of the contract")
            self.assertEqual(out["host"], "127.0.0.1")


def box_backend_available() -> bool:
    return server_up(8083) and bool(os.environ.get("CLIP_BOX_BIN") or shutil.which("jev"))


class T3LocateLiveKemTests(unittest.TestCase):
    @unittest.skipUnless(box_backend_available(), "jev box backend unavailable (server :8083 probe and jev binary both required)")
    def test_live_positive_and_negative_control(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "ui.png"
            # 1280x720 scene with a vivid blue rectangle at [480..800, 300..420]
            write_png(png, 1280, 720, rect=(480, 300, 800, 420))

            pos = subprocess.run(
                [sys.executable, str(SCRIPT), "--image", str(png), "--target", "the blue rectangle", "--viewport", "1280x720", "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(pos.returncode, 0, pos.stdout + pos.stderr)
            pos_data = json.loads(pos.stdout)
            self.assertTrue(440 <= pos_data["x"] <= 840, pos_data)
            self.assertTrue(260 <= pos_data["y"] <= 460, pos_data)

            # Kem negative control: absent object must exit 2
            neg = subprocess.run(
                [sys.executable, str(SCRIPT), "--image", str(png), "--target", "the purple unicorn", "--viewport", "1280x720", "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(neg.returncode, 2, neg.stdout + neg.stderr)


if __name__ == "__main__":
    unittest.main()
