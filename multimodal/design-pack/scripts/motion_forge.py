#!/usr/bin/env python3
"""motion-forge — 30 fps reference-video-to-JS measurement and closed-loop gate.

Measures motion tracks, geometry, palette, and periodicity directly from native
video frames (no sparse keyframes, no SVG tracing), scaffolds a zero-dependency
Canvas 2D harness exposing deterministic window.seek(t), captures the rendered
JS via headless Chromium, and gates silhouette IoU, aspect ratio, center track,
palette fidelity, and seamless loop closure against the reference.

    motion-forge extract  reel.mp4 --from 111.97 --to 114.97 --rect 144,278,840,840 -o stage/
    motion-forge scaffold stage/ --name mobius --mode parametric --period-sec 6.0 -o out/
    motion-forge capture  out/mobius.html --fps 30 --frames 90 -o cap/
    motion-forge verify   stage/ --html out/mobius.html --check-loop --period-sec 6.0
    motion-forge verify   stage/ --html out/mobius.html --check-loop --mutate phase

Exit codes: 0 pass, 1 fail, 2 usage error, 3 runtime/dependency unavailable.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import math
import os
import re
import shutil
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import wave
from collections import Counter
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
CAPTURE_RUNNER = HERE / "motion_capture.mjs"


class CaptureError(RuntimeError):
    """Raised when deterministic browser capture fails during an evaluate pass."""

DEFAULT_BG_TOL = 35
DEFAULT_CLOSE_PX = 5
DEFAULT_WORK_WIDTH = 210
PALETTE_TOL = 28
DEFAULT_MAX_DETERMINISM_MAE = 0.005
DEFAULT_MAX_VELOCITY_MAE = 0.35
DEFAULT_MIN_AUDIO_ONSET_LIFT = 1.15
DEFAULT_AUDIO_LAG_FRAMES = 1
VALID_INSPECT_VIEWS = ("default", "front", "right", "top", "iso")
VALID_INSPECT_MODES = ("shaded", "normals", "wire")
FEEDBACK_LINE_RE = re.compile(rf"^\s*-\s*\[([ xX])\]\s*(?:{chr(35)}(\d+)\s+)?(.+?)\s*$")


def default_determinism_frame(n_frames: int) -> int:
    return max(1, n_frames // 2)


def fail_usage(msg: str) -> None:
    print(f"motion-forge: {msg}", file=sys.stderr)
    sys.exit(2)


def fail_dep(msg: str) -> None:
    print(f"motion-forge: {msg}", file=sys.stderr)
    sys.exit(3)


def l_inf(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]))


def rgb_to_hex(c: tuple[int, int, int] | list[int]) -> str:
    return "#%02x%02x%02x" % (int(c[0]), int(c[1]), int(c[2]))


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def luma(c: tuple[int, int, int] | list[int]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def parse_rect(text: str) -> tuple[int, int, int, int]:
    try:
        x, y, w, h = (int(v.strip()) for v in text.split(","))
    except ValueError:
        fail_usage("--rect wants x,y,w,h integers")
    if w <= 0 or h <= 0:
        fail_usage("--rect needs positive w and h")
    return x, y, w, h


def require_binary(name: str) -> str:
    found = shutil.which(name)
    if not found:
        fail_dep(f"{name} not found on PATH")
    return found


def probe_video(video: Path) -> dict:
    ffprobe = require_binary("ffprobe")
    cmd = [
        ffprobe, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate",
        "-of", "json", str(video),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        fail_usage(f"ffprobe failed on {video.name}: {proc.stderr.strip()}")
    streams = json.loads(proc.stdout or "{}").get("streams") or []
    if not streams:
        fail_usage(f"no video stream in {video.name}")
    s = streams[0]
    rate_str = s.get("avg_frame_rate") or s.get("r_frame_rate") or "30/1"
    if rate_str in ("0/0", "0/1", ""):
        rate_str = s.get("r_frame_rate") or "30/1"
    num_s, _, den_s = rate_str.partition("/")
    num = float(num_s or 30.0)
    den = float(den_s or 1.0)
    fps = round(num / den, 4) if den else 30.0
    if fps <= 0:
        fps = 30.0
    return {"width": int(s["width"]), "height": int(s["height"]), "fps": fps}


def probe_audio(media: Path) -> bool:
    if not media.exists():
        return False
    ffprobe = require_binary("ffprobe")
    cmd = [
        ffprobe, "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=codec_type",
        "-of", "json", str(media),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        return False
    streams = json.loads(proc.stdout or "{}").get("streams") or []
    return bool(streams)


def extract_audio_track(
    media: Path,
    t_from: float,
    duration_sec: float,
    n_frames: int,
    fps: float,
) -> dict:
    empty = {
        "present": False,
        "sample_rate": 0,
        "rms_mean": 0.0,
        "rms_max": 0.0,
        "bpm_est": None,
        "onset_frames": [],
        "onsets_sec": [],
        "frames": [],
    }
    if n_frames <= 0 or duration_sec <= 0 or not probe_audio(media):
        return empty
    ffmpeg = require_binary("ffmpeg")
    with tempfile.TemporaryDirectory() as tmp:
        wav_path = Path(tmp) / "audio.wav"
        cmd = [
            ffmpeg, "-v", "error",
            "-ss", f"{t_from:.3f}",
            "-i", str(media),
            "-t", f"{duration_sec:.3f}",
            "-vn", "-ac", "1", "-ar", "16000", "-f", "wav",
            str(wav_path), "-y",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0 or not wav_path.exists():
            return empty
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            n_wav = wf.getnframes()
            raw = wf.readframes(n_wav)
    if sw != 2 or n_wav <= 0 or sr <= 0:
        return empty
    raw_vals = struct.unpack(f"<{n_wav * n_ch}h", raw)
    if n_ch > 1:
        samples = [raw_vals[idx] / 32768.0 for idx in range(0, len(raw_vals), n_ch)]
    else:
        samples = [val / 32768.0 for val in raw_vals]
    total_samples = len(samples)
    rms_list: list[float] = []
    peak_list: list[float] = []
    for i in range(n_frames):
        s0 = min(int(i * sr / fps), total_samples)
        s1 = min(max(s0 + 1, int((i + 1) * sr / fps)), total_samples)
        seg = samples[s0:s1]
        if seg:
            rms = math.sqrt(sum(x * x for x in seg) / len(seg))
            pk = max(abs(x) for x in seg)
        else:
            rms = 0.0
            pk = 0.0
        rms_list.append(rms)
        peak_list.append(pk)

    flux = [rms_list[0] if (rms_list and rms_list[0] >= 0.05) else 0.0]
    for i in range(1, n_frames):
        flux.append(max(0.0, rms_list[i] - rms_list[i - 1]))
    mean_flux = sum(flux) / len(flux) if flux else 0.0
    var_flux = sum((f - mean_flux) ** 2 for f in flux) / len(flux) if flux else 0.0
    threshold = max(0.02, mean_flux + 1.5 * math.sqrt(var_flux))
    min_gap = max(2, int(round(fps * 0.12)))

    onset_flags = [False] * n_frames
    last_onset = -min_gap - 1
    for i in range(n_frames):
        if flux[i] < threshold:
            continue
        left_ok = i == 0 or flux[i] >= flux[i - 1]
        right_ok = i == n_frames - 1 or flux[i] >= flux[i + 1]
        if left_ok and right_ok and (i - last_onset) >= min_gap:
            onset_flags[i] = True
            last_onset = i

    rms_max = max(rms_list) if rms_list else 0.0
    rms_mean = (sum(rms_list) / len(rms_list)) if rms_list else 0.0
    frames_out: list[dict] = []
    onset_frames: list[int] = []
    onsets_sec: list[float] = []
    for i in range(n_frames):
        t_sec = round(i / fps, 4)
        rms_norm = round(rms_list[i] / rms_max, 4) if rms_max > 1e-6 else 0.0
        if onset_flags[i]:
            onset_frames.append(i + 1)
            onsets_sec.append(t_sec)
        frames_out.append({
            "frame": i + 1,
            "t_sec": t_sec,
            "rms": round(rms_list[i], 5),
            "rms_norm": rms_norm,
            "peak": round(peak_list[i], 5),
            "flux": round(flux[i], 5),
            "onset": onset_flags[i],
        })

    dts = [
        onsets_sec[k] - onsets_sec[k - 1]
        for k in range(1, len(onsets_sec))
        if 0.25 <= (onsets_sec[k] - onsets_sec[k - 1]) <= 2.0
    ]
    bpm_est = None
    if len(dts) >= 2:
        dts_sorted = sorted(dts)
        median_dt = dts_sorted[len(dts_sorted) // 2]
        if median_dt > 0:
            bpm_est = round(60.0 / median_dt, 1)

    return {
        "present": True,
        "sample_rate": sr,
        "rms_mean": round(rms_mean, 5),
        "rms_max": round(rms_max, 5),
        "bpm_est": bpm_est,
        "onset_frames": onset_frames,
        "onsets_sec": onsets_sec,
        "frames": frames_out,
    }


def extract_frames_ffmpeg(
    video: Path,
    t_from: float,
    t_to: float,
    rect: tuple[int, int, int, int] | None,
    fps_override: float | None,
    outdir: Path,
) -> list[Path]:
    ffmpeg = require_binary("ffmpeg")
    if outdir.exists():
        for old in outdir.glob("f_*.png"):
            old.unlink()
    outdir.mkdir(parents=True, exist_ok=True)

    vf_parts: list[str] = []
    if rect is not None:
        x, y, w, h = rect
        vf_parts.append(f"crop={w}:{h}:{x}:{y}")
    if fps_override is not None:
        vf_parts.append(f"fps={fps_override}")

    cmd = [
        ffmpeg, "-v", "error",
        "-ss", f"{t_from:.3f}",
        "-i", str(video),
        "-t", f"{t_to - t_from:.3f}",
    ]
    if fps_override is None:
        cmd.extend(["-vsync", "0"])
    if vf_parts:
        cmd.extend(["-vf", ",".join(vf_parts)])
    cmd.extend([str(outdir / "f_%05d.png"), "-y"])

    proc = subprocess.run(cmd, capture_output=True, text=True)
    files = sorted(outdir.glob("f_*.png"))
    if proc.returncode != 0 or not files:
        fail_usage(f"ffmpeg extract failed: {proc.stderr.strip() or 'no frames produced'}")
    return files


def _connected_components_1bit(mask_bytes: bytearray, w: int, h: int, target: int = 255) -> list[list[int]]:
    seen = bytearray(w * h)
    comps: list[list[int]] = []
    for idx in range(w * h):
        if mask_bytes[idx] != target or seen[idx]:
            continue
        seen[idx] = 1
        stack = [idx]
        pts = []
        while stack:
            p = stack.pop()
            pts.append(p)
            x = p % w
            y = p // w
            if x > 0 and mask_bytes[p - 1] == target and not seen[p - 1]:
                seen[p - 1] = 1
                stack.append(p - 1)
            if x + 1 < w and mask_bytes[p + 1] == target and not seen[p + 1]:
                seen[p + 1] = 1
                stack.append(p + 1)
            if y > 0 and mask_bytes[p - w] == target and not seen[p - w]:
                seen[p - w] = 1
                stack.append(p - w)
            if y + 1 < h and mask_bytes[p + w] == target and not seen[p + w]:
                seen[p + w] = 1
                stack.append(p + w)
        comps.append(pts)
    return comps


def border_bg_stats(im: Image.Image) -> tuple[tuple[int, int, int], int]:
    w, h = im.size
    px = im.load()
    ix = min(3, max(1, w // 40)) if w >= 12 else 0
    iy = min(3, max(1, h // 40)) if h >= 12 else 0
    x0, x1 = ix, max(ix, w - 1 - ix)
    y0, y1 = iy, max(iy, h - 1 - iy)
    border: list[tuple[int, int, int]] = []
    for x in range(x0, x1 + 1):
        border.append(px[x, y0])
        if y1 > y0:
            border.append(px[x, y1])
    for y in range(y0 + 1, y1):
        border.append(px[x0, y])
        if x1 > x0:
            border.append(px[x1, y])
    if not border:
        return (0, 0, 0), 0
    n = len(border)
    rs = sorted(c[0] for c in border)
    gs = sorted(c[1] for c in border)
    bs = sorted(c[2] for c in border)
    bg = (rs[n // 2], gs[n // 2], bs[n // 2])
    devs = sorted(l_inf(c, bg) for c in border)
    p95 = devs[min(n - 1, int(n * 0.95))]
    return bg, int(p95)


def measure_image(
    im_rgb: Image.Image,
    src_wh: tuple[int, int],
    bg_tol: int,
    close_px: int,
    work_w: int,
) -> dict:
    src_w, src_h = src_wh
    work_h = max(16, round(work_w * src_h / src_w))
    work = im_rgb.resize((work_w, work_h), Image.Resampling.BILINEAR)
    px = work.load()

    bg_rgb, bdev_p95 = border_bg_stats(work)

    raw_mask = Image.new("L", (work_w, work_h), 0)
    rm_px = raw_mask.load()
    raw_fg = 0
    for y in range(work_h):
        for x in range(work_w):
            if l_inf(px[x, y], bg_rgb) > bg_tol:
                rm_px[x, y] = 255
                raw_fg += 1

    if close_px >= 3:
        k = close_px if close_px % 2 == 1 else close_px + 1
        closed_mask = raw_mask.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.MinFilter(k))
    else:
        closed_mask = raw_mask

    cm_px = closed_mask.load()
    closed_bytes = bytearray(work_w * work_h)
    for y in range(work_h):
        base = y * work_w
        for x in range(work_w):
            closed_bytes[base + x] = 255 if cm_px[x, y] >= 128 else 0

    comps = _connected_components_1bit(closed_bytes, work_w, work_h, target=255)
    min_comp_area = max(4, int(0.002 * work_w * work_h))
    sig_comps = [c for c in comps if len(c) >= min_comp_area]
    if not sig_comps and comps:
        sig_comps = [max(comps, key=len)]

    fg_pts = [p for comp in sig_comps for p in comp]
    clean_bytes = bytearray(work_w * work_h)
    for p in fg_pts:
        clean_bytes[p] = 1

    if fg_pts:
        xs = [p % work_w for p in fg_pts]
        ys = [p // work_w for p in fg_pts]
        bx0, bx1, by0, by1 = min(xs), max(xs), min(ys), max(ys)
        bw_w = bx1 - bx0 + 1
        bh_w = by1 - by0 + 1
        cx_norm = round((bx0 + bx1 + 1) / (2.0 * work_w), 4)
        cy_norm = round((by0 + by1 + 1) / (2.0 * work_h), 4)
        w_norm = round(bw_w / work_w, 4)
        h_norm = round(bh_w / work_h, 4)
        aspect = round((bw_w / work_w * src_w) / max(1e-6, bh_w / work_h * src_h), 4)
        bbox = [
            int(round(bx0 * src_w / work_w)),
            int(round(by0 * src_h / work_h)),
            int(round(bw_w * src_w / work_w)),
            int(round(bh_w * src_h / work_h)),
        ]
    else:
        cx_norm = cy_norm = 0.5
        w_norm = h_norm = 0.0
        aspect = 0.0
        bbox = [0, 0, 0, 0]

    closed_fg_area = len(fg_pts)
    fill_ratio = round(closed_fg_area / (work_w * work_h), 4)
    ink_ratio = round(raw_fg / (work_w * work_h), 4)

    vis = bytearray(work_w * work_h)
    q: list[int] = []
    for x in range(work_w):
        for y in (0, work_h - 1):
            idx = y * work_w + x
            if not clean_bytes[idx] and not vis[idx]:
                vis[idx] = 1
                q.append(idx)
    for y in range(1, work_h - 1):
        for x in (0, work_w - 1):
            idx = y * work_w + x
            if not clean_bytes[idx] and not vis[idx]:
                vis[idx] = 1
                q.append(idx)
    qi = 0
    while qi < len(q):
        p = q[qi]
        qi += 1
        x = p % work_w
        y = p // work_w
        if x > 0 and not clean_bytes[p - 1] and not vis[p - 1]:
            vis[p - 1] = 1
            q.append(p - 1)
        if x + 1 < work_w and not clean_bytes[p + 1] and not vis[p + 1]:
            vis[p + 1] = 1
            q.append(p + 1)
        if y > 0 and not clean_bytes[p - work_w] and not vis[p - work_w]:
            vis[p - work_w] = 1
            q.append(p - work_w)
        if y + 1 < work_h and not clean_bytes[p + work_w] and not vis[p + work_w]:
            vis[p + work_w] = 1
            q.append(p + work_w)

    hole_pts = [i for i in range(work_w * work_h) if not clean_bytes[i] and not vis[i]]
    min_hole_area = max(16, int(0.004 * work_w * work_h))
    if len(hole_pts) >= min_hole_area and closed_fg_area > 0:
        hxs = [p % work_w for p in hole_pts]
        hys = [p // work_w for p in hole_pts]
        hx0, hx1, hy0, hy1 = min(hxs), max(hxs), min(hys), max(hys)
        hole_bbox = [
            int(round(hx0 * src_w / work_w)),
            int(round(hy0 * src_h / work_h)),
            int(round((hx1 - hx0 + 1) * src_w / work_w)),
            int(round((hy1 - hy0 + 1) * src_h / work_h)),
        ]
        hole_ratio = round(math.sqrt(len(hole_pts) / (closed_fg_area + len(hole_pts))), 4)
    else:
        hole_bbox = None
        hole_ratio = 0.0

    return {
        "work": work,
        "clean_mask": clean_bytes,
        "work_wh": (work_w, work_h),
        "bg_rgb": bg_rgb,
        "bg_hex": rgb_to_hex(bg_rgb),
        "border_dev_p95": bdev_p95,
        "bbox": bbox,
        "hole_bbox": hole_bbox,
        "cx_norm": cx_norm,
        "cy_norm": cy_norm,
        "w_norm": w_norm,
        "h_norm": h_norm,
        "aspect": aspect,
        "hole_ratio": hole_ratio,
        "fill_ratio": fill_ratio,
        "ink_ratio": ink_ratio,
    }


def image_mae(im_a: Image.Image, im_b: Image.Image) -> float:
    if im_a.size != im_b.size:
        im_b = im_b.resize(im_a.size, Image.Resampling.BILINEAR)
    w, h = im_a.size
    pa = im_a.load()
    pb = im_b.load()
    total = 0
    for y in range(h):
        for x in range(w):
            a = pa[x, y]
            b = pb[x, y]
            total += abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])
    return total / (w * h * 3.0 * 255.0)


def mask_iou(mask_a: bytearray, mask_b: bytearray) -> float:
    inter = 0
    union = 0
    for a, b in zip(mask_a, mask_b):
        if a and b:
            inter += 1
            union += 1
        elif a or b:
            union += 1
    return (inter / union) if union else 1.0


def synthetic_mask_from_entry(entry: dict, src_wh: tuple[int, int], work_wh: tuple[int, int]) -> bytearray:
    src_w, src_h = src_wh
    work_w, work_h = work_wh
    bx, by, bw, bh = entry["bbox"]
    out = bytearray(work_w * work_h)
    if bw <= 0 or bh <= 0:
        return out

    im = Image.new("L", (work_w, work_h), 0)
    dr = ImageDraw.Draw(im)
    x0 = bx * work_w / src_w
    y0 = by * work_h / src_h
    x1 = (bx + bw) * work_w / src_w - 1
    y1 = (by + bh) * work_h / src_h - 1
    dr.ellipse([x0, y0, x1, y1], fill=1)

    hb = entry.get("hole_bbox")
    hr = float(entry.get("hole_ratio") or 0.0)
    if hb and hr > 0.05 and hb[2] > 0 and hb[3] > 0:
        hx0 = hb[0] * work_w / src_w
        hy0 = hb[1] * work_h / src_h
        hx1 = (hb[0] + hb[2]) * work_w / src_w - 1
        hy1 = (hb[1] + hb[3]) * work_h / src_h - 1
        dr.ellipse([hx0, hy0, hx1, hy1], fill=0)

    px = im.load()
    for y in range(work_h):
        base = y * work_w
        for x in range(work_w):
            out[base + x] = 1 if px[x, y] else 0
    return out


def cluster_palette(counts: Counter, tol: int = PALETTE_TOL, floor: float = 0.01, limit: int = 6) -> list[dict]:
    total = sum(counts.values())
    if total == 0:
        return []
    keep = max(1, int(total * floor))
    centres: list[list] = []
    for colour, n in counts.most_common():
        for c in centres:
            if l_inf(colour, c[0]) <= tol:
                c[1] += n
                break
        else:
            centres.append([colour, n])
    centres = [c for c in centres if c[1] >= keep]
    centres.sort(key=lambda c: -c[1])
    out = []
    for colour, n in centres[:limit]:
        out.append({
            "hex": rgb_to_hex(colour),
            "rgb": list(colour),
            "share": round(n / total, 4),
        })
    return out


def aggregate_palette(work_ims: list[Image.Image], bg_rgbs: list[tuple[int, int, int]], bg_tol: int) -> dict:
    n = len(bg_rgbs)
    bg_rgb = (
        sorted(c[0] for c in bg_rgbs)[n // 2],
        sorted(c[1] for c in bg_rgbs)[n // 2],
        sorted(c[2] for c in bg_rgbs)[n // 2],
    )
    step = max(1, len(work_ims) // 12)
    fg_counts: Counter = Counter()
    bg_lumas: list[float] = []
    for idx in range(0, len(work_ims), step):
        im = work_ims[idx]
        px = im.load()
        w, h = im.size
        for y in range(h):
            for x in range(w):
                c = px[x, y]
                if l_inf(c, bg_rgb) > bg_tol:
                    fg_counts[c] += 1
                else:
                    bg_lumas.append(luma(c))

    clusters = cluster_palette(fg_counts, tol=PALETTE_TOL, floor=0.008, limit=6)
    bg_l = luma(bg_rgb)
    ink = next((c["hex"] for c in clusters if abs(luma(c["rgb"]) - bg_l) >= 30), None)
    if ink is None:
        ink = clusters[0]["hex"] if clusters else ("#18181c" if bg_l > 127 else "#f0efe8")

    bg_lumas.sort()
    nl = len(bg_lumas)
    luma_stats = {
        "p5": round(bg_lumas[int(nl * 0.05)], 1) if nl else round(bg_l, 1),
        "p50": round(bg_lumas[nl // 2], 1) if nl else round(bg_l, 1),
        "p95": round(bg_lumas[min(nl - 1, int(nl * 0.95))], 1) if nl else round(bg_l, 1),
    }

    return {
        "background": rgb_to_hex(bg_rgb),
        "background_rgb": list(bg_rgb),
        "ink": ink,
        "ink_rgb": list(hex_to_rgb(ink)),
        "bg_luma": luma_stats,
        "fg_clusters": clusters,
    }


def _autocorr_peak(vals: list[float]) -> tuple[int | None, float]:
    n = len(vals)
    if n < 24:
        return None, 0.0
    max_lag = min(n - 16, int(n * 0.75))
    if max_lag < 8:
        return None, 0.0
    best_lag = None
    best_corr = 0.0
    for lag in range(6, max_lag + 1):
        xs = vals[: n - lag]
        ys = vals[lag:]
        m = len(xs)
        mx = sum(xs) / m
        my = sum(ys) / m
        num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
        dx = math.sqrt(sum((a - mx) ** 2 for a in xs))
        dy = math.sqrt(sum((b - my) ** 2 for b in ys))
        if dx < 1e-6 or dy < 1e-6:
            continue
        corr = num / (dx * dy)
        if corr > best_corr:
            best_corr = corr
            best_lag = lag
    if best_lag is not None and best_corr >= 0.45:
        return best_lag, round(best_corr, 3)
    return None, round(best_corr, 3)


def compute_velocity_profile(deltas: list[float], bins: int = 8, noise_floor: float = 0.001) -> list[float]:
    if bins <= 0:
        return []
    raw_deltas = deltas if deltas else [0.0]
    m_deltas = len(raw_deltas)
    bin_means: list[float] = []
    for b in range(bins):
        i0 = int(b * m_deltas / bins)
        i1 = min(m_deltas, max(i0 + 1, int((b + 1) * m_deltas / bins)))
        seg = raw_deltas[i0:i1]
        bin_means.append(sum(seg) / len(seg) if seg else 0.0)
    max_bin = max(bin_means) if bin_means else 0.0
    if max_bin <= noise_floor:
        return [0.0] * bins
    return [round(val / max_bin, 3) for val in bin_means]


def compute_audio_onset_lift(deltas: list[float], onset_frames: list[int], lag_frames: int = 1) -> float:
    if len(deltas) < 2 or not onset_frames:
        return 0.0
    mean_delta = sum(deltas[1:]) / (len(deltas) - 1)
    if mean_delta <= 1e-6:
        return 0.0
    peaks: list[float] = []
    for f in onset_frames:
        idx = int(f) - 1
        lo = max(1, idx - lag_frames)
        hi = min(len(deltas), idx + lag_frames + 1)
        peaks.append(max(deltas[lo:hi]) if lo < hi else 0.0)
    if not peaks:
        return 0.0
    return round((sum(peaks) / len(peaks)) / mean_delta, 4)


def analyze_kinematics(series: list[dict], work_ims: list[Image.Image], fps: float) -> dict:
    deltas = [s["delta_mae"] for s in series[1:]]
    mean_d = sum(deltas) / len(deltas) if deltas else 0.0
    max_d = max(deltas) if deltas else 0.0
    moving = sum(1 for d in deltas if d > 0.003)
    moving_ratio = (moving / len(deltas)) if deltas else 0.0
    motion_kind = "stepped" if deltas and moving_ratio <= 0.4 else "continuous"

    lag_cy, corr_cy = _autocorr_peak([s["cy_norm"] for s in series])
    lag_ink, corr_ink = _autocorr_peak([s["ink_ratio"] for s in series])
    if corr_cy >= corr_ink and lag_cy is not None:
        osc_frames, osc_corr = lag_cy, corr_cy
    elif lag_ink is not None:
        osc_frames, osc_corr = lag_ink, corr_ink
    else:
        osc_frames, osc_corr = None, max(corr_cy, corr_ink)

    end_start = image_mae(work_ims[0], work_ims[-1]) if len(work_ims) >= 2 else 0.0
    velocity_profile = compute_velocity_profile(deltas, bins=8)
    peak_idx = max(range(1, len(series)), key=lambda i: series[i]["delta_mae"]) if len(series) > 1 else 0
    peak_motion_t_sec = round(float(series[peak_idx]["t_sec"]), 4) if series else 0.0

    return {
        "motion_kind": motion_kind,
        "mean_delta_mae": round(mean_d, 5),
        "max_delta_mae": round(max_d, 5),
        "moving_frame_ratio": round(moving_ratio, 3),
        "secondary_period_frames": osc_frames,
        "secondary_period_sec": round(osc_frames / fps, 3) if osc_frames else None,
        "secondary_corr": osc_corr,
        "end_to_start_mae": round(end_start, 4),
        "loop_closed": end_start <= 0.04,
        "velocity_profile": velocity_profile,
        "peak_motion_t_sec": peak_motion_t_sec,
    }


def _sheet_indices(n: int, max_tiles: int = 12) -> list[int]:
    if n <= 0:
        return []
    if n <= max_tiles:
        return list(range(n))
    return [round(i * (n - 1) / (max_tiles - 1)) for i in range(max_tiles)]


def make_contact_sheet(frame_files: list[Path], fps: float, out: Path, max_tiles: int = 12) -> None:
    n = len(frame_files)
    if n == 0:
        return
    indices = _sheet_indices(n, max_tiles)

    sample = Image.open(frame_files[0]).convert("RGB")
    sw, sh = sample.size
    tile_w = 240
    tile_h = max(48, round(tile_w * sh / sw))
    cols = 4
    rows = (len(indices) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tile_w, rows * tile_h), (24, 24, 28))
    draw = ImageDraw.Draw(sheet)

    for k, fi in enumerate(indices):
        tile = Image.open(frame_files[fi]).convert("RGB").resize((tile_w, tile_h), Image.Resampling.BILINEAR)
        x0 = (k % cols) * tile_w
        y0 = (k // cols) * tile_h
        sheet.paste(tile, (x0, y0))
        label = f"f{fi + 1:03d} {fi / fps:4.2f}s"
        draw.rectangle([x0 + 4, y0 + 4, x0 + 108, y0 + 20], fill=(24, 24, 28))
        draw.text((x0 + 8, y0 + 6), label, fill=(240, 239, 237))

    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=85)


def select_hero_indices(series: list[dict]) -> list[tuple[int, list[str]]]:
    n = len(series)
    if n == 0:
        return []
    candidates: list[tuple[str, int]] = [("start", 0)]
    pos_aspect = [(i, s["aspect"]) for i, s in enumerate(series) if s["aspect"] > 0]
    min_idx = min(pos_aspect, key=lambda item: item[1])[0] if pos_aspect else 0
    candidates.append(("min_aspect", min_idx))
    max_idx = max(range(n), key=lambda i: series[i]["aspect"])
    candidates.append(("max_aspect", max_idx))
    if n > 1:
        peak_idx = max(range(1, n), key=lambda i: series[i]["delta_mae"])
        candidates.append(("peak_motion", peak_idx))
    candidates.append(("end", n - 1))

    roles_by_idx: dict[int, list[str]] = {}
    for role, idx in candidates:
        roles_by_idx.setdefault(idx, []).append(role)
    if len(roles_by_idx) < min(5, n) and (n // 2) not in roles_by_idx:
        roles_by_idx[n // 2] = ["mid"]
    return sorted(roles_by_idx.items(), key=lambda item: item[0])


def export_hero_frames(frame_files: list[Path], series: list[dict], heroes_dir: Path) -> list[dict]:
    if heroes_dir.exists():
        for old in heroes_dir.glob("*.png"):
            old.unlink()
    heroes_dir.mkdir(parents=True, exist_ok=True)
    heroes: list[dict] = []
    for k, (idx, roles) in enumerate(select_hero_indices(series), start=1):
        fname = f"{k:02d}_{roles[0]}_f{idx + 1:05d}.png"
        shutil.copy2(frame_files[idx], heroes_dir / fname)
        heroes.append({
            "role": roles[0],
            "roles": roles,
            "frame": idx + 1,
            "t_sec": series[idx]["t_sec"],
            "file": f"heroes/{fname}",
        })
    return heroes


def _valid_rect(rect, frame_wh: tuple[int, int]):
    if not isinstance(rect, (list, tuple)) or len(rect) != 4:
        return None
    try:
        x, y, w, h = (float(v) for v in rect)
    except (TypeError, ValueError):
        return None
    fw, fh = float(frame_wh[0]), float(frame_wh[1])
    if w <= 0 or h <= 0 or fw <= 0 or fh <= 0:
        return None
    x0 = max(0.0, min(fw, x))
    y0 = max(0.0, min(fh, y))
    x1 = max(0.0, min(fw, x + w))
    y1 = max(0.0, min(fh, y + h))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    return (x0, y0, x1, y1)


def draw_bbox_overlay(im: Image.Image, entry: dict, src_wh: tuple[int, int] | None = None) -> Image.Image:
    out = im.convert("RGB").copy()
    fw, fh = src_wh if src_wh is not None else out.size
    sx = out.size[0] / max(1, fw)
    sy = out.size[1] / max(1, fh)
    draw = ImageDraw.Draw(out)
    lw = max(2, round(min(out.size) / 140))

    def _scaled(rect):
        r = _valid_rect(rect, (fw, fh))
        if r is None:
            return None
        return [r[0] * sx, r[1] * sy, r[2] * sx, r[3] * sy]

    box = _scaled(entry.get("bbox"))
    if box is not None:
        draw.rectangle(box, outline=(235, 64, 64), width=lw)
    hole = _scaled(entry.get("hole_bbox"))
    if hole is not None:
        draw.rectangle(hole, outline=(56, 210, 235), width=lw)
    cx = float(entry.get("cx_norm") or 0.5) * out.size[0]
    cy = float(entry.get("cy_norm") or 0.5) * out.size[1]
    rad = max(6, lw * 4)
    draw.line([(cx - rad, cy), (cx + rad, cy)], fill=(250, 220, 60), width=lw)
    draw.line([(cx, cy - rad), (cx, cy + rad)], fill=(250, 220, 60), width=lw)
    return out


def make_bbox_sheet(frame_files: list[Path], series: list[dict], fps: float, out: Path, max_tiles: int = 12) -> None:
    n = min(len(frame_files), len(series))
    if n == 0:
        return
    indices = _sheet_indices(n, max_tiles)
    sample = Image.open(frame_files[0]).convert("RGB")
    sw, sh = sample.size
    tile_w = 300
    tile_h = max(48, round(tile_w * sh / sw))
    cols = 4
    rows = (len(indices) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tile_w, rows * tile_h), (24, 24, 28))
    draw = ImageDraw.Draw(sheet)
    for k, fi in enumerate(indices):
        tile = Image.open(frame_files[fi]).convert("RGB").resize((tile_w, tile_h), Image.Resampling.BILINEAR)
        tile = draw_bbox_overlay(tile, series[fi], src_wh=(sw, sh))
        x0 = (k % cols) * tile_w
        y0 = (k // cols) * tile_h
        sheet.paste(tile, (x0, y0))
        frame_no = int(series[fi].get("frame") or fi + 1)
        t_sec = float(series[fi].get("t_sec") if series[fi].get("t_sec") is not None else fi / fps)
        label = f"f{frame_no:03d} {t_sec:4.2f}s"
        draw.rectangle([x0 + 4, y0 + 4, x0 + 108, y0 + 20], fill=(24, 24, 28))
        draw.text((x0 + 8, y0 + 6), label, fill=(240, 239, 237))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)


def _zoom_crop_rect(entry: dict, frame_wh: tuple[int, int], margin: float = 0.15) -> tuple[int, int, int, int]:
    fw, fh = frame_wh
    r = _valid_rect(entry.get("bbox"), frame_wh)
    if r is None:
        return (fw // 4, fh // 4, max(fw // 4 + 1, (3 * fw) // 4), max(fh // 4 + 1, (3 * fh) // 4))
    bw = r[2] - r[0]
    bh = r[3] - r[1]
    x0 = int(max(0, round(r[0] - bw * margin)))
    y0 = int(max(0, round(r[1] - bh * margin)))
    x1 = int(min(fw, round(r[2] + bw * margin)))
    y1 = int(min(fh, round(r[3] + bh * margin)))
    return (x0, y0, max(x0 + 1, x1), max(y0 + 1, y1))


def export_zoom_frames(frame_files: list[Path], series: list[dict], zooms_dir: Path) -> list[dict]:
    if zooms_dir.exists():
        for old in zooms_dir.glob("*.png"):
            old.unlink()
    zooms_dir.mkdir(parents=True, exist_ok=True)
    zooms: list[dict] = []
    for k, (idx, roles) in enumerate(select_hero_indices(series), start=1):
        if idx >= len(frame_files):
            continue
        im = Image.open(frame_files[idx]).convert("RGB")
        rect = _zoom_crop_rect(series[idx], im.size)
        crop = im.crop(rect)
        if crop.size[0] < 480:
            new_h = max(1, round(480 * crop.size[1] / crop.size[0]))
            crop = crop.resize((480, new_h), Image.Resampling.LANCZOS)
        frame_no = int(series[idx].get("frame") or idx + 1)
        fname = f"{k:02d}_{roles[0]}_f{frame_no:05d}_zoom.png"
        crop.save(zooms_dir / fname)
        zooms.append({
            "role": roles[0],
            "roles": roles,
            "frame": frame_no,
            "t_sec": series[idx]["t_sec"],
            "file": f"zooms/{fname}",
            "crop_rect": list(rect),
            "bbox": series[idx].get("bbox"),
        })
    return zooms


def make_zoom_sheet(zooms: list[dict], stage_dir: Path, out: Path) -> None:
    entries = [z for z in zooms if (stage_dir / str(z.get("file") or "")).is_file()]
    if not entries:
        return
    tile_w, tile_h, label_h = 260, 220, 20
    cols = 3
    rows = (len(entries) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tile_w, rows * (tile_h + label_h)), (24, 24, 28))
    draw = ImageDraw.Draw(sheet)
    for k, z in enumerate(entries):
        im = Image.open(stage_dir / str(z["file"])).convert("RGB")
        im.thumbnail((tile_w - 8, tile_h - 8), Image.Resampling.LANCZOS)
        x0 = (k % cols) * tile_w
        y0 = (k // cols) * (tile_h + label_h)
        sheet.paste(im, (x0 + (tile_w - im.size[0]) // 2, y0))
        label = f"{z.get('role')} f{int(z.get('frame') or 0):03d} {float(z.get('t_sec') or 0):.2f}s"
        draw.text((x0 + 6, y0 + tile_h + 4), label, fill=(240, 239, 237))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)


def silhouette_diff_image(
    ref_mask: bytearray,
    ref_wh: tuple[int, int],
    rend_mask: bytearray,
    rend_wh: tuple[int, int],
    out_wh: tuple[int, int],
) -> Image.Image:
    ref_im = Image.frombytes("L", ref_wh, bytes(ref_mask))
    if ref_im.size != out_wh:
        ref_im = ref_im.resize(out_wh, Image.Resampling.NEAREST)
    rend_im = Image.frombytes("L", rend_wh, bytes(rend_mask))
    if rend_im.size != out_wh:
        rend_im = rend_im.resize(out_wh, Image.Resampling.NEAREST)
    rb = ref_im.tobytes()
    gb = rend_im.tobytes()
    out_buf = bytearray(out_wh[0] * out_wh[1] * 3)
    j = 0
    for a, b in zip(rb, gb):
        if a and b:
            out_buf[j] = 96
            out_buf[j + 1] = 98
            out_buf[j + 2] = 108
        elif a and not b:
            out_buf[j] = 235
            out_buf[j + 1] = 64
            out_buf[j + 2] = 64
        elif not a and b:
            out_buf[j] = 56
            out_buf[j + 1] = 210
            out_buf[j + 2] = 235
        else:
            out_buf[j] = 24
            out_buf[j + 1] = 24
            out_buf[j + 2] = 28
        j += 3
    return Image.frombytes("RGB", out_wh, bytes(out_buf))


def make_diff_sheet(
    ref_ims: list[Image.Image],
    rend_ims: list[Image.Image],
    ref_masks: list[bytearray],
    ref_wh: tuple[int, int],
    rend_masks: list[bytearray],
    rend_whs: list[tuple[int, int]],
    ious: list[float],
    fps: float,
    out: Path,
    max_rows: int = 6,
    orig_indices: list[int] | None = None,
) -> None:
    n = min(len(ref_ims), len(rend_ims), len(ref_masks), len(rend_masks))
    if n == 0:
        return
    indices = [round(i * (n - 1) / (max_rows - 1)) for i in range(min(max_rows, n))] if n > 1 else [0]
    w, h = rend_ims[0].size
    tile_w = 180
    tile_h = max(48, round(tile_w * h / w))
    header_h = 22
    sheet = Image.new("RGB", (tile_w * 3, header_h + tile_h * len(indices)), (24, 24, 28))
    draw = ImageDraw.Draw(sheet)
    draw.text((8, 6), "REF", fill=(240, 239, 237))
    draw.text((tile_w + 8, 6), "RENDER", fill=(240, 239, 237))
    draw.text((tile_w * 2 + 8, 6), "SILHOUETTE  R:ref C:js", fill=(240, 239, 237))

    for row, fi in enumerate(indices):
        orig_fi = orig_indices[fi] if orig_indices is not None and fi < len(orig_indices) else fi
        y0 = header_h + row * tile_h
        ref_t = ref_ims[fi].resize((tile_w, tile_h), Image.Resampling.BILINEAR)
        rend_t = rend_ims[fi].resize((tile_w, tile_h), Image.Resampling.BILINEAR)
        diff_t = silhouette_diff_image(ref_masks[fi], ref_wh, rend_masks[fi], rend_whs[fi], (tile_w, tile_h))
        sheet.paste(ref_t, (0, y0))
        sheet.paste(rend_t, (tile_w, y0))
        sheet.paste(diff_t, (tile_w * 2, y0))
        draw.rectangle([4, y0 + 4, 88, y0 + 20], fill=(24, 24, 28))
        draw.text((8, y0 + 6), f"f{orig_fi + 1:03d} {orig_fi / fps:.2f}s", fill=(240, 239, 237))
        iou_x = tile_w * 2 + 4
        draw.rectangle([iou_x, y0 + 4, iou_x + 76, y0 + 20], fill=(24, 24, 28))
        draw.text((iou_x + 4, y0 + 6), f"IoU {ious[fi]:.2f}", fill=(240, 239, 237))

    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)


def cmd_extract(args) -> int:
    video = Path(args.video)
    if not video.exists():
        fail_usage(f"no such video: {video}")
    if args.audio:
        audio_src = Path(args.audio)
        if not audio_src.exists():
            fail_usage(f"no such audio file: {audio_src}")
    else:
        audio_src = video
    if args.to <= args.from_:
        fail_usage("--to must be after --from")
    rect = parse_rect(args.rect) if args.rect else None
    stage = Path(args.out)

    info = probe_video(video)
    fps = float(args.fps) if args.fps is not None else info["fps"]

    frames_dir = stage / "frames"
    frame_files = extract_frames_ffmpeg(video, args.from_, args.to, rect, args.fps, frames_dir)
    first_im = Image.open(frame_files[0]).convert("RGB")
    src_wh = first_im.size

    series: list[dict] = []
    work_ims: list[Image.Image] = []
    bg_rgbs: list[tuple[int, int, int]] = []
    for idx, fpath in enumerate(frame_files):
        im = first_im if idx == 0 else Image.open(fpath).convert("RGB")
        m = measure_image(im, src_wh, args.bg_tol, args.close_px, args.work_width)
        delta = 0.0 if idx == 0 else image_mae(work_ims[-1], m["work"])
        work_ims.append(m["work"])
        bg_rgbs.append(m["bg_rgb"])
        series.append({
            "frame": idx + 1,
            "t_sec": round(idx / fps, 4),
            "bbox": m["bbox"],
            "hole_bbox": m["hole_bbox"],
            "cx_norm": m["cx_norm"],
            "cy_norm": m["cy_norm"],
            "w_norm": m["w_norm"],
            "h_norm": m["h_norm"],
            "aspect": m["aspect"],
            "hole_ratio": m["hole_ratio"],
            "fill_ratio": m["fill_ratio"],
            "ink_ratio": m["ink_ratio"],
            "border_dev_p95": m["border_dev_p95"],
            "delta_mae": round(delta, 5),
        })

    pal = aggregate_palette(work_ims, bg_rgbs, args.bg_tol)
    kin = analyze_kinematics(series, work_ims, fps)
    aspect_vals = [s["aspect"] for s in series if s["aspect"] > 0]
    heroes = export_hero_frames(frame_files, series, stage / "heroes")
    zooms = export_zoom_frames(frame_files, series, stage / "zooms")
    audio = extract_audio_track(audio_src, args.from_, len(series) / fps, len(series), fps)
    trace = {
        "schema": "motion-forge.trace.v1",
        "source": {
            "video": video.name,
            "source_wh": [info["width"], info["height"]],
            "crop_rect": list(rect) if rect else [0, 0, src_wh[0], src_wh[1]],
        },
        "window": {
            "from_sec": round(args.from_, 3),
            "to_sec": round(args.to, 3),
            "duration_sec": round(len(series) / fps, 4),
            "fps": fps,
            "frames": len(series),
            "crop_wh": list(src_wh),
        },
        "params": {
            "bg_tol": args.bg_tol,
            "close_px": args.close_px,
            "work_width": args.work_width,
        },
        "palette": pal,
        "kinematics": {
            **kin,
            "aspect_min": min(aspect_vals) if aspect_vals else 0.0,
            "aspect_max": max(aspect_vals) if aspect_vals else 0.0,
        },
        "audio": audio,
        "heroes": heroes,
        "zooms": zooms,
        "inspection": {
            "sheet": "sheet.jpg",
            "heroes_dir": "heroes",
            "zooms_dir": "zooms",
            "zoom_sheet": "zoom_sheet.jpg",
            "bbox_sheet": "bbox_sheet.jpg",
        },
        "series": series,
    }

    stage.mkdir(parents=True, exist_ok=True)
    (stage / "trace.json").write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")
    make_contact_sheet(frame_files, fps, stage / "sheet.jpg")
    make_bbox_sheet(frame_files, series, fps, stage / "bbox_sheet.jpg")
    make_zoom_sheet(zooms, stage, stage / "zoom_sheet.jpg")

    if args.json:
        print(json.dumps(trace, indent=2))
        return 0

    print(
        f"extract  {video.name}  {len(series)} frames @ {fps:.2f} fps  "
        f"crop {src_wh[0]}x{src_wh[1]}  bg {pal['background']}  ink {pal['ink']}"
    )
    print(
        f"  aspect {trace['kinematics']['aspect_max']:.3f} -> {trace['kinematics']['aspect_min']:.3f}  "
        f"kind={kin['motion_kind']}  end_to_start_mae={kin['end_to_start_mae']:.4f}"
    )
    if kin["secondary_period_sec"] is not None:
        print(
            f"  secondary period ~{kin['secondary_period_frames']} frames "
            f"({kin['secondary_period_sec']}s, r={kin['secondary_corr']})"
        )
    if audio["present"]:
        bpm_note = f"  bpm~{audio['bpm_est']}" if audio["bpm_est"] is not None else ""
        print(f"  audio onsets={len(audio['onsets_sec'])}  rms_max={audio['rms_max']:.3f}{bpm_note}")
    print(f"wrote {stage / 'trace.json'}, {stage / 'sheet.jpg'}, {stage / 'bbox_sheet.jpg'}, {stage / 'zoom_sheet.jpg'}, {len(heroes)} heroes in {stage / 'heroes'}, {len(zooms)} zooms in {stage / 'zooms'}, and {len(frame_files)} frames")
    return 0


def _capture_dims(crop_wh: list[int], max_side: int = 420) -> tuple[int, int]:
    cw, ch = crop_wh
    m = max(cw, ch)
    if m <= max_side:
        return int(cw), int(ch)
    scale = max_side / m
    return max(64, int(round(cw * scale / 2.0) * 2)), max(64, int(round(ch * scale / 2.0) * 2))


def _js_source(trace: dict, mode: str, period_sec: float, renderer: str = "canvas2d") -> str:
    compact_series = [
        [
            round(s["t_sec"], 4),
            s["cx_norm"],
            s["cy_norm"],
            s["w_norm"],
            s["h_norm"],
            s["hole_ratio"],
            s["ink_ratio"],
        ]
        for s in trace["series"]
    ]
    spec = {
        "schema": trace["schema"],
        "width": _capture_dims(trace["window"]["crop_wh"])[0],
        "height": _capture_dims(trace["window"]["crop_wh"])[1],
        "fps": trace["window"]["fps"],
        "frames": trace["window"]["frames"],
        "durationSec": trace["window"]["duration_sec"],
        "periodSec": period_sec,
        "bg": trace["palette"]["background"],
        "ink": trace["palette"]["ink"],
        "series": compact_series,
    }
    audio = trace.get("audio") or {}
    audio_frames = audio.get("frames") or []
    if audio.get("present") and len(audio_frames) == len(trace["series"]):
        spec["audioRms"] = [f["rms_norm"] for f in audio_frames]
        spec["audioOnsets"] = [1 if f["onset"] else 0 for f in audio_frames]
    spec_json = json.dumps(spec, separators=(",", ":"))

    if renderer == "webgl":
        body_src = """  const VALID_VIEWS = ["default", "front", "right", "top", "iso"];
  const VALID_MODES = ["shaded", "normals", "wire"];
  const DEFAULT_PARAMS = { scale: 1.0, depthScale: 1.0, yawOffsetDeg: 0.0, lightIntensity: 0.10 };
  const activeParams = Object.assign({}, DEFAULT_PARAMS);

  function getParams() {
    return Object.assign({}, activeParams);
  }

  function setParams(overrides) {
    if (!overrides || typeof overrides !== "object") {
      return getParams();
    }
    if (typeof overrides.scale === "number" && Number.isFinite(overrides.scale)) {
      activeParams.scale = Math.max(0.05, overrides.scale);
    }
    if (typeof overrides.depthScale === "number" && Number.isFinite(overrides.depthScale)) {
      activeParams.depthScale = Math.max(0.0, overrides.depthScale);
    }
    if (typeof overrides.yawOffsetDeg === "number" && Number.isFinite(overrides.yawOffsetDeg)) {
      activeParams.yawOffsetDeg = overrides.yawOffsetDeg;
    }
    if (typeof overrides.lightIntensity === "number" && Number.isFinite(overrides.lightIntensity)) {
      activeParams.lightIntensity = Math.min(1.0, Math.max(0.0, overrides.lightIntensity));
    }
    return getParams();
  }

  function parseHexRgb(hex) {
    const clean = hex.replace(/[^0-9a-f]/gi, "");
    const n = parseInt(clean.padEnd(6, "0").slice(0, 6), 16);
    return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
  }

  function mat4Perspective(fovRad, aspect, near, far) {
    const f = 1.0 / Math.tan(fovRad * 0.5);
    const nf = 1.0 / (near - far);
    return new Float32Array([
      f / Math.max(1e-4, aspect), 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) * nf, -1,
      0, 0, 2 * far * near * nf, 0,
    ]);
  }

  function mat4Ortho(l, r, b, t, n, f) {
    const rl = 1.0 / (r - l);
    const tb = 1.0 / (t - b);
    const fn = 1.0 / (f - n);
    return new Float32Array([
      2 * rl, 0, 0, 0,
      0, 2 * tb, 0, 0,
      0, 0, -2 * fn, 0,
      -(r + l) * rl, -(t + b) * tb, -(f + n) * fn, 1,
    ]);
  }

  function mat4Translate(tx, ty, tz) {
    return new Float32Array([
      1, 0, 0, 0,
      0, 1, 0, 0,
      0, 0, 1, 0,
      tx, ty, tz, 1,
    ]);
  }

  function mat4RotateX(rad) {
    const c = Math.cos(rad);
    const s = Math.sin(rad);
    return new Float32Array([
      1, 0, 0, 0,
      0, c, s, 0,
      0, -s, c, 0,
      0, 0, 0, 1,
    ]);
  }

  function mat4RotateY(rad) {
    const c = Math.cos(rad);
    const s = Math.sin(rad);
    return new Float32Array([
      c, 0, -s, 0,
      0, 1, 0, 0,
      s, 0, c, 0,
      0, 0, 0, 1,
    ]);
  }

  function mat4Scale(sx, sy, sz) {
    return new Float32Array([
      sx, 0, 0, 0,
      0, sy, 0, 0,
      0, 0, sz, 0,
      0, 0, 0, 1,
    ]);
  }

  function mat4Mul(a, b) {
    const out = new Float32Array(16);
    for (let c = 0; c < 4; c++) {
      for (let r = 0; r < 4; r++) {
        out[c * 4 + r] =
          a[r] * b[c * 4] +
          a[4 + r] * b[c * 4 + 1] +
          a[8 + r] * b[c * 4 + 2] +
          a[12 + r] * b[c * 4 + 3];
      }
    }
    return out;
  }

  function mat3FromMat4Upper(m) {
    return new Float32Array([
      m[0], m[1], m[2],
      m[4], m[5], m[6],
      m[8], m[9], m[10],
    ]);
  }

  const GL_STATE = new WeakMap();

  function compileShader(gl, type, src) {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      throw new Error(gl.getShaderInfoLog(sh) || "shader compile failed");
    }
    return sh;
  }

  function ensureGl(gl) {
    let st = GL_STATE.get(gl);
    if (st) return st;
    const vsSrc = [
      "attribute vec3 aPos;",
      "attribute vec3 aNormal;",
      "uniform mat4 uMvp;",
      "uniform mat3 uNormalMat;",
      "varying vec3 vNormal;",
      "void main() {",
      "  vNormal = uNormalMat * aNormal;",
      "  gl_Position = uMvp * vec4(aPos, 1.0);",
      "}",
    ].join("\\n");
    const fsSrc = [
      "precision mediump float;",
      "uniform vec3 uInk;",
      "uniform float uShadeMode;",
      "uniform float uLightIntensity;",
      "varying vec3 vNormal;",
      "void main() {",
      "  float nLen = length(vNormal);",
      "  vec3 n = (nLen > 1e-6 ? vNormal / nLen : vec3(0.0, 0.0, 1.0)) * (gl_FrontFacing ? 1.0 : -1.0);",
      "  if (uShadeMode < 0.5) {",
      "    vec3 lightDir = normalize(vec3(0.3, 0.5, 0.8));",
      "    float diff = max(dot(n, lightDir), 0.0);",
      "    vec3 col = uInk * ((1.0 - uLightIntensity) + uLightIntensity * diff);",
      "    gl_FragColor = vec4(col, 1.0);",
      "  } else if (uShadeMode < 1.5) {",
      "    vec3 col = n * 0.5 + 0.5;",
      "    if (!gl_FrontFacing) col = mix(col, vec3(0.95, 0.20, 0.25), 0.35);",
      "    gl_FragColor = vec4(col, 1.0);",
      "  } else {",
      "    gl_FragColor = vec4(uInk, 1.0);",
      "  }",
      "}",
    ].join("\\n");
    const prog = gl.createProgram();
    gl.attachShader(prog, compileShader(gl, gl.VERTEX_SHADER, vsSrc));
    gl.attachShader(prog, compileShader(gl, gl.FRAGMENT_SHADER, fsSrc));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      throw new Error(gl.getProgramInfoLog(prog) || "program link failed");
    }
    st = {
      prog,
      posLoc: gl.getAttribLocation(prog, "aPos"),
      normLoc: gl.getAttribLocation(prog, "aNormal"),
      mvpLoc: gl.getUniformLocation(prog, "uMvp"),
      normMatLoc: gl.getUniformLocation(prog, "uNormalMat"),
      inkLoc: gl.getUniformLocation(prog, "uInk"),
      shadeModeLoc: gl.getUniformLocation(prog, "uShadeMode"),
      lightIntLoc: gl.getUniformLocation(prog, "uLightIntensity"),
      vbo: gl.createBuffer(),
      wireVbo: gl.createBuffer(),
      bg: parseHexRgb(SPEC.bg),
      ink: parseHexRgb(SPEC.ink),
      lastStats: null,
    };
    GL_STATE.set(gl, st);
    return st;
  }

  function buildStripMesh(state, width, height, spec, R, rIn) {
    const segs = 72;
    const phase = spec.periodSec > 0 ? (state.tSec % spec.periodSec) / spec.periodSec : 0;
    const twist = phase * Math.PI * 2;
    const verts = new Float32Array((segs + 1) * 2 * 6);
    let o = 0;
    for (let i = 0; i <= segs; i++) {
      const a = (i / segs) * Math.PI * 2;
      const ca = Math.cos(a);
      const sa = Math.sin(a);
      const zOut = 0.05 * R * Math.sin(a * 2 + twist);
      const zIn = -0.025 * R * Math.sin(a * 2 + twist);
      const nx = ca * 0.25;
      const ny = sa * 0.25;
      const nz = 0.94;
      verts[o++] = R * ca;
      verts[o++] = R * sa;
      verts[o++] = zOut;
      verts[o++] = nx;
      verts[o++] = ny;
      verts[o++] = nz;
      verts[o++] = rIn * ca;
      verts[o++] = rIn * sa;
      verts[o++] = zIn;
      verts[o++] = -nx * 0.5;
      verts[o++] = -ny * 0.5;
      verts[o++] = nz;
    }
    return { data: verts, count: (segs + 1) * 2 };
  }

  function buildWireBuffer(meshData, vertCount) {
    const tris = Math.max(0, vertCount - 2);
    const out = new Float32Array(tris * 6 * 6);
    let o = 0;
    for (let k = 0; k < tris; k++) {
      const pairs = [
        [k, k + 1],
        [k + 1, k + 2],
        [k + 2, k],
      ];
      for (let p = 0; p < 3; p++) {
        const aBase = pairs[p][0] * 6;
        const bBase = pairs[p][1] * 6;
        for (let f = 0; f < 6; f++) out[o++] = meshData[aBase + f];
        for (let f = 0; f < 6; f++) out[o++] = meshData[bBase + f];
      }
    }
    return { data: out, count: tris * 6 };
  }

  function computeMeshStats(meshData, vertCount, objMat, drawCalls, viewName, modeName) {
    let nanVertices = 0;
    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    let hasFinite = false;
    for (let i = 0; i < vertCount; i++) {
      const base = i * 6;
      const px = meshData[base];
      const py = meshData[base + 1];
      const pz = meshData[base + 2];
      const nx = meshData[base + 3];
      const ny = meshData[base + 4];
      const nz = meshData[base + 5];
      if (!Number.isFinite(px) || !Number.isFinite(py) || !Number.isFinite(pz) ||
          !Number.isFinite(nx) || !Number.isFinite(ny) || !Number.isFinite(nz)) {
        nanVertices++;
        continue;
      }
      const wx = objMat[0] * px + objMat[4] * py + objMat[8] * pz + objMat[12];
      const wy = objMat[1] * px + objMat[5] * py + objMat[9] * pz + objMat[13];
      const wz = objMat[2] * px + objMat[6] * py + objMat[10] * pz + objMat[14];
      if (!Number.isFinite(wx) || !Number.isFinite(wy) || !Number.isFinite(wz)) {
        nanVertices++;
        continue;
      }
      hasFinite = true;
      if (wx < minX) minX = wx;
      if (wy < minY) minY = wy;
      if (wz < minZ) minZ = wz;
      if (wx > maxX) maxX = wx;
      if (wy > maxY) maxY = wy;
      if (wz > maxZ) maxZ = wz;
    }
    const rnd = (v) => Math.round(v * 10000) / 10000;
    const bounds = hasFinite
      ? {
          min: [rnd(minX), rnd(minY), rnd(minZ)],
          max: [rnd(maxX), rnd(maxY), rnd(maxZ)],
          size: [rnd(maxX - minX), rnd(maxY - minY), rnd(maxZ - minZ)],
        }
      : { min: [0, 0, 0], max: [0, 0, 0], size: [0, 0, 0] };
    return {
      renderer: "webgl",
      vertices: vertCount,
      triangles: Math.max(0, vertCount - 2),
      drawCalls,
      nanVertices,
      bounds,
      view: viewName,
      mode: modeName,
      views: VALID_VIEWS.slice(),
      modes: VALID_MODES.slice(),
    };
  }

  function renderFrame(gl, tSec, width, height, viewOpt, modeOpt) {
    const st = ensureGl(gl);
    const state = sampleState(tSec);
    const viewName = VALID_VIEWS.includes(viewOpt) ? viewOpt : "default";
    const modeName = VALID_MODES.includes(modeOpt) ? modeOpt : "shaded";
    gl.viewport(0, 0, width, height);
    gl.enable(gl.DEPTH_TEST);
    gl.depthFunc(gl.LEQUAL);
    gl.clearDepth(1.0);
    gl.clearColor(st.bg[0], st.bg[1], st.bg[2], 1.0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const fov = 28 * Math.PI / 180;
    const camZ = 6.0;
    const halfH = camZ * Math.tan(fov * 0.5);
    const aspectCanvas = width / Math.max(1, height);
    const pixelAspect = (state.w * width) / Math.max(1e-4, state.h * height);
    const minR = (8 / Math.max(1, Math.max(width, height))) * halfH;
    const R = Math.max(minR, state.h * halfH);
    const hr = state.holeRatio > 0.08 ? state.holeRatio : 0.0;
    const rIn = R * hr;
    const yaw = pixelAspect <= 1.0 ? Math.acos(Math.min(1.0, Math.max(0.05, pixelAspect))) : 0.0;
    const yawOffRad = activeParams.yawOffsetDeg * Math.PI / 180;
    const sx = pixelAspect <= 1.0 ? 1.0 : pixelAspect;
    const sc = activeParams.scale;
    const depthSc = activeParams.depthScale;
    const tx = (state.cx * 2 - 1) * halfH * aspectCanvas;
    const ty = (1 - state.cy * 2) * halfH;
    const objMat = mat4Mul(mat4RotateY(yaw + yawOffRad), mat4Scale(sx * sc, sc, sc * depthSc));
    let modelView;
    let proj;
    if (viewName === "front") {
      modelView = mat4Mul(mat4Translate(0, 0, -camZ), objMat);
      proj = mat4Ortho(-halfH * aspectCanvas, halfH * aspectCanvas, -halfH, halfH, 0.5, 24.0);
    } else if (viewName === "right") {
      modelView = mat4Mul(mat4Mul(mat4Translate(0, 0, -camZ), mat4RotateY(-Math.PI * 0.5)), objMat);
      proj = mat4Ortho(-halfH * aspectCanvas, halfH * aspectCanvas, -halfH, halfH, 0.5, 24.0);
    } else if (viewName === "top") {
      modelView = mat4Mul(mat4Mul(mat4Translate(0, 0, -camZ), mat4RotateX(Math.PI * 0.5)), objMat);
      proj = mat4Ortho(-halfH * aspectCanvas, halfH * aspectCanvas, -halfH, halfH, 0.5, 24.0);
    } else if (viewName === "iso") {
      modelView = mat4Mul(
        mat4Mul(mat4Translate(0, 0, -camZ), mat4Mul(mat4RotateX(25 * Math.PI / 180), mat4RotateY(-35 * Math.PI / 180))),
        objMat
      );
      proj = mat4Perspective(fov, aspectCanvas, 0.5, 24.0);
    } else {
      modelView = mat4Mul(mat4Translate(tx, ty, -camZ), objMat);
      proj = mat4Perspective(fov, aspectCanvas, 0.5, 24.0);
    }
    const mvp = mat4Mul(proj, modelView);
    const normalMat = mat3FromMat4Upper(modelView);
    const mesh = buildStripMesh(state, width, height, SPEC, R, rIn);
    const shadeCode = modeName === "wire" ? 2.0 : modeName === "normals" ? 1.0 : 0.0;
    gl.useProgram(st.prog);
    gl.uniformMatrix4fv(st.mvpLoc, false, mvp);
    gl.uniformMatrix3fv(st.normMatLoc, false, normalMat);
    gl.uniform3fv(st.inkLoc, st.ink);
    gl.uniform1f(st.shadeModeLoc, shadeCode);
    gl.uniform1f(st.lightIntLoc, activeParams.lightIntensity);
    if (modeName === "wire") {
      const wire = buildWireBuffer(mesh.data, mesh.count);
      gl.bindBuffer(gl.ARRAY_BUFFER, st.wireVbo);
      gl.bufferData(gl.ARRAY_BUFFER, wire.data, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(st.posLoc);
      gl.vertexAttribPointer(st.posLoc, 3, gl.FLOAT, false, 24, 0);
      gl.enableVertexAttribArray(st.normLoc);
      gl.vertexAttribPointer(st.normLoc, 3, gl.FLOAT, false, 24, 12);
      gl.drawArrays(gl.LINES, 0, wire.count);
    } else {
      gl.bindBuffer(gl.ARRAY_BUFFER, st.vbo);
      gl.bufferData(gl.ARRAY_BUFFER, mesh.data, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(st.posLoc);
      gl.vertexAttribPointer(st.posLoc, 3, gl.FLOAT, false, 24, 0);
      gl.enableVertexAttribArray(st.normLoc);
      gl.vertexAttribPointer(st.normLoc, 3, gl.FLOAT, false, 24, 12);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, mesh.count);
    }
    st.lastStats = computeMeshStats(mesh.data, mesh.count, objMat, 1, viewName, modeName);
    return state;
  }

  function mount(canvas, opts) {
    const options = opts || {};
    const glOpts = { preserveDrawingBuffer: true, antialias: true };
    const gl = canvas.getContext("webgl2", glOpts) || canvas.getContext("webgl", glOpts);
    if (!gl) {
      throw new Error("WebGL context unavailable");
    }
    const reduced = root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let paused = Boolean(reduced || options.paused);
    let currentT = 0;
    let activeView = "default";
    let activeMode = "shaded";
    let startWall = performance.now();
    let rafId = 0;

    function drawAt(tSec) {
      currentT = tSec;
      renderFrame(gl, tSec, canvas.width, canvas.height, activeView, activeMode);
      if (typeof options.onFrame === "function") options.onFrame(currentT, paused);
    }

    function tick(now) {
      if (!paused) {
        drawAt((now - startWall) / 1000);
        rafId = root.requestAnimationFrame(tick);
      }
    }

    drawAt(0);
    if (!paused) rafId = root.requestAnimationFrame(tick);

    return {
      seek(tSec) {
        paused = true;
        if (rafId) root.cancelAnimationFrame(rafId);
        drawAt(Number(tSec) || 0);
      },
      setView(view, mode) {
        const v = view || "default";
        const m = mode || "shaded";
        if (!VALID_VIEWS.includes(v) || !VALID_MODES.includes(m)) return false;
        activeView = v;
        activeMode = m;
        drawAt(currentT);
        return true;
      },
      setParams(overrides) {
        const next = setParams(overrides);
        drawAt(currentT);
        return next;
      },
      getParams() {
        return getParams();
      },
      inspect(tSec) {
        if (tSec !== undefined && tSec !== null) {
          paused = true;
          if (rafId) root.cancelAnimationFrame(rafId);
          drawAt(Number(tSec) || 0);
        } else {
          const cur = GL_STATE.get(gl);
          if (!cur || !cur.lastStats) drawAt(currentT);
        }
        const cur = GL_STATE.get(gl);
        return cur && cur.lastStats ? cur.lastStats : null;
      },
      setPaused(next) {
        paused = Boolean(next);
        if (rafId) root.cancelAnimationFrame(rafId);
        if (!paused) {
          startWall = performance.now() - currentT * 1000;
          rafId = root.requestAnimationFrame(tick);
        }
      },
      isPaused() { return paused; },
      getTime() { return currentT; },
    };
  }"""
    else:
        param_defs = """  const DEFAULT_PARAMS = { scale: 1.0, strokeWidth: 1.0 };
  const activeParams = Object.assign({}, DEFAULT_PARAMS);

  function getParams() {
    return Object.assign({}, activeParams);
  }

  function setParams(overrides) {
    if (!overrides || typeof overrides !== "object") {
      return getParams();
    }
    if (typeof overrides.scale === "number" && Number.isFinite(overrides.scale)) {
      activeParams.scale = Math.max(0.05, overrides.scale);
    }
    if (typeof overrides.strokeWidth === "number" && Number.isFinite(overrides.strokeWidth)) {
      activeParams.strokeWidth = Math.max(0.05, overrides.strokeWidth);
    }
    return getParams();
  }

"""
        if mode == "parametric":
            draw_fn = param_defs + """  function drawSubject(ctx, state, width, height, spec) {
    const t = state.tSec;
    const phase = (t % spec.periodSec) / spec.periodSec;
    const sc = activeParams.scale;
    const cx = state.cx * width;
    const cy = state.cy * height;
    const rx = Math.max(4, state.w * width * 0.5);
    const ry = Math.max(4, state.h * height * 0.5);

    ctx.save();
    ctx.translate(cx, cy);
    ctx.fillStyle = spec.ink;
    ctx.beginPath();
    ctx.ellipse(0, 0, rx * sc, ry * sc, 0, 0, Math.PI * 2);
    if (state.holeRatio > 0.08) {
      const hr = state.holeRatio;
      ctx.ellipse(0, 0, rx * sc * hr, ry * sc * hr, 0, 0, Math.PI * 2, true);
    }
    ctx.fill("evenodd");
    ctx.strokeStyle = spec.bg;
    ctx.lineWidth = Math.max(1.5, Math.min(rx * sc, ry * sc) * 0.06) * activeParams.strokeWidth;
    ctx.beginPath();
    ctx.ellipse(0, 0, rx * sc * 0.72, ry * sc * 0.72, phase * Math.PI * 2, 0.2, 2.2);
    ctx.stroke();
    ctx.restore();
  }"""
        else:
            draw_fn = param_defs + """  function drawSubject(ctx, state, width, height, spec) {
    const sc = activeParams.scale;
    const cx = state.cx * width;
    const cy = state.cy * height;
    const rx = Math.max(4, state.w * width * 0.5);
    const ry = Math.max(4, state.h * height * 0.5);

    ctx.save();
    ctx.translate(cx, cy);
    ctx.fillStyle = spec.ink;
    ctx.beginPath();
    ctx.ellipse(0, 0, rx * sc, ry * sc, 0, 0, Math.PI * 2);
    if (state.holeRatio > 0.08) {
      const hr = state.holeRatio;
      ctx.ellipse(0, 0, rx * sc * hr, ry * sc * hr, 0, 0, Math.PI * 2, true);
    }
    ctx.fill("evenodd");
    ctx.restore();
  }"""

        body_src = draw_fn + """

  function renderFrame(ctx, tSec, width, height) {
    ctx.fillStyle = SPEC.bg;
    ctx.fillRect(0, 0, width, height);
    const state = sampleState(tSec);
    drawSubject(ctx, state, width, height, SPEC);
    return state;
  }

  function mount(canvas, opts) {
    const options = opts || {};
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    const reduced = root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let paused = Boolean(reduced || options.paused);
    let currentT = 0;
    let startWall = performance.now();
    let rafId = 0;

    function drawAt(tSec) {
      currentT = tSec;
      renderFrame(ctx, tSec, canvas.width, canvas.height);
      if (typeof options.onFrame === "function") options.onFrame(currentT, paused);
    }

    function tick(now) {
      if (!paused) {
        drawAt((now - startWall) / 1000);
        rafId = root.requestAnimationFrame(tick);
      }
    }

    drawAt(0);
    if (!paused) rafId = root.requestAnimationFrame(tick);

    return {
      seek(tSec) {
        paused = true;
        if (rafId) root.cancelAnimationFrame(rafId);
        drawAt(Number(tSec) || 0);
      },
      setView(view, mode) {
        const v = view || "default";
        const m = mode || "shaded";
        return v === "default" && m === "shaded";
      },
      setParams(overrides) {
        const next = setParams(overrides);
        drawAt(currentT);
        return next;
      },
      getParams() {
        return getParams();
      },
      inspect(tSec) {
        if (tSec !== undefined && tSec !== null) {
          paused = true;
          if (rafId) root.cancelAnimationFrame(rafId);
          drawAt(Number(tSec) || 0);
        }
        return {
          renderer: "canvas2d",
          vertices: 0,
          triangles: 0,
          drawCalls: 1,
          nanVertices: 0,
          view: "default",
          mode: "shaded",
          views: ["default"],
          modes: ["shaded"],
        };
      },
      setPaused(next) {
        paused = Boolean(next);
        if (rafId) root.cancelAnimationFrame(rafId);
        if (!paused) {
          startWall = performance.now() - currentT * 1000;
          rafId = root.requestAnimationFrame(tick);
        }
      },
      isPaused() { return paused; },
      getTime() { return currentT; },
    };
  }"""

    return f"""(function (root) {{
  "use strict";

  const SPEC = {spec_json};

  function sampleState(tSec) {{
    const series = SPEC.series;
    if (!series.length) {{
      return {{ tSec: 0, cx: 0.5, cy: 0.5, w: 0.5, h: 0.5, holeRatio: 0, inkRatio: 0.2, audioRms: 0, audioOnset: 0 }};
    }}
    const dur = Math.max(1e-4, SPEC.durationSec);
    const p = SPEC.periodSec > dur
      ? (() => {{
          const mod = ((tSec % SPEC.periodSec) + SPEC.periodSec) % SPEC.periodSec;
          return mod <= dur ? mod : Math.max(0, 2 * dur - mod);
        }})()
      : (((tSec % dur) + dur) % dur);

    const exact = Math.min(series.length - 1, Math.max(0, p * SPEC.fps));
    const i0 = Math.floor(exact);
    const i1 = Math.min(series.length - 1, i0 + 1);
    const nearIdx = Math.min(series.length - 1, Math.max(0, Math.round(exact)));
    const f = exact - i0;
    const a = series[i0];
    const b = series[i1];
    const lerp = (x, y) => x + (y - x) * f;
    return {{
      tSec: p,
      cx: lerp(a[1], b[1]),
      cy: lerp(a[2], b[2]),
      w: lerp(a[3], b[3]),
      h: lerp(a[4], b[4]),
      holeRatio: lerp(a[5], b[5]),
      inkRatio: lerp(a[6], b[6]),
      audioRms: SPEC.audioRms ? SPEC.audioRms[nearIdx] : 0,
      audioOnset: SPEC.audioOnsets ? SPEC.audioOnsets[nearIdx] : 0,
    }};
  }}

{body_src}

  root.MotionSketch = {{ SPEC, DEFAULT_PARAMS, sampleState, renderFrame, setParams, getParams, mount }};
}})(typeof window !== "undefined" ? window : globalThis);
"""


def _html_source(
    name: str,
    w: int,
    h: int,
    bg: str,
    ink: str,
    fps: float,
    period_sec: float,
    mode: str = "keyframe",
) -> str:
    if mode == "scroll":
        return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{name} — motion-forge scroll sketch</title>
  <style>
    :root {{ --paper: {bg}; --ink: {ink}; }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 0;
      background: var(--paper);
      overflow-x: hidden;
    }}
    .scroll-track {{
      position: relative;
      height: 400vh;
      width: 100%;
      background: var(--paper);
    }}
    .scroll-viewport {{
      position: sticky;
      top: 0;
      width: 100vw;
      height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      background: var(--paper);
      overflow: hidden;
    }}
    canvas#stage {{
      display: block;
      width: 100vw;
      height: 100vh;
      background: var(--paper);
      border: none;
    }}
  </style>
</head>
<body>
  <div class="scroll-track">
    <div class="scroll-viewport">
      <canvas id="stage" width="{w}" height="{h}" aria-label="{name} scroll canvas"></canvas>
    </div>
  </div>
  <script src="{name}.js"></script>
  <script>
    (function () {{
      const canvas = document.getElementById("stage");
      const ctrl = window.MotionSketch.mount(canvas, {{ paused: true }});
      const spec = window.MotionSketch.SPEC;
      const maxScrollT = spec.frames > 1 ? (spec.frames - 1) / Math.max(1, spec.fps) : 0;
      function applyProgress(p) {{
        const clamped = Math.min(1, Math.max(0, Number(p) || 0));
        ctrl.seek(clamped * maxScrollT);
      }}
      window.addEventListener("scroll", () => {{
        const maxScroll = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
        const p = maxScroll > 0 ? window.scrollY / maxScroll : 0;
        applyProgress(p);
      }});
      window.onScrollProgress = (p) => applyProgress(p);
      window.film = {{
        frame(tSec) {{ ctrl.seek(tSec); }},
        setView(view, mode) {{ return ctrl.setView ? ctrl.setView(view, mode) : ((view || "default") === "default" && (mode || "shaded") === "shaded"); }},
        setParams(overrides) {{ return ctrl.setParams ? ctrl.setParams(overrides) : {{}}; }},
        getParams() {{ return ctrl.getParams ? ctrl.getParams() : {{}}; }},
        inspect(tSec) {{ return ctrl.inspect ? ctrl.inspect(tSec) : null; }},
        duration: maxScrollT || {period_sec},
        width: {w},
        height: {h},
      }};
      window.seek = (tSec) => window.film.frame(tSec);
    }})();
  </script>
</body>
</html>
"""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{name} — motion-forge sketch</title>
  <style>
    :root {{ --paper: {bg}; --ink: {ink}; --panel: #18181c; --panel-ink: #f0efed; --font-mono: ui-monospace, SFMono-Regular, Menlo, monospace; --fs-sm: 13px; --fs-md: 15px; --r-sm: 4px; }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 20px;
      background: var(--panel);
      color: var(--panel-ink);
      font-family: var(--font-mono);
      font-size: var(--fs-md);
      line-height: 1.45;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 14px;
    }}
    main {{
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 12px;
      max-width: 100%;
    }}
    .stage-frame {{
      border: 1px solid #3c3c44;
      padding: 3px;
      background: var(--paper);
      line-height: 0;
      max-width: 100%;
    }}
    canvas#stage {{
      display: block;
      width: {w}px;
      max-width: 100%;
      height: auto;
      aspect-ratio: {w} / {h};
      background: var(--paper);
      border: none;
    }}
    .hud {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
      font-size: var(--fs-sm);
    }}
    button {{
      font-family: var(--font-mono);
      font-size: var(--fs-sm);
      color: #18181c;
      background: #e5e3e1;
      border: 1px solid #8a8884;
      border-radius: var(--r-sm);
      padding: 4px 10px;
      cursor: pointer;
    }}
  </style>
</head>
<body>
  <main>
    <h1>{name}</h1>
    <div class="stage-frame">
      <canvas id="stage" width="{w}" height="{h}" aria-label="{name} motion canvas"></canvas>
    </div>
    <div class="hud" role="group" aria-label="playback controls">
      <button type="button" id="toggle-play">Pause</button>
      <button type="button" id="step-back">-1f</button>
      <button type="button" id="step-fwd">+1f</button>
      <span id="time-readout">t = 0.000s / {period_sec:.2f}s @ {fps:.0f}fps</span>
    </div>
  </main>
  <script src="{name}.js"></script>
  <script>
    (function () {{
      const canvas = document.getElementById("stage");
      const readout = document.getElementById("time-readout");
      const btnPlay = document.getElementById("toggle-play");
      let ctrl = null;
      ctrl = window.MotionSketch.mount(canvas, {{
        onFrame(t, isPaused) {{
          readout.textContent = "t = " + t.toFixed(3) + "s / {period_sec:.2f}s @ {fps:.0f}fps";
          btnPlay.textContent = isPaused ? "Play" : "Pause";
        }}
      }});
      window.film = {{
        frame(tSec) {{ ctrl.seek(tSec); }},
        setView(view, mode) {{ return ctrl.setView ? ctrl.setView(view, mode) : ((view || "default") === "default" && (mode || "shaded") === "shaded"); }},
        setParams(overrides) {{ return ctrl.setParams ? ctrl.setParams(overrides) : {{}}; }},
        getParams() {{ return ctrl.getParams ? ctrl.getParams() : {{}}; }},
        inspect(tSec) {{ return ctrl.inspect ? ctrl.inspect(tSec) : null; }},
        duration: {period_sec},
        width: {w},
        height: {h},
      }};
      window.seek = (tSec) => window.film.frame(tSec);
      btnPlay.addEventListener("click", () => ctrl.setPaused(!ctrl.isPaused()));
      document.getElementById("step-back").addEventListener("click", () => ctrl.seek(ctrl.getTime() - 1 / {fps}));
      document.getElementById("step-fwd").addEventListener("click", () => ctrl.seek(ctrl.getTime() + 1 / {fps}));
      window.addEventListener("keydown", (ev) => {{
        if (ev.code === "Space") {{ ev.preventDefault(); ctrl.setPaused(!ctrl.isPaused()); }}
        else if (ev.key === "ArrowLeft") ctrl.seek(ctrl.getTime() - 1 / {fps});
        else if (ev.key === "ArrowRight") ctrl.seek(ctrl.getTime() + 1 / {fps});
        else if (ev.key === "r" || ev.key === "R") ctrl.seek(0);
      }});
    }})();
  </script>
</body>
</html>
"""


def cmd_scaffold(args) -> int:
    stage = Path(args.stage)
    trace_path = stage / "trace.json"
    if not trace_path.exists():
        fail_usage(f"{trace_path} missing — run `extract` first")
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    out_dir = Path(args.out) if args.out else stage
    out_dir.mkdir(parents=True, exist_ok=True)

    period_sec = float(args.period_sec) if args.period_sec is not None else trace["window"]["duration_sec"]
    w, h = _capture_dims(trace["window"]["crop_wh"])
    js_path = out_dir / f"{args.name}.js"
    html_path = out_dir / f"{args.name}.html"

    js_path.write_text(_js_source(trace, args.mode, period_sec, renderer=args.renderer), encoding="utf-8")
    html_path.write_text(
        _html_source(
            args.name,
            w,
            h,
            trace["palette"]["background"],
            trace["palette"]["ink"],
            trace["window"]["fps"],
            period_sec,
            mode=args.mode,
        ),
        encoding="utf-8",
    )

    report = {
        "name": args.name,
        "mode": args.mode,
        "renderer": args.renderer,
        "period_sec": period_sec,
        "stage_wh": [w, h],
        "js": str(js_path),
        "html": str(html_path),
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"scaffold  mode={args.mode}  renderer={args.renderer}  stage={w}x{h}  period={period_sec:.2f}s")
        print(f"  wrote {js_path}")
        print(f"  wrote {html_path}")
    return 0


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


def _start_server(root: Path):
    handler = functools.partial(_QuietHandler, directory=str(root))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, port


def _resolve_serve_target(target_html_or_url: str, raise_on_error: bool = False) -> tuple[str, object | None]:
    if target_html_or_url.startswith(("http://", "https://")):
        return target_html_or_url, None
    p = Path(target_html_or_url).resolve()
    if not p.is_file():
        msg = f"no such html target: {target_html_or_url}"
        if raise_on_error:
            raise CaptureError(msg)
        fail_usage(msg)
    serve_root = p.parent
    for cand in [serve_root, *serve_root.parents]:
        if (cand / "tokens.css").exists() or (cand / "SKILL.md").exists():
            serve_root = cand
            break
    httpd, port = _start_server(serve_root)
    rel = p.relative_to(serve_root).as_posix()
    return f"http://127.0.0.1:{port}/{rel}", httpd


def resolve_params_path(target_html_or_url: str, explicit_params: str | Path | None = None) -> Path | None:
    if explicit_params is not None and str(explicit_params) != "":
        p = Path(explicit_params).resolve()
        if not p.is_file():
            fail_usage(f"no such params file: {explicit_params}")
        try:
            parsed = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            fail_usage(f"invalid JSON in params file {p}: {exc}")
        if not isinstance(parsed, dict):
            fail_usage(f"params JSON must be an object: {p}")
        return p
    if str(target_html_or_url).startswith(("http://", "https://")):
        return None
    p = Path(target_html_or_url).resolve().with_suffix(".params.json")
    if not p.is_file():
        return None
    try:
        parsed = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail_usage(f"invalid JSON in params file {p}: {exc}")
    if not isinstance(parsed, dict):
        fail_usage(f"params JSON must be an object: {p}")
    return p


def resolve_feedback_path(target: str | Path) -> Path:
    p = Path(target)
    if p.suffix.lower() == ".md":
        return p.resolve()
    return p.resolve().with_suffix(".feedback.md")


def parse_feedback_file(path: Path) -> dict:
    if not path.is_file():
        return {"file": str(path), "exists": False, "open": [], "done": []}
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    matches: list[tuple[int, bool, int | None, str]] = []
    explicit_ids: set[int] = set()
    for line_no, raw in enumerate(raw_lines, start=1):
        m = FEEDBACK_LINE_RE.match(raw)
        if not m:
            continue
        checked = m.group(1).lower() == "x"
        exp_id = int(m.group(2)) if m.group(2) is not None else None
        if exp_id is not None:
            explicit_ids.add(exp_id)
        matches.append((line_no, checked, exp_id, m.group(3).strip()))

    open_items: list[dict] = []
    done_items: list[dict] = []
    next_auto = 1
    used_ids = set(explicit_ids)
    for line_no, checked, exp_id, text in matches:
        if exp_id is not None:
            item_id = exp_id
        else:
            while next_auto in used_ids:
                next_auto += 1
            item_id = next_auto
            used_ids.add(item_id)
            next_auto += 1
        rec = {"id": item_id, "text": text, "line": line_no}
        if checked:
            done_items.append(rec)
        else:
            open_items.append(rec)
    return {"file": str(path), "exists": True, "open": open_items, "done": done_items}


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}"
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def run_capture_runner(
    target_html_or_url: str,
    rendered_dir: Path,
    fps: float,
    frames: int,
    width: int,
    height: int,
    selector: str,
    loop_end_sec: float | None,
    determinism_frame: int | None = None,
    scroll: bool = False,
    scroll_max_px: float | None = None,
    params_path: Path | None = None,
    raise_on_error: bool = False,
) -> dict:
    node = require_binary("node")
    if not CAPTURE_RUNNER.exists():
        fail_dep(f"missing capture runner: {CAPTURE_RUNNER}")

    httpd = None
    try:
        url, httpd = _resolve_serve_target(target_html_or_url, raise_on_error=raise_on_error)

        cmd = [
            node, str(CAPTURE_RUNNER),
            "--url", url,
            "--out", str(rendered_dir),
            "--fps", str(fps),
            "--frames", str(frames),
            "--width", str(width),
            "--height", str(height),
            "--selector", selector,
            "--json",
        ]
        if loop_end_sec is not None:
            cmd.extend(["--loop-end-sec", str(loop_end_sec)])
        if determinism_frame is not None:
            cmd.extend(["--determinism-frame", str(determinism_frame)])
        if scroll:
            cmd.append("--scroll")
        if scroll_max_px is not None:
            cmd.extend(["--scroll-max-px", str(scroll_max_px)])
        if params_path is not None:
            cmd.extend(["--params", str(params_path)])

        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode == 3:
            fail_dep(proc.stderr.strip() or "playwright unavailable")
        if proc.returncode != 0:
            msg = f"capture failed (exit {proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
            if raise_on_error:
                raise CaptureError(msg)
            fail_usage(msg)
        return json.loads(proc.stdout)
    finally:
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()


def make_inspect_sheet(
    captures: list[dict],
    out_dir: Path,
    sheet_path: Path,
    mesh: dict | None,
    status_label: str,
) -> None:
    n = len(captures)
    if n == 0:
        return
    sample_path = out_dir / captures[0]["file"]
    if not sample_path.is_file():
        return
    sample = Image.open(sample_path).convert("RGB")
    sw, sh = sample.size
    tile_w = 260
    tile_h = max(64, round(tile_w * sh / max(1, sw)))
    cols = 1 if n == 1 else (2 if n in (2, 4) else 3)
    rows = (n + cols - 1) // cols
    banner_h = 28
    sheet = Image.new("RGB", (cols * tile_w, rows * tile_h + banner_h), (24, 24, 28))
    draw = ImageDraw.Draw(sheet)

    for k, cap in enumerate(captures):
        cap_path = out_dir / cap["file"]
        if not cap_path.is_file():
            continue
        tile = Image.open(cap_path).convert("RGB").resize((tile_w, tile_h), Image.Resampling.BILINEAR)
        x0 = (k % cols) * tile_w
        y0 = (k // cols) * tile_h
        sheet.paste(tile, (x0, y0))
        label = f"{cap['view']} · {cap['mode']}"
        draw.rectangle([x0 + 4, y0 + 4, x0 + 148, y0 + 20], fill=(24, 24, 28))
        draw.text((x0 + 8, y0 + 6), label, fill=(240, 239, 237))

    y_ban = rows * tile_h
    draw.rectangle([0, y_ban, cols * tile_w, y_ban + banner_h], fill=(18, 18, 22))
    if isinstance(mesh, dict):
        bar = (
            f"{status_label}  {mesh.get('renderer')}  tris={mesh.get('triangles')}  "
            f"verts={mesh.get('vertices')}  draws={mesh.get('drawCalls')}  nan={mesh.get('nanVertices')}"
        )
    else:
        bar = f"{status_label}  no mesh stats"
    draw.text((8, y_ban + 7), bar, fill=(240, 239, 237))

    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    if sheet_path.suffix.lower() in (".jpg", ".jpeg"):
        sheet.save(sheet_path, quality=90)
    else:
        sheet.save(sheet_path)


def inspect_target(
    target_html_or_url: str,
    out_dir: Path,
    *,
    views: list[str],
    modes: list[str],
    t_sec: float = 0.0,
    width: int = 420,
    height: int = 420,
    selector: str = "#stage",
    max_triangles: int | None = None,
    max_draw_calls: int | None = None,
    params_path: str | Path | None = None,
    raise_on_capture_error: bool = False,
) -> dict:
    if not views or any(v not in VALID_INSPECT_VIEWS for v in views):
        fail_usage(f"--views entries must be in {','.join(VALID_INSPECT_VIEWS)}")
    if not modes or any(m not in VALID_INSPECT_MODES for m in modes):
        fail_usage(f"--mode entries must be in {','.join(VALID_INSPECT_MODES)}")

    node = require_binary("node")
    if not CAPTURE_RUNNER.exists():
        fail_dep(f"missing capture runner: {CAPTURE_RUNNER}")

    eff_params = resolve_params_path(target_html_or_url, params_path)
    out_path = Path(out_dir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    httpd = None
    try:
        url, httpd = _resolve_serve_target(target_html_or_url, raise_on_error=raise_on_capture_error)
        cmd = [
            node, str(CAPTURE_RUNNER),
            "--url", url,
            "--out", str(out_path),
            "--width", str(width),
            "--height", str(height),
            "--selector", selector,
            "--inspect",
            "--views", ",".join(views),
            "--modes", ",".join(modes),
            "--t", str(t_sec),
            "--json",
        ]
        if eff_params is not None:
            cmd.extend(["--params", str(eff_params)])
        proc = subprocess.run(cmd, capture_output=True, text=True)
    finally:
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()

    if proc.returncode == 3:
        fail_dep(proc.stderr.strip() or "playwright unavailable")

    raw: dict | None = None
    if proc.stdout.strip():
        try:
            raw = json.loads(proc.stdout)
        except json.JSONDecodeError:
            raw = None

    if proc.returncode != 0 and raw is None:
        err_msg = proc.stderr.strip() or proc.stdout.strip() or f"inspect capture failed (exit {proc.returncode})"
        if raise_on_capture_error:
            raise CaptureError(err_msg)
        if proc.returncode == 2:
            fail_usage(err_msg)
        rep = {
            "ok": False,
            "pass": False,
            "target": target_html_or_url,
            "t_sec": t_sec,
            "views": list(views),
            "modes": list(modes),
            "params_applied": False,
            "params_file": str(eff_params) if eff_params else None,
            "sheet": None,
            "captures": [],
            "mesh": None,
            "budgets": {
                "max_triangles": max_triangles,
                "max_draw_calls": max_draw_calls,
            },
            "failed_checks": [err_msg],
            "page_errors": [],
            "console_errors": [],
        }
        _write_text_atomic(out_path / "inspect.json", json.dumps(rep, indent=2) + "\n")
        return rep

    raw = raw or {}
    captures = list(raw.get("captures") or [])
    mesh = raw.get("mesh")
    page_errors = list(raw.get("page_errors") or [])
    console_errors = list(raw.get("console_errors") or [])

    failed_checks: list[str] = []
    for err in page_errors:
        failed_checks.append(f"pageerror: {err}")
    for err in console_errors:
        failed_checks.append(f"console.error: {err}")

    if isinstance(mesh, dict):
        nan_v = int(mesh.get("nanVertices") or 0)
        tris = int(mesh.get("triangles") or 0)
        draws = int(mesh.get("drawCalls") or 0)
        rnd_name = str(mesh.get("renderer") or "")
        if nan_v > 0:
            failed_checks.append(f"nanVertices {nan_v} > 0")
        if rnd_name == "webgl" and tris <= 0:
            failed_checks.append(f"triangles {tris} <= 0")
        if max_triangles is not None and tris > max_triangles:
            failed_checks.append(f"triangles {tris} > {max_triangles}")
        if max_draw_calls is not None and draws > max_draw_calls:
            failed_checks.append(f"drawCalls {draws} > {max_draw_calls}")
        bounds = mesh.get("bounds")
        if isinstance(bounds, dict):
            bounds_finite = True
            for bkey in ("min", "max", "size"):
                vals = bounds.get(bkey)
                if not isinstance(vals, list) or len(vals) != 3 or any(
                    not isinstance(v, (int, float)) or not math.isfinite(float(v)) for v in vals
                ):
                    failed_checks.append(f"non-finite bounds.{bkey}")
                    bounds_finite = False
                    break
            if bounds_finite and rnd_name == "webgl" and all(float(v) <= 0.0 for v in bounds["size"]):
                failed_checks.append("degenerate zero-size bounds")
    elif max_triangles is not None or max_draw_calls is not None:
        failed_checks.append("page does not expose window.film.inspect()")

    ok = len(failed_checks) == 0
    sheet_path = out_path / "inspect_sheet.jpg"
    make_inspect_sheet(captures, out_path, sheet_path, mesh if isinstance(mesh, dict) else None, "PASS" if ok else "FAIL")

    report = {
        "ok": ok,
        "pass": ok,
        "target": target_html_or_url,
        "t_sec": t_sec,
        "views": list(views),
        "modes": list(modes),
        "params_applied": bool(raw.get("params_applied")),
        "params_file": str(eff_params) if eff_params else None,
        "sheet": str(sheet_path.resolve()) if sheet_path.is_file() else None,
        "captures": captures,
        "mesh": mesh,
        "budgets": {
            "max_triangles": max_triangles,
            "max_draw_calls": max_draw_calls,
        },
        "failed_checks": failed_checks,
        "page_errors": page_errors,
        "console_errors": console_errors,
    }
    _write_text_atomic(out_path / "inspect.json", json.dumps(report, indent=2) + "\n")
    return report


def cmd_inspect(args) -> int:
    views = [v.strip() for v in args.views.split(",") if v.strip()]
    modes = [m.strip() for m in args.mode.split(",") if m.strip()]
    report = inspect_target(
        args.target,
        Path(args.out),
        views=views,
        modes=modes,
        t_sec=args.t,
        width=args.width,
        height=args.height,
        selector=args.selector,
        max_triangles=args.max_triangles,
        max_draw_calls=args.max_draw_calls,
        params_path=args.params,
        raise_on_capture_error=False,
    )
    ok = bool(report["pass"])
    if args.json:
        print(json.dumps(report, indent=2))
        return 0 if ok else 1

    mesh = report.get("mesh") or {}
    print(
        f"inspect  {len(report['captures'])} capture(s)  t={args.t:.2f}s  "
        f"renderer={mesh.get('renderer')}  tris={mesh.get('triangles')}  "
        f"draws={mesh.get('drawCalls')}  nan={mesh.get('nanVertices')}"
    )
    if report.get("sheet"):
        print(f"  sheet {report['sheet']}")
    for chk in report.get("failed_checks") or []:
        print(f"  fail: {chk}")
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


def cmd_feedback(args) -> int:
    if args.add is not None and args.done is not None:
        fail_usage("pass either --add or --done, not both")
    fb_path = resolve_feedback_path(args.target)

    if args.add is not None:
        clean_text = " ".join(args.add.split())
        if not clean_text:
            fail_usage("--add requires non-empty feedback text")
        parsed = parse_feedback_file(fb_path)
        all_ids = [item["id"] for item in parsed["open"] + parsed["done"]]
        next_id = max(all_ids, default=0) + 1
        line = f"- [ ] {chr(35)}{next_id} {clean_text}\n"
        if fb_path.is_file():
            existing = fb_path.read_text(encoding="utf-8", errors="replace")
            if existing and not existing.endswith("\n"):
                existing += "\n"
            _write_text_atomic(fb_path, existing + line)
        else:
            header = f"{chr(35)} Feedback ({fb_path.stem})\n\n"
            _write_text_atomic(fb_path, header + line)
        out = {"action": "added", "id": next_id, "text": clean_text, "file": str(fb_path)}
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            print(f"added {chr(35)}{next_id} -> {fb_path}")
        return 0

    if args.done is not None:
        if not fb_path.is_file():
            fail_usage(f"feedback file does not exist: {fb_path}")
        parsed = parse_feedback_file(fb_path)
        match = next((it for it in parsed["open"] if it["id"] == args.done), None)
        if match is None:
            closed = next((it for it in parsed["done"] if it["id"] == args.done), None)
            if closed is not None:
                fail_usage(f"feedback {chr(35)}{args.done} is already closed in {fb_path}")
            fail_usage(f"feedback {chr(35)}{args.done} not found in {fb_path}")
        lines = fb_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        idx = match["line"] - 1
        lines[idx] = re.sub(r"^(\s*-\s*)\[\s\]", r"\1[x]", lines[idx], count=1)
        _write_text_atomic(fb_path, "".join(lines))
        out = {"action": "closed", "id": args.done, "text": match["text"], "file": str(fb_path)}
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            print(f"closed {chr(35)}{args.done} in {fb_path}")
        return 0

    parsed = parse_feedback_file(fb_path)
    if args.json:
        print(json.dumps(parsed, indent=2))
        return 0
    if not parsed["open"] and not (args.all and parsed["done"]):
        print(f"feedback  {fb_path}  (no open items)")
        return 0
    for item in parsed["open"]:
        print(f"[ ] {chr(35)}{item['id']} {item['text']}")
    if args.all:
        for item in parsed["done"]:
            print(f"[x] {chr(35)}{item['id']} {item['text']}")
    return 0


def cmd_capture(args) -> int:
    frames = args.frames
    if frames is None:
        if args.duration is None:
            fail_usage("pass --frames N or --duration S")
        frames = max(1, int(round(args.duration * args.fps)))
    out_dir = Path(args.out)
    rendered_dir = out_dir / "rendered"
    det_frame = default_determinism_frame(frames) if args.check_determinism else None
    selector = args.selector or ("page" if args.scroll else "#stage")
    eff_params = resolve_params_path(args.target, args.params)
    report = run_capture_runner(
        args.target,
        rendered_dir,
        args.fps,
        frames,
        args.width,
        args.height,
        selector,
        args.loop_end_sec,
        det_frame,
        scroll=args.scroll,
        scroll_max_px=args.scroll_max_px,
        params_path=eff_params,
    )

    if args.mp4:
        ffmpeg = require_binary("ffmpeg")
        mp4_path = Path(args.mp4)
        mp4_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            ffmpeg, "-v", "error", "-y",
            "-framerate", str(args.fps),
            "-i", str(rendered_dir / "f_%05d.png"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
            str(mp4_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            fail_usage(f"ffmpeg mp4 encode failed: {proc.stderr.strip()}")
        report["mp4"] = str(mp4_path)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"capture  {frames} frames @ {args.fps:.2f} fps -> {rendered_dir}")
        if args.mp4:
            print(f"  encoded {args.mp4}")
    return 0


def compute_visual_score(metrics: dict, thresholds: dict) -> tuple[float, list[str]]:
    failed: list[str] = []
    iou = float(metrics.get("silhouette_iou") or 0.0)
    min_iou = float(thresholds.get("min_iou") or 0.55)
    if iou < min_iou:
        failed.append(f"silhouette_iou {iou:.4f} < {min_iou}")

    aspect_mae = float(metrics.get("aspect_mae") or 0.0)
    max_aspect = float(thresholds.get("max_aspect_mae") or 0.08)
    if aspect_mae > max_aspect:
        failed.append(f"aspect_mae {aspect_mae:.4f} > {max_aspect}")
    s_aspect = max(0.0, 1.0 - aspect_mae / max(1e-6, 4.0 * max_aspect))

    center_err = float(metrics.get("center_err") or 0.0)
    max_center = float(thresholds.get("max_center_err") or 0.08)
    if center_err > max_center:
        failed.append(f"center_err {center_err:.4f} > {max_center}")
    s_center = max(0.0, 1.0 - center_err / max(1e-6, 4.0 * max_center))

    pal_err = int(metrics.get("palette_err") or 0)
    max_pal = int(thresholds.get("max_palette_err") or 45)
    if pal_err > max_pal:
        failed.append(f"palette_err {pal_err} > {max_pal}")
    s_pal = max(0.0, 1.0 - pal_err / 255.0)

    weighted: list[tuple[float, float]] = [
        (iou, 0.35),
        (s_aspect, 0.15),
        (s_center, 0.15),
        (s_pal, 0.10),
    ]

    pixel_mae = metrics.get("pixel_mae")
    max_pix = thresholds.get("max_pixel_mae")
    if pixel_mae is not None and max_pix is not None:
        if pixel_mae > max_pix:
            failed.append(f"pixel_mae {pixel_mae:.4f} > {max_pix}")
        s_pix = max(0.0, 1.0 - float(pixel_mae) / max(1e-6, 2.0 * float(max_pix)))
        weighted.append((s_pix, 0.10))

    vel_mae = metrics.get("velocity_mae")
    max_vel = thresholds.get("max_velocity_mae")
    if vel_mae is not None and max_vel is not None:
        if vel_mae > max_vel:
            failed.append(f"velocity_mae {vel_mae:.4f} > {max_vel}")
        s_vel = max(0.0, 1.0 - float(vel_mae) / max(1e-6, 2.0 * float(max_vel)))
        weighted.append((s_vel, 0.10))

    audio_lift = metrics.get("audio_onset_lift")
    min_lift = thresholds.get("min_audio_onset_lift")
    if audio_lift is not None and min_lift is not None:
        if audio_lift < min_lift:
            failed.append(f"audio_onset_lift {audio_lift:.4f} < {min_lift}")
        s_aud = min(1.0, float(audio_lift) / max(1e-6, float(min_lift)))
        weighted.append((s_aud, 0.075))

    loop_seam = metrics.get("loop_seam_mae")
    max_seam = thresholds.get("max_loop_seam")
    if loop_seam is not None and max_seam is not None:
        if loop_seam > max_seam:
            failed.append(f"loop_seam_mae {loop_seam:.4f} > {max_seam}")
        s_seam = max(0.0, 1.0 - float(loop_seam) / max(1e-6, 4.0 * float(max_seam)))
        weighted.append((s_seam, 0.075))

    det_mae = metrics.get("determinism_mae")
    max_det = thresholds.get("max_determinism_mae")
    if det_mae is not None and max_det is not None:
        if det_mae > max_det:
            failed.append(f"determinism_mae {det_mae:.5f} > {max_det}")
        s_det = max(0.0, 1.0 - float(det_mae) / max(1e-6, 10.0 * float(max_det)))
        weighted.append((s_det, 0.075))

    w_sum = sum(w for _, w in weighted)
    score = round(sum(val * w for val, w in weighted) / w_sum, 4) if w_sum > 0 else 0.0
    return score, failed


def evaluate_stage(
    stage: Path,
    *,
    html: str | None = None,
    rendered: str | None = None,
    fps: float | None = None,
    selector: str | None = None,
    scroll: bool = False,
    scroll_max_px: float | None = None,
    max_aspect_mae: float = 0.08,
    max_center_err: float = 0.08,
    max_palette_err: int = 45,
    min_iou: float = 0.55,
    max_pixel_mae: float = 0.25,
    require_pixels: bool = False,
    max_velocity_mae: float = DEFAULT_MAX_VELOCITY_MAE,
    check_audio_sync: bool = False,
    min_audio_onset_lift: float = DEFAULT_MIN_AUDIO_ONSET_LIFT,
    audio_lag_frames: int = DEFAULT_AUDIO_LAG_FRAMES,
    holdout_indices: set[int] | list[int] | None = None,
    params_path: str | Path | None = None,
    check_loop: bool = False,
    max_loop_seam: float = 0.03,
    check_determinism: bool = False,
    no_check_determinism: bool = False,
    max_determinism_mae: float = DEFAULT_MAX_DETERMINISM_MAE,
    period_sec: float | None = None,
    mutate: str | None = None,
    sheet: str | None = None,
    raise_on_capture_error: bool = False,
) -> dict:
    trace_path = stage / "trace.json"
    if not trace_path.exists():
        fail_usage(f"{trace_path} missing — run `extract` first")
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    series = trace.get("series") or []
    if not series:
        fail_usage("trace.json has empty series")

    if not html and not rendered:
        fail_usage("pass --html <page.html> or --rendered <dir/>")
    if check_determinism and no_check_determinism:
        fail_usage("cannot pass both --check-determinism and --no-check-determinism")
    if mutate == "seam" and not check_loop:
        fail_usage("--mutate seam requires --check-loop")
    if mutate == "determinism" and no_check_determinism:
        fail_usage("--mutate determinism conflicts with --no-check-determinism")
    if mutate == "audio-sync" and not check_audio_sync:
        fail_usage("--mutate audio-sync requires --check-audio-sync")

    audio_meta = trace.get("audio") or {}
    audio_onsets = [int(f) for f in (audio_meta.get("onset_frames") or [])]
    if check_audio_sync and (not audio_meta.get("present") or not audio_onsets):
        fail_usage("--check-audio-sync requires trace.json with extracted audio onsets")

    fps_val = float(fps) if fps is not None else float(trace["window"]["fps"])
    n = len(series)
    crop_wh = tuple(trace["window"]["crop_wh"])
    params = trace.get("params") or {}
    bg_tol = int(params.get("bg_tol", DEFAULT_BG_TOL))
    close_px = int(params.get("close_px", DEFAULT_CLOSE_PX))
    work_w = int(params.get("work_width", DEFAULT_WORK_WIDTH))
    work_h = max(16, round(work_w * crop_wh[1] / crop_wh[0]))
    period_val = float(period_sec) if period_sec is not None else float(trace["window"]["duration_sec"])
    eff_selector = selector or ("page" if scroll else "#stage")

    eff_params = resolve_params_path(html, params_path) if html else None

    with tempfile.TemporaryDirectory() as tmp:
        if html:
            rend_dir = Path(tmp) / "rendered"
            cap_w, cap_h = _capture_dims(list(crop_wh))
            det_frame_req = None if no_check_determinism else default_determinism_frame(n)
            run_capture_runner(
                html,
                rend_dir,
                fps_val,
                n,
                cap_w,
                cap_h,
                eff_selector,
                period_val if check_loop else None,
                det_frame_req,
                scroll=scroll,
                scroll_max_px=scroll_max_px,
                params_path=eff_params,
                raise_on_error=raise_on_capture_error,
            )
        else:
            rend_dir = Path(rendered)

        rend_files = sorted(rend_dir.glob("f_[0-9]*.png"))
        if len(rend_files) < n:
            fail_usage(f"rendered dir has {len(rend_files)} frames, trace expects {n}")
        rend_files = rend_files[:n]
        rend_ims = [Image.open(p).convert("RGB") for p in rend_files]
        orig_rend_ims = list(rend_ims)

        det_probe_im = None
        det_frame = None
        if not no_check_determinism:
            det_path = rend_dir / "f_det_probe.png"
            det_meta_path = rend_dir / "f_det_probe.json"
            if det_path.exists():
                det_probe_im = Image.open(det_path).convert("RGB")
                if det_meta_path.exists():
                    det_frame = int(json.loads(det_meta_path.read_text(encoding="utf-8")).get("frame", default_determinism_frame(n)))
                else:
                    det_frame = default_determinism_frame(n)
                if not (1 <= det_frame <= n):
                    fail_usage(f"f_det_probe.json frame {det_frame} outside 1..{n}")
            elif check_determinism or mutate == "determinism":
                fail_usage("f_det_probe.png missing — pass --html or re-run capture with --check-determinism")

        loop_end_im = None
        if check_loop:
            le_path = rend_dir / "f_loop_end.png"
            loop_end_im = Image.open(le_path).convert("RGB") if le_path.exists() else rend_ims[-1]

        if mutate == "phase":
            shift = max(1, n // 4)
            rend_ims = rend_ims[shift:] + rend_ims[:shift]
        elif mutate == "palette":
            rend_ims = [ImageChops.invert(im) for im in rend_ims]
        elif mutate == "seam" and loop_end_im is not None:
            mutated = loop_end_im.copy()
            lw, lh = mutated.size
            top = ImageChops.invert(mutated.crop((0, 0, lw, max(1, lh // 2))))
            mutated.paste(top, (0, 0))
            loop_end_im = mutated
        elif mutate == "determinism" and det_probe_im is not None:
            mutated = det_probe_im.copy()
            lw, lh = mutated.size
            top = ImageChops.invert(mutated.crop((0, 0, lw, max(1, lh // 2))))
            mutated.paste(top, (0, 0))
            det_probe_im = mutated
        elif mutate == "velocity" and n >= 4:
            mid = n // 2
            rend_ims = [rend_ims[0]] * mid + [rend_ims[-1]] * (n - mid)
        elif mutate == "audio-sync":
            gaps = [audio_onsets[k] - audio_onsets[k - 1] for k in range(1, len(audio_onsets))]
            half_gap = (sorted(gaps)[len(gaps) // 2] // 2) if gaps else max(3, n // 4)
            shift = min(max(audio_lag_frames + 2, half_gap), max(1, n - 1))
            rend_ims = rend_ims[shift:] + rend_ims[:shift]

        ref_frames_dir = stage / "frames"
        ref_files = sorted(ref_frames_dir.glob("f_*.png")) if ref_frames_dir.is_dir() else []
        has_raw_ref = len(ref_files) >= n

        ref_ims: list[Image.Image] = []
        ref_masks: list[bytearray] = []
        if has_raw_ref:
            for idx in range(n):
                rim = Image.open(ref_files[idx]).convert("RGB")
                rm = measure_image(rim, crop_wh, bg_tol, close_px, work_w)
                ref_ims.append(rm["work"])
                ref_masks.append(rm["clean_mask"])
        else:
            for entry in series:
                smask = synthetic_mask_from_entry(entry, crop_wh, (work_w, work_h))
                ref_masks.append(smask)
                sim = Image.new("RGB", (work_w, work_h), tuple(trace["palette"]["background_rgb"]))
                sp = sim.load()
                ink_rgb = tuple(trace["palette"]["ink_rgb"])
                for py in range(work_h):
                    base = py * work_w
                    for px_i in range(work_w):
                        if smask[base + px_i]:
                            sp[px_i, py] = ink_rgb
                ref_ims.append(sim)

        rend_measures = [measure_image(im, im.size, bg_tol, close_px, work_w) for im in rend_ims]
        aspect_errs = [abs(rm["aspect"] - ref["aspect"]) for rm, ref in zip(rend_measures, series)]
        center_errs = [
            math.hypot(rm["cx_norm"] - ref["cx_norm"], rm["cy_norm"] - ref["cy_norm"])
            for rm, ref in zip(rend_measures, series)
        ]
        ious = [mask_iou(rm["clean_mask"], rmask) for rm, rmask in zip(rend_measures, ref_masks)]
        pixel_maes = [image_mae(rm["work"], rim) for rm, rim in zip(rend_measures, ref_ims)] if has_raw_ref else []

        ho_set = sorted({int(i) for i in (holdout_indices or []) if 0 <= int(i) < n})
        ho_lookup = set(ho_set)
        vis_idx = [i for i in range(n) if i not in ho_lookup]
        if not ho_set or len(vis_idx) < 2:
            ho_set = []
            vis_idx = list(range(n))

        rend_pal = aggregate_palette([rend_measures[i]["work"] for i in vis_idx], [rend_measures[i]["bg_rgb"] for i in vis_idx], bg_tol)
        ref_bg = tuple(trace["palette"]["background_rgb"])
        ref_ink = tuple(trace["palette"]["ink_rgb"])
        pal_err = max(l_inf(tuple(rend_pal["background_rgb"]), ref_bg), l_inf(tuple(rend_pal["ink_rgb"]), ref_ink))

        aspect_mae = round(sum(aspect_errs[i] for i in vis_idx) / len(vis_idx), 4)
        center_err = round(sum(center_errs[i] for i in vis_idx) / len(vis_idx), 4)
        mean_iou = round(sum(ious[i] for i in vis_idx) / len(vis_idx), 4)
        pixel_mae = round(sum(pixel_maes[i] for i in vis_idx) / len(vis_idx), 4) if pixel_maes else None

        rend_deltas = [0.0] + [
            image_mae(rend_measures[i - 1]["work"], rend_measures[i]["work"])
            for i in range(1, n)
        ]
        velocity_mae = None
        if n >= 4:
            ref_deltas = [float(s.get("delta_mae") or 0.0) for s in series[1:]]
            ref_vel = compute_velocity_profile(ref_deltas, bins=8, noise_floor=0.001)
            rend_vel = compute_velocity_profile(rend_deltas[1:], bins=8, noise_floor=0.001)
            velocity_mae = round(sum(abs(a - b) for a, b in zip(ref_vel, rend_vel)) / len(ref_vel), 4)

        audio_onset_lift = compute_audio_onset_lift(rend_deltas, audio_onsets, lag_frames=audio_lag_frames) if check_audio_sync else None

        holdout_report = None
        if ho_set:
            ho_aspect_mae = round(sum(aspect_errs[i] for i in ho_set) / len(ho_set), 4)
            ho_center_err = round(sum(center_errs[i] for i in ho_set) / len(ho_set), 4)
            ho_iou = round(sum(ious[i] for i in ho_set) / len(ho_set), 4)
            ho_pixel_mae = round(sum(pixel_maes[i] for i in ho_set) / len(ho_set), 4) if pixel_maes else None
            ho_failed: list[str] = []
            if ho_iou < min_iou:
                ho_failed.append(f"silhouette_iou {ho_iou:.4f} < {min_iou}")
            if ho_aspect_mae > max_aspect_mae:
                ho_failed.append(f"aspect_mae {ho_aspect_mae:.4f} > {max_aspect_mae}")
            if ho_center_err > max_center_err:
                ho_failed.append(f"center_err {ho_center_err:.4f} > {max_center_err}")
            if ho_pixel_mae is not None and ho_pixel_mae > max_pixel_mae:
                ho_failed.append(f"pixel_mae {ho_pixel_mae:.4f} > {max_pixel_mae}")
            holdout_report = {
                "count": len(ho_set),
                "pass": len(ho_failed) == 0,
                "failed_checks": ho_failed,
                "metrics": {
                    "silhouette_iou": ho_iou,
                    "aspect_mae": ho_aspect_mae,
                    "center_err": ho_center_err,
                    "pixel_mae": ho_pixel_mae,
                },
            }

        loop_seam_mae = None
        if check_loop and loop_end_im is not None:
            loop_end_work = loop_end_im.resize((work_w, work_h), Image.Resampling.BILINEAR)
            loop_seam_mae = round(image_mae(rend_measures[0]["work"], loop_end_work), 4)

        determinism_mae = None
        if det_probe_im is not None and det_frame is not None:
            determinism_mae = round(image_mae(orig_rend_ims[det_frame - 1], det_probe_im), 5)

        if sheet:
            make_diff_sheet(
                [ref_ims[i] for i in vis_idx],
                [rend_measures[i]["work"] for i in vis_idx],
                [ref_masks[i] for i in vis_idx],
                (work_w, work_h),
                [rend_measures[i]["clean_mask"] for i in vis_idx],
                [rend_measures[i]["work_wh"] for i in vis_idx],
                [ious[i] for i in vis_idx],
                fps_val,
                Path(sheet),
                orig_indices=vis_idx,
            )

    metrics = {
        "aspect_mae": aspect_mae,
        "center_err": center_err,
        "palette_err": pal_err,
        "silhouette_iou": mean_iou,
        "pixel_mae": pixel_mae,
        "velocity_mae": velocity_mae,
        "audio_onset_lift": audio_onset_lift,
        "loop_seam_mae": loop_seam_mae,
        "determinism_mae": determinism_mae,
        "determinism_frame": det_frame,
    }
    thresholds = {
        "max_aspect_mae": max_aspect_mae,
        "max_center_err": max_center_err,
        "max_palette_err": max_palette_err,
        "min_iou": min_iou,
        "max_pixel_mae": max_pixel_mae,
        "max_velocity_mae": max_velocity_mae if velocity_mae is not None else None,
        "min_audio_onset_lift": min_audio_onset_lift if audio_onset_lift is not None else None,
        "max_loop_seam": max_loop_seam if check_loop else None,
        "max_determinism_mae": max_determinism_mae if determinism_mae is not None else None,
    }
    score, failed_checks = compute_visual_score(metrics, thresholds)
    if require_pixels and not has_raw_ref:
        failed_checks.append("pixel_mae unavailable: stage has no raw reference frames (trace-synthetic) but --require-pixels set")
    if holdout_report is not None and not holdout_report["pass"]:
        failed_checks.append(f"holdout: FAIL ({len(ho_set)} held-out frame(s) below threshold)")
    ok = len(failed_checks) == 0

    return {
        "stage": str(stage.name),
        "frames": n,
        "source_mode": "raw-frames" if has_raw_ref else "trace-synthetic",
        "scroll": scroll,
        "mutated": mutate,
        "pass": ok,
        "score": score,
        "failed_checks": failed_checks,
        "metrics": metrics,
        "thresholds": thresholds,
        "holdout": holdout_report,
        "params_file": str(eff_params) if eff_params else None,
        "rendered_palette": {"background": rend_pal["background"], "ink": rend_pal["ink"]},
    }


def cmd_verify(args) -> int:
    report = evaluate_stage(
        Path(args.stage),
        html=args.html,
        rendered=args.rendered,
        fps=args.fps,
        selector=args.selector,
        scroll=args.scroll,
        scroll_max_px=args.scroll_max_px,
        max_aspect_mae=args.max_aspect_mae,
        max_center_err=args.max_center_err,
        max_palette_err=args.max_palette_err,
        min_iou=args.min_iou,
        max_pixel_mae=args.max_pixel_mae,
        require_pixels=args.require_pixels,
        max_velocity_mae=args.max_velocity_mae,
        check_audio_sync=args.check_audio_sync,
        min_audio_onset_lift=args.min_audio_onset_lift,
        audio_lag_frames=args.audio_lag_frames,
        params_path=args.params,
        check_loop=args.check_loop,
        max_loop_seam=args.max_loop_seam,
        check_determinism=args.check_determinism,
        no_check_determinism=args.no_check_determinism,
        max_determinism_mae=args.max_determinism_mae,
        period_sec=args.period_sec,
        mutate=args.mutate,
        sheet=args.sheet,
    )
    ok = report["pass"]

    if args.json:
        print(json.dumps(report, indent=2))
        return 0 if ok else 1

    print(f"verify  {report['stage']}  {report['frames']} frames  mode={report['source_mode']}  score={report['score']:.4f}")
    if args.mutate:
        print(f"  mutated={args.mutate} — control must FAIL")
    m = report["metrics"]
    print(
        f"  aspect_mae={m['aspect_mae']:.4f} (<= {args.max_aspect_mae})  "
        f"center_err={m['center_err']:.4f} (<= {args.max_center_err})  "
        f"palette_err={m['palette_err']} (<= {args.max_palette_err})"
    )
    pix_note = f"  pixel_mae={m['pixel_mae']:.4f} (<= {args.max_pixel_mae})" if m["pixel_mae"] is not None else ""
    vel_note = f"  velocity_mae={m['velocity_mae']:.4f} (<= {args.max_velocity_mae})" if m["velocity_mae"] is not None else ""
    aud_note = f"  audio_onset_lift={m['audio_onset_lift']:.4f} (>= {args.min_audio_onset_lift})" if m["audio_onset_lift"] is not None else ""
    seam_note = f"  loop_seam_mae={m['loop_seam_mae']:.4f} (<= {args.max_loop_seam})" if m["loop_seam_mae"] is not None else ""
    det_note = f"  determinism_mae={m['determinism_mae']:.5f} (<= {args.max_determinism_mae})" if m["determinism_mae"] is not None else ""
    print(f"  silhouette_iou={m['silhouette_iou']:.4f} (>= {args.min_iou}){pix_note}{vel_note}{aud_note}{seam_note}{det_note}")
    print(("PASS" if ok else "FAIL") + f"  {report['stage']}")
    return 0 if ok else 1


def cmd_loop(args) -> int:
    import motion_loop

    return motion_loop.run_loop(args, sys.modules[__name__])


def _add_eval_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--fps", type=float, default=None)
    parser.add_argument("--selector", default=None)
    parser.add_argument("--scroll", action="store_true", help="verify via browser scroll choreography")
    parser.add_argument("--scroll-max-px", type=float, default=None)
    parser.add_argument("--max-aspect-mae", type=float, default=0.08)
    parser.add_argument("--max-center-err", type=float, default=0.08)
    parser.add_argument("--max-palette-err", type=int, default=45)
    parser.add_argument("--min-iou", type=float, default=0.55)
    parser.add_argument("--max-pixel-mae", type=float, default=0.25)
    parser.add_argument("--require-pixels", action="store_true", help="fail when the stage has no raw reference frames (pixel_mae would be null in trace-synthetic mode)")
    parser.add_argument("--max-velocity-mae", type=float, default=DEFAULT_MAX_VELOCITY_MAE)
    parser.add_argument("--check-audio-sync", action="store_true", help="verify motion peaks coincide with extracted audio onsets")
    parser.add_argument("--min-audio-onset-lift", type=float, default=DEFAULT_MIN_AUDIO_ONSET_LIFT)
    parser.add_argument("--audio-lag-frames", type=int, default=DEFAULT_AUDIO_LAG_FRAMES)
    parser.add_argument("--check-loop", action="store_true", help="verify f_00001 vs f_loop_end seam")
    parser.add_argument("--max-loop-seam", type=float, default=0.03)
    parser.add_argument("--no-check-determinism", action="store_true", help="skip out-of-order frame(t) determinism check")
    parser.add_argument("--max-determinism-mae", type=float, default=DEFAULT_MAX_DETERMINISM_MAE)
    parser.add_argument("--params", default=None, help="optional JSON parameter overrides (.params.json auto-detected)")
    parser.add_argument("--period-sec", type=float, default=None)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="motion-forge",
        description=__doc__.splitlines()[0],
        epilog="Exit codes: 0 pass, 1 fail, 2 usage error, 3 runtime/dependency unavailable.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    pe = sub.add_parser("extract", help="extract native frames & measure continuous motion trace")
    pe.add_argument("video", help="source video file (.mp4/.mkv/etc.)")
    pe.add_argument("--from", dest="from_", type=float, required=True, help="window start in seconds")
    pe.add_argument("--to", type=float, required=True, help="window end in seconds")
    pe.add_argument("--rect", help="optional crop rect x,y,w,h")
    pe.add_argument("--fps", type=float, default=None, help="override frame sampling rate")
    pe.add_argument("--audio", default=None, help="optional separate audio track (.opus/.m4a/.wav) for envelope extraction")
    pe.add_argument("--bg-tol", type=int, default=DEFAULT_BG_TOL, help="L_inf background tolerance")
    pe.add_argument("--close-px", type=int, default=DEFAULT_CLOSE_PX, help="morphological close kernel size")
    pe.add_argument("--work-width", type=int, default=DEFAULT_WORK_WIDTH, help="working mask width")
    pe.add_argument("-o", "--out", required=True, help="output stage directory")
    pe.add_argument("--json", action="store_true", help="emit trace JSON to stdout")
    pe.set_defaults(func=cmd_extract)

    ps = sub.add_parser("scaffold", help="generate zero-dependency JS + window.seek(t) HTML")
    ps.add_argument("stage", help="stage directory holding trace.json")
    ps.add_argument("--name", default="motion", help="output basename for .js and .html")
    ps.add_argument("--mode", choices=("keyframe", "parametric", "scroll"), default="keyframe")
    ps.add_argument("--renderer", choices=("canvas2d", "webgl"), default="canvas2d")
    ps.add_argument("--period-sec", type=float, default=None, help="full loop period in seconds")
    ps.add_argument("-o", "--out", default=None, help="output directory (default: stage)")
    ps.add_argument("--json", action="store_true", help="emit JSON report to stdout")
    ps.set_defaults(func=cmd_scaffold)

    pc = sub.add_parser("capture", help="capture deterministic frames from HTML exposing window.seek(t)")
    pc.add_argument("target", help="HTML path or http(s) URL")
    pc.add_argument("-o", "--out", required=True, help="output directory")
    pc.add_argument("--fps", type=float, default=30.0)
    pc.add_argument("--frames", type=int, default=None)
    pc.add_argument("--duration", type=float, default=None)
    pc.add_argument("--width", type=int, default=420)
    pc.add_argument("--height", type=int, default=420)
    pc.add_argument("--selector", default=None)
    pc.add_argument("--scroll", action="store_true", help="capture via browser scroll choreography")
    pc.add_argument("--scroll-max-px", type=float, default=None)
    pc.add_argument("--loop-end-sec", type=float, default=None)
    pc.add_argument("--check-determinism", action="store_true", help="also re-capture mid frame out of order as f_det_probe.png")
    pc.add_argument("--params", default=None, help="optional JSON parameter overrides (.params.json auto-detected)")
    pc.add_argument("--mp4", default=None, help="optional output MP4 path")
    pc.add_argument("--json", action="store_true", help="emit JSON report to stdout")
    pc.set_defaults(func=cmd_capture)

    pi = sub.add_parser("inspect", help="render multi-view/mode diagnostic PNGs and check 3D mesh budgets")
    pi.add_argument("target", help="HTML path or http(s) URL")
    pi.add_argument("-o", "--out", required=True, help="output inspection directory")
    pi.add_argument("--views", default="front,right,top,iso", help="comma-separated camera views")
    pi.add_argument("--mode", default="shaded", help="comma-separated shading modes (shaded,normals,wire)")
    pi.add_argument("--t", type=float, default=0.0, help="timestamp in seconds for inspection snapshot")
    pi.add_argument("--width", type=int, default=420)
    pi.add_argument("--height", type=int, default=420)
    pi.add_argument("--selector", default="#stage")
    pi.add_argument("--max-triangles", type=int, default=None, help="maximum allowed triangle count")
    pi.add_argument("--max-draw-calls", type=int, default=None, help="maximum allowed draw call count")
    pi.add_argument("--params", default=None, help="optional JSON parameter overrides (.params.json auto-detected)")
    pi.add_argument("--json", action="store_true", help="emit JSON report to stdout")
    pi.set_defaults(func=cmd_inspect)

    pf = sub.add_parser("feedback", help="read or update human feedback sidecar (<stem>.feedback.md)")
    pf.add_argument("target", help="HTML path or .feedback.md file")
    pf.add_argument("--add", default=None, help="append a new open human feedback note")
    pf.add_argument("--done", type=int, default=None, help="mark feedback item id as closed")
    pf.add_argument("--all", action="store_true", help="show closed items as well as open ones")
    pf.add_argument("--json", action="store_true", help="emit JSON report to stdout")
    pf.set_defaults(func=cmd_feedback)

    pv = sub.add_parser("verify", help="gate rendered JS against measured trace & loop seam")
    pv.add_argument("stage", help="stage directory holding trace.json")
    pv.add_argument("--html", default=None, help="HTML target exposing window.seek(t)")
    pv.add_argument("--rendered", default=None, help="directory of pre-rendered f_*.png")
    _add_eval_flags(pv)
    pv.add_argument("--check-determinism", action="store_true", help="require out-of-order frame(t) determinism check")
    pv.add_argument("--mutate", choices=("phase", "palette", "seam", "determinism", "velocity", "audio-sync"), default=None)
    pv.add_argument("--sheet", default=None, help="write visual comparison sheet JPEG")
    pv.add_argument("--json", action="store_true", help="emit JSON report to stdout")
    pv.set_defaults(func=cmd_verify)

    pl = sub.add_parser("loop", help="run deadline-bounded keep/revert visual refinement loop")
    pl.add_argument("stage", help="stage directory holding trace.json")
    pl.add_argument("--html", required=True, help="HTML file to iteratively refine")
    pl.add_argument("--worker", required=True, help="shell command template for any model CLI or script")
    pl.add_argument("--step-up-worker", default=None, help="fallback worker command after --step-up-after consecutive rejects")
    pl.add_argument("--step-up-after", type=int, default=2, help="consecutive rejected iterations before stepping up to --step-up-worker")
    pl.add_argument("--files", nargs="*", default=[], help="additional editable files relative to HTML dir or cwd")
    pl.add_argument("-o", "--out", default=None, help="output run directory (default: <html.parent>/.motion-loop)")
    pl.add_argument("--max-iters", type=int, default=8)
    pl.add_argument("--deadline", default="30m", help="wall-clock deadline (e.g. 90s, 30m, 2h)")
    pl.add_argument("--plateau-iters", type=int, default=3)
    pl.add_argument("--target-score", type=float, default=None)
    pl.add_argument("--keep-going", action="store_true", help="continue polishing past PASS up to target/budget")
    pl.add_argument("--worker-timeout", type=float, default=300.0)
    pl.add_argument("--wobble-runs", type=int, default=2, help="baseline steadiness passes before climbing; 1 skips")
    pl.add_argument("--wobble-tol", type=float, default=0.01, help="max allowed baseline metric spread")
    pl.add_argument("--holdout-stride", type=int, default=4, help="withhold every Kth interior frame from worker; 0 disables")
    pl.add_argument("--allow-tradeoffs", action="store_true", help="allow weighted score climbs that regress an individual metric")
    pl.add_argument("--resume", action="store_true", help="resume an existing loop state directory from its best snapshot")
    pl.add_argument("--design-pack-check", action="store_true", help="also gate candidates with design_pack.py check")
    pl.add_argument("--look", default=None, help="optional design-pack look name for --design-pack-check")
    pl.add_argument("--feedback", default=None, help="optional feedback markdown file (default: <html.stem>.feedback.md)")
    pl.add_argument("--inspect-3d", action="store_true", help="also capture/gate 3D multi-view modes and mesh budgets")
    pl.add_argument("--inspect-views", default="front,right,top,iso", help="comma-separated views for --inspect-3d")
    pl.add_argument("--inspect-mode", default="shaded,normals", help="comma-separated modes for --inspect-3d")
    pl.add_argument("--inspect-t", type=float, default=0.0, help="timestamp for --inspect-3d captures")
    pl.add_argument("--max-triangles", type=int, default=None, help="maximum allowed triangle budget in --inspect-3d")
    pl.add_argument("--max-draw-calls", type=int, default=None, help="maximum allowed draw call budget in --inspect-3d")
    _add_eval_flags(pl)
    pl.add_argument("--json", action="store_true", help="emit JSON report to stdout")
    pl.set_defaults(func=cmd_loop)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
