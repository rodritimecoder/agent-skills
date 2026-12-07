from __future__ import annotations

import re
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

from verify_common import Dependency


def _write_png(path: Path, width: int, height: int, rgb: bytes) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )


def _decode_png(path: Path) -> tuple[int, int, bytes]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise Dependency("ffmpeg is required for the pixel layer but is not on PATH")
    probe = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
    )
    if probe.returncode != 0 or not probe.stdout:
        raise Dependency(f"could not decode {path}: {probe.stderr.decode('utf-8', 'replace')[-300:]}")
    dims = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True, text=True,
    ).stderr
    match = re.search(r",\s*(\d+)x(\d+)[,\s]", dims)
    if not match:
        raise Dependency(f"could not read dimensions of {path}")
    width, height = int(match.group(1)), int(match.group(2))
    if len(probe.stdout) != width * height * 3:
        raise Dependency(f"{path} decoded to {len(probe.stdout)} bytes, expected {width * height * 3}")
    return width, height, probe.stdout


def compare_pixels(before: Path, after: Path, tolerance: int = 8,
                   max_changed: float = 0.0, diff_out: Path | None = None) -> dict:
    """Compare two PNGs byte-by-byte after decoding via ffmpeg."""
    bw, bh, bpx = _decode_png(before)
    aw, ah, apx = _decode_png(after)
    if (bw, bh) != (aw, ah):
        return {
            "status": "fail",
            "detail": f"size changed {bw}x{bh} -> {aw}x{ah}",
            "changed": None, "ratio": None, "box": None, "diff": None,
        }
    changed = 0
    min_x, min_y, max_x, max_y = bw, bh, -1, -1
    diff = bytearray(bpx)
    for i in range(0, len(bpx), 3):
        d = max(abs(bpx[i] - apx[i]), abs(bpx[i + 1] - apx[i + 1]), abs(bpx[i + 2] - apx[i + 2]))
        if d > tolerance:
            changed += 1
            p = i // 3
            x, y = p % bw, p // bw
            min_x, min_y = min(min_x, x), min(min_y, y)
            max_x, max_y = max(max_x, x), max(max_y, y)
            diff[i], diff[i + 1], diff[i + 2] = 255, 0, 255
    ratio = changed / (bw * bh)
    if diff_out and changed:
        _write_png(diff_out, bw, ah, bytes(diff))
    ok = ratio <= max_changed
    return {
        "status": "pass" if ok else "fail",
        "detail": f"{changed} px changed ({ratio:.4%}) over tolerance {tolerance}, allowed {max_changed:.4%}",
        "changed": changed,
        "ratio": round(ratio, 6),
        "box": None if max_x < 0 else {"x": min_x, "y": min_y, "w": max_x - min_x + 1, "h": max_y - min_y + 1},
        "diff": str(diff_out) if diff_out and changed else None,
    }
