#!/usr/bin/env python3
"""Minimal 6-step video-to-JS loop: extract, capture, verify."""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from pathlib import Path
from typing import NoReturn

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
    ImageDraw = None

DEFAULT_WORK_WIDTH = 210
DEFAULT_BG_TOL = 35
DEFAULT_MAX_PIXEL_MAE = 0.25
DEFAULT_MIN_IOU = 0.70
DEFAULT_MAX_SEAM_MAE = 0.03
DEFAULT_MAX_DET_MAE = 0.005
MUTATIONS = ("phase", "palette", "seam", "determinism")
CAPTURE_SCRIPT = Path(__file__).resolve().parent / "motion_capture.mjs"


def fail(msg: str, code: int = 2) -> NoReturn:
    print(f"motion-forge: {msg}", file=sys.stderr)
    raise SystemExit(code)


def require_pil() -> None:
    if Image is None or ImageDraw is None:
        fail("Pillow (PIL) is required", code=3)


def require_bin(name: str) -> str:
    found = shutil.which(name)
    if not found:
        fail(f"missing required binary: {name}", code=3)
    return found


def parse_rect(raw: str) -> tuple[int, int, int, int]:
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != 4:
        fail(f"--rect must be x,y,w,h (got {raw!r})")
    try:
        x, y, w, h = (int(p) for p in parts)
    except ValueError:
        fail(f"--rect values must be integers (got {raw!r})")
    if w <= 0 or h <= 0 or x < 0 or y < 0:
        fail(f"--rect must have x,y >= 0 and w,h > 0 (got {raw!r})")
    return (x, y, w, h)


def ffprobe_video(path: Path) -> tuple[int, int, float]:
    ffprobe = require_bin("ffprobe")
    proc = subprocess.run(
        [
            ffprobe, "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate",
            "-of", "json", str(path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        fail(f"ffprobe failed on {path}: {proc.stderr.strip()}", code=2)
    streams = (json.loads(proc.stdout or "{}").get("streams") or [])
    if not streams:
        fail(f"no video stream in {path}", code=2)
    st = streams[0]
    w, h = int(st.get("width", 0)), int(st.get("height", 0))
    rate = st.get("avg_frame_rate") or st.get("r_frame_rate") or "30/1"
    num, _, den = rate.partition("/")
    fps = float(num) / float(den) if den and float(den) != 0 else float(num or 30.0)
    if fps <= 0:
        fps = 30.0
    return w, h, round(fps, 3)


def make_contact_sheet(frames: list[Image.Image], fps: float, out: Path, max_tiles: int = 12) -> None:
    if not frames:
        return
    n = len(frames)
    indices = [round(i * (n - 1) / (max_tiles - 1)) for i in range(min(max_tiles, n))] if n > 1 else [0]
    cols = min(4, len(indices))
    rows = (len(indices) + cols - 1) // cols
    tw = 200
    th = max(48, round(tw * frames[0].height / frames[0].width))
    sheet = Image.new("RGB", (cols * tw, rows * th), (24, 24, 28))
    draw = ImageDraw.Draw(sheet)
    for k, fi in enumerate(indices):
        x0, y0 = (k % cols) * tw, (k // cols) * th
        sheet.paste(frames[fi].resize((tw, th), Image.Resampling.BILINEAR), (x0, y0))
        draw.rectangle([x0 + 4, y0 + 4, x0 + 92, y0 + 20], fill=(24, 24, 28))
        draw.text((x0 + 8, y0 + 6), f"f{fi + 1:03d} {fi / fps:.2f}s", fill=(240, 239, 237))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)


def stitch_mp4(frames_dir: Path, fps: float, out_mp4: Path) -> None:
    ffmpeg = require_bin("ffmpeg")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            ffmpeg, "-v", "error", "-y",
            "-framerate", f"{fps:.6f}",
            "-i", str(frames_dir / "f_%05d.png"),
            "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(out_mp4),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        fail(f"ffmpeg stitch failed: {proc.stderr.strip()}", code=1)


def stitch_side_by_side(left_mp4: Path, right_mp4: Path, out_mp4: Path) -> None:
    ffmpeg = require_bin("ffmpeg")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            ffmpeg, "-v", "error", "-y",
            "-i", str(left_mp4), "-i", str(right_mp4),
            "-filter_complex",
            "[0:v]scale=trunc(iw/2)*2:trunc(ih/2)*2[l];"
            "[1:v]scale=trunc(iw/2)*2:trunc(ih/2)*2[r];"
            "[r][l]scale2ref=w=oh*mdar:h=ih[rs][ls];"
            "[ls][rs]hstack=inputs=2[v]",
            "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(out_mp4),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        fail(f"ffmpeg side-by-side failed: {proc.stderr.strip()}", code=1)


def _border_bg_rgb(im: Image.Image) -> tuple[int, int, int]:
    w, h = im.size
    px = im.load()
    samples = []
    for x in range(w):
        samples.append(px[x, 0])
        samples.append(px[x, h - 1])
    for y in range(1, h - 1):
        samples.append(px[0, y])
        samples.append(px[w - 1, y])
    samples_r = sorted(c[0] for c in samples)
    samples_g = sorted(c[1] for c in samples)
    samples_b = sorted(c[2] for c in samples)
    mid = len(samples) // 2
    return (samples_r[mid], samples_g[mid], samples_b[mid])


def _resize_work(im: Image.Image, width: int = DEFAULT_WORK_WIDTH) -> Image.Image:
    im = im.convert("RGB")
    if im.width <= width:
        return im
    return im.resize((width, max(1, round(im.height * width / im.width))), Image.Resampling.BILINEAR)


def _fg_mask(im: Image.Image, bg_rgb: tuple[int, int, int] | None = None, tol: int = DEFAULT_BG_TOL) -> bytearray:
    bg = bg_rgb if bg_rgb is not None else _border_bg_rgb(im)
    br, bg_g, bb = bg
    raw = im.tobytes()
    out = bytearray(im.width * im.height)
    for i in range(len(out)):
        j = i * 3
        d = max(abs(raw[j] - br), abs(raw[j + 1] - bg_g), abs(raw[j + 2] - bb))
        out[i] = 1 if d > tol else 0
    return out


def _synthetic_mask(entry: dict, src_wh: tuple[int, int], work_wh: tuple[int, int]) -> bytearray:
    sw, sh = src_wh
    ww, wh = work_wh
    bx, by, bw, bh = entry["bbox"]
    out = bytearray(ww * wh)
    if bw <= 0 or bh <= 0:
        return out
    im = Image.new("L", (ww, wh), 0)
    dr = ImageDraw.Draw(im)
    dr.ellipse([bx * ww / sw, by * wh / sh, (bx + bw) * ww / sw - 1, (by + bh) * wh / sh - 1], fill=1)
    hb = entry.get("hole_bbox")
    if hb and float(entry.get("hole_ratio") or 0.0) > 0.05 and hb[2] > 0 and hb[3] > 0:
        dr.ellipse([hb[0] * ww / sw, hb[1] * wh / sh, (hb[0] + hb[2]) * ww / sw - 1, (hb[1] + hb[3]) * wh / sh - 1], fill=0)
    raw = im.tobytes()
    for i, v in enumerate(raw):
        out[i] = 1 if v else 0
    return out


def image_mae(im_a: Image.Image, im_b: Image.Image) -> float:
    a = im_a.convert("RGB")
    b = im_b.convert("RGB")
    if a.size != b.size:
        b = b.resize(a.size, Image.Resampling.BILINEAR)
    ba, bb = a.tobytes(), b.tobytes()
    total = sum(abs(x - y) for x, y in zip(ba, bb))
    return total / (len(ba) * 255.0)


def mask_iou(a: bytearray, b: bytearray) -> float:
    inter = 0
    union = 0
    for x, y in zip(a, b):
        if x and y:
            inter += 1
            union += 1
        elif x or y:
            union += 1
    return (inter / union) if union else 1.0


def _silhouette_diff_image(ref_m: bytearray, ref_wh: tuple[int, int], rend_m: bytearray, rend_wh: tuple[int, int], out_wh: tuple[int, int]) -> Image.Image:
    rim = Image.frombytes("L", ref_wh, bytes(255 if v else 0 for v in ref_m))
    gim = Image.frombytes("L", rend_wh, bytes(255 if v else 0 for v in rend_m))
    if rim.size != out_wh:
        rim = rim.resize(out_wh, Image.Resampling.NEAREST)
    if gim.size != out_wh:
        gim = gim.resize(out_wh, Image.Resampling.NEAREST)
    buf = bytearray(out_wh[0] * out_wh[1] * 3)
    j = 0
    for a, b in zip(rim.tobytes(), gim.tobytes()):
        buf[j:j + 3] = (96, 98, 108) if (a and b) else (235, 64, 64) if a else (56, 210, 235) if b else (24, 24, 28)
        j += 3
    return Image.frombytes("RGB", out_wh, bytes(buf))


def make_diff_sheet(
    ref_ims: list[Image.Image] | None,
    rend_ims: list[Image.Image],
    ref_masks: list[bytearray],
    ref_wh: tuple[int, int],
    rend_masks: list[bytearray],
    rend_wh: tuple[int, int],
    ious: list[float],
    fps: float,
    out: Path,
    max_rows: int = 6,
) -> None:
    n = min(len(rend_ims), len(ref_masks), len(rend_masks))
    if n == 0:
        return
    indices = [round(i * (n - 1) / (max_rows - 1)) for i in range(min(max_rows, n))] if n > 1 else [0]
    tw = 180
    th = max(48, round(tw * rend_ims[0].height / rend_ims[0].width))
    hdr = 22
    has_ref = ref_ims is not None and len(ref_ims) >= n
    cols = 3 if has_ref else 2
    sheet = Image.new("RGB", (tw * cols, hdr + th * len(indices)), (24, 24, 28))
    draw = ImageDraw.Draw(sheet)
    labels = ("REF", "RENDER", "SILHOUETTE  R:ref C:js") if has_ref else ("RENDER", "SILHOUETTE  R:ref C:js")
    for ci, lbl in enumerate(labels):
        draw.text((ci * tw + 8, 6), lbl, fill=(240, 239, 237))
    for row, fi in enumerate(indices):
        y0 = hdr + row * th
        col = 0
        if has_ref:
            sheet.paste(ref_ims[fi].resize((tw, th), Image.Resampling.BILINEAR), (0, y0))
            col = 1
        sheet.paste(rend_ims[fi].resize((tw, th), Image.Resampling.BILINEAR), (col * tw, y0))
        diff = _silhouette_diff_image(ref_masks[fi], ref_wh, rend_masks[fi], rend_wh, (tw, th))
        sheet.paste(diff, ((col + 1) * tw, y0))
        draw.rectangle([4, y0 + 4, 92, y0 + 20], fill=(24, 24, 28))
        draw.text((8, y0 + 6), f"f{fi + 1:03d} {fi / fps:.2f}s", fill=(240, 239, 237))
        ix = (col + 1) * tw + 4
        draw.rectangle([ix, y0 + 4, ix + 76, y0 + 20], fill=(24, 24, 28))
        draw.text((ix + 4, y0 + 6), f"IoU {ious[fi]:.2f}", fill=(240, 239, 237))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path.split("?", 1)[0] == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, format: str, *args) -> None:
        pass


class _Server:
    def __init__(self, root: Path):
        self.root = root
        self.httpd = None
        self.thread = None
        self.port = 0

    def __enter__(self) -> str:
        handler = functools.partial(_QuietHandler, directory=str(self.root))
        socketserver.TCPServer.allow_reuse_address = True
        self.httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return f"http://127.0.0.1:{self.port}"

    def __exit__(self, *_) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()


def run_capture(
    html_path: Path,
    out_dir: Path,
    *,
    fps: float,
    frames: int,
    width: int,
    height: int,
    selector: str,
    loop_end_sec: float | None,
    determinism_frame: int | None,
) -> dict:
    node = require_bin("node")
    if not CAPTURE_SCRIPT.is_file():
        fail(f"missing capture driver: {CAPTURE_SCRIPT}", code=3)
    target = html_path.resolve()
    if not target.is_file():
        fail(f"no such html file: {html_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    with _Server(target.parent) as base_url:
        url = f"{base_url}/{urllib.parse.quote(target.name)}"
        cmd = [
            node, str(CAPTURE_SCRIPT),
            "--url", url, "--out", str(out_dir),
            "--fps", str(fps), "--frames", str(frames),
            "--width", str(width), "--height", str(height),
            "--selector", selector, "--json",
        ]
        if loop_end_sec is not None:
            cmd.extend(["--loop-end-sec", str(loop_end_sec)])
        if determinism_frame is not None:
            cmd.extend(["--determinism-frame", str(determinism_frame)])
        proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode == 3:
        fail(proc.stderr.strip() or "Playwright/Chromium unavailable", code=3)
    if proc.returncode == 2:
        fail(proc.stderr.strip() or "capture usage error", code=2)
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError:
        report = {"ok": False, "page_errors": [], "console_errors": [proc.stderr.strip() or proc.stdout.strip()]}
    if proc.returncode != 0 and report.get("ok", True):
        report["ok"] = False
    return report


def _apply_mutation(rend_ims: list[Image.Image], loop_end_im: Image.Image | None, det_probe_im: Image.Image | None, mutate: str) -> tuple[list[Image.Image], Image.Image | None, Image.Image | None]:
    if mutate == "phase":
        shift = max(1, len(rend_ims) // 2)
        return rend_ims[shift:] + rend_ims[:shift], loop_end_im, det_probe_im
    if mutate == "palette":
        return [im.point(lambda p: 255 - p) for im in rend_ims], loop_end_im, det_probe_im
    if mutate == "seam":
        base = loop_end_im if loop_end_im is not None else rend_ims[0]
        w, h = base.size
        mutated = base.copy()
        mutated.paste(base.crop((0, 0, w, max(1, h // 2))).point(lambda p: 255 - p), (0, 0))
        return rend_ims, mutated, det_probe_im
    if mutate == "determinism":
        base = det_probe_im if det_probe_im is not None else rend_ims[len(rend_ims) // 2]
        w, h = base.size
        mutated = base.copy()
        mutated.paste(base.crop((0, 0, w, max(1, h // 2))).point(lambda p: 255 - p), (0, 0))
        return rend_ims, loop_end_im, mutated
    return rend_ims, loop_end_im, det_probe_im


def cmd_extract(args) -> int:
    require_pil()
    ffmpeg = require_bin("ffmpeg")
    video = Path(args.video)
    if not video.is_file():
        fail(f"no such video: {video}")
    if args.t_to <= args.t_from:
        fail("--to must be greater than --from")
    rect = parse_rect(args.rect) if args.rect else None
    out = Path(args.out)
    frames_dir = out / "frames"
    if frames_dir.exists():
        for old in frames_dir.glob("f_*.png"):
            old.unlink()
    frames_dir.mkdir(parents=True, exist_ok=True)

    src_w, src_h, src_fps = ffprobe_video(video)
    fps = float(args.fps) if args.fps else src_fps
    vf = []
    if rect is not None:
        x, y, w, h = rect
        vf.append(f"crop={w}:{h}:{x}:{y}")
    if args.fps is not None:
        vf.append(f"fps={args.fps}")
    cmd = [ffmpeg, "-v", "error", "-ss", f"{args.t_from:.3f}", "-i", str(video), "-t", f"{args.t_to - args.t_from:.3f}"]
    if args.fps is None:
        cmd.extend(["-vsync", "0"])
    if vf:
        cmd.extend(["-vf", ",".join(vf)])
    cmd.extend([str(frames_dir / "f_%05d.png"), "-y"])
    proc = subprocess.run(cmd, capture_output=True, text=True)
    frame_paths = sorted(frames_dir.glob("f_*.png"))
    if proc.returncode != 0 or not frame_paths:
        fail(f"ffmpeg extract failed: {proc.stderr.strip() or 'no frames produced'}", code=1)

    ims = [Image.open(p).convert("RGB") for p in frame_paths]
    crop_wh = [ims[0].width, ims[0].height]
    make_contact_sheet(ims, fps, out / "sheet.jpg")

    ref_mp4 = None
    if not args.no_video:
        ref_mp4 = out / "ref.mp4"
        stitch_mp4(frames_dir, fps, ref_mp4)

    trace = {
        "schema": "motion-forge.trace.v1",
        "source": {"video": video.name, "source_wh": [src_w, src_h], "crop_rect": list(rect) if rect else None},
        "window": {
            "from_sec": round(args.t_from, 4),
            "to_sec": round(args.t_to, 4),
            "duration_sec": round(args.t_to - args.t_from, 4),
            "fps": fps,
            "frames": len(frame_paths),
            "crop_wh": crop_wh,
        },
    }
    (out / "trace.json").write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")
    report = {
        "ok": True,
        "out": str(out),
        "frames": len(frame_paths),
        "fps": fps,
        "crop_wh": crop_wh,
        "sheet": str(out / "sheet.jpg"),
        "ref_mp4": str(ref_mp4) if ref_mp4 else None,
        "trace": str(out / "trace.json"),
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"extracted {len(frame_paths)} frame(s) @ {fps} fps ({crop_wh[0]}x{crop_wh[1]}) -> {out}")
    return 0


def cmd_capture(args) -> int:
    out = Path(args.out)
    rend_dir = out / "rendered"
    det_frame = (max(1, (args.frames // 2) + 1) if args.frames > 1 else 1) if args.check_determinism else None
    report = run_capture(
        Path(args.html), rend_dir,
        fps=args.fps, frames=args.frames, width=args.width, height=args.height,
        selector=args.selector, loop_end_sec=args.loop_end_sec, determinism_frame=det_frame,
    )
    mp4_path = None
    if args.mp4 and report.get("ok"):
        mp4_path = out / "render.mp4"
        stitch_mp4(rend_dir, args.fps, mp4_path)
    report["rendered_dir"] = str(rend_dir)
    report["mp4"] = str(mp4_path) if mp4_path else None
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "OK" if report.get("ok") else "FAIL"
        print(f"capture {status}: {report.get('frames', 0)} frame(s) -> {rend_dir}" + (f" ({mp4_path})" if mp4_path else ""))
    return 0 if report.get("ok") else 1


def _load_stage(stage: Path) -> tuple[dict, list[Image.Image] | None, tuple[int, int]]:
    trace_path = stage / "trace.json"
    trace = json.loads(trace_path.read_text(encoding="utf-8")) if trace_path.is_file() else {}
    frame_paths = sorted((stage / "frames").glob("f_*.png")) if (stage / "frames").is_dir() else []
    if frame_paths:
        ref_ims = [Image.open(p).convert("RGB") for p in frame_paths]
        return trace, ref_ims, (ref_ims[0].width, ref_ims[0].height)
    if not trace:
        fail(f"stage needs frames/ or trace.json: {stage}")
    wh = tuple(trace.get("window", {}).get("crop_wh") or [420, 420])
    return trace, None, (int(wh[0]), int(wh[1]))


def cmd_verify(args) -> int:
    require_pil()
    stage = Path(args.stage)
    if not stage.is_dir():
        fail(f"no such stage directory: {stage}")
    if bool(args.html) == bool(args.rendered):
        fail("pass exactly one of --html or --rendered")

    trace, ref_ims, ref_src_wh = _load_stage(stage)
    win = trace.get("window", {})
    fps = float(args.fps if args.fps is not None else win.get("fps", 30.0))
    n_ref = len(ref_ims) if ref_ims is not None else int(win.get("frames") or len(trace.get("series") or trace.get("frames") or []))
    if n_ref < 1:
        fail(f"no reference frames in {stage}")

    width = int(args.width if args.width is not None else min(420, ref_src_wh[0]))
    height = int(args.height if args.height is not None else max(1, round(width * ref_src_wh[1] / ref_src_wh[0])))
    period_sec = float(args.period_sec) if args.period_sec is not None else (n_ref / fps)
    det_frame = max(1, (n_ref // 2) + 1) if n_ref > 1 else 1

    cap_errors: list[str] = []
    temp_ctx = tempfile.TemporaryDirectory() if args.html else None
    try:
        if args.html:
            rend_dir = Path(temp_ctx.name) / "rendered"
            cap = run_capture(
                Path(args.html), rend_dir,
                fps=fps, frames=n_ref, width=width, height=height,
                selector=args.selector,
                loop_end_sec=period_sec if args.check_loop else None,
                determinism_frame=det_frame,
            )
            cap_errors.extend(cap.get("page_errors") or [])
            cap_errors.extend(cap.get("console_errors") or [])
            if not cap.get("ok") and not cap_errors:
                cap_errors.append("capture failed")
        else:
            rend_dir = Path(args.rendered)
            if not rend_dir.is_dir():
                fail(f"no such rendered directory: {rend_dir}")

        rend_paths = sorted(rend_dir.glob("f_*.png"))
        if not rend_paths:
            fail(f"no rendered frames in {rend_dir}", code=1)
        rend_ims = [Image.open(p).convert("RGB") for p in rend_paths]
        loop_end_path = rend_dir / "f_loop_end.png"
        det_probe_path = rend_dir / "f_det_probe.png"
        det_meta_path = rend_dir / "f_det_probe.json"
        loop_end_im = Image.open(loop_end_path).convert("RGB") if loop_end_path.is_file() else None
        det_probe_im = Image.open(det_probe_path).convert("RGB") if det_probe_path.is_file() else None
        if det_meta_path.is_file():
            det_frame = int(json.loads(det_meta_path.read_text(encoding="utf-8")).get("frame", det_frame))

        if args.mutate:
            rend_ims, loop_end_im, det_probe_im = _apply_mutation(rend_ims, loop_end_im, det_probe_im, args.mutate)

        n = min(n_ref, len(rend_ims))
        work_ref_ims = [_resize_work(im) for im in ref_ims[:n]] if ref_ims is not None else None
        work_rend_ims = [_resize_work(im) for im in rend_ims[:n]]
        ref_wh = work_ref_ims[0].size if work_ref_ims is not None else (DEFAULT_WORK_WIDTH, max(1, round(DEFAULT_WORK_WIDTH * ref_src_wh[1] / ref_src_wh[0])))
        rend_wh = work_rend_ims[0].size

        source_mode = "raw-frames" if work_ref_ims is not None else "trace-synthetic"
        if work_ref_ims is not None:
            ref_bg = _border_bg_rgb(work_ref_ims[0])
            ref_masks = [_fg_mask(im, ref_bg) for im in work_ref_ims]
            pixel_mae = round(sum(image_mae(a, b) for a, b in zip(work_ref_ims, work_rend_ims)) / n, 4)
        else:
            ref_bg = tuple(trace.get("palette", {}).get("background_rgb") or [228, 226, 224])
            t_frames = trace.get("series") or trace.get("frames") or []
            if len(t_frames) < n:
                fail("stage has neither frames/ nor enough trace.json frame entries", code=2)
            ref_masks = [_synthetic_mask(t_frames[i], ref_src_wh, ref_wh) for i in range(n)]
            pixel_mae = None

        rend_bg = _border_bg_rgb(work_rend_ims[0])
        rend_masks = [_fg_mask(im, rend_bg) for im in work_rend_ims]
        if ref_wh != rend_wh:
            rend_masks_cmp = [
                bytearray(1 if v else 0 for v in Image.frombytes("L", rend_wh, bytes(255 if x else 0 for x in m)).resize(ref_wh, Image.Resampling.NEAREST).tobytes())
                for m in rend_masks
            ]
        else:
            rend_masks_cmp = rend_masks
        ious = [mask_iou(a, b) for a, b in zip(ref_masks, rend_masks_cmp)]
        mean_iou = round(sum(ious) / n, 4)

        loop_seam_mae = round(image_mae(rend_ims[0], loop_end_im), 4) if loop_end_im is not None else None
        det_idx = min(max(0, det_frame - 1), len(rend_ims) - 1)
        det_mae = round(image_mae(rend_ims[det_idx], det_probe_im), 4) if det_probe_im is not None else None

        failed_checks: list[str] = []
        if cap_errors:
            failed_checks.append(f"browser errors: {'; '.join(cap_errors[:3])}")
        if args.require_pixels and pixel_mae is None:
            failed_checks.append("pixel_mae unavailable (stage has no frames/)")
        if pixel_mae is not None and pixel_mae > args.max_pixel_mae:
            failed_checks.append(f"pixel_mae {pixel_mae:.4f} > {args.max_pixel_mae:.4f}")
        if mean_iou < args.min_iou:
            failed_checks.append(f"silhouette_iou {mean_iou:.4f} < {args.min_iou:.4f}")
        if args.check_loop:
            if loop_seam_mae is None:
                failed_checks.append("loop_seam_mae unavailable (missing f_loop_end.png)")
            elif loop_seam_mae > args.max_seam_mae:
                failed_checks.append(f"loop_seam_mae {loop_seam_mae:.4f} > {args.max_seam_mae:.4f}")
        if det_mae is not None and det_mae > args.max_det_mae:
            failed_checks.append(f"determinism_mae {det_mae:.4f} > {args.max_det_mae:.4f}")

        if args.sheet:
            make_diff_sheet(work_ref_ims, work_rend_ims, ref_masks, ref_wh, rend_masks, rend_wh, ious, fps, Path(args.sheet))
        if args.video:
            ref_mp4 = stage / "ref.mp4"
            if not ref_mp4.is_file():
                fail(f"--video requires {ref_mp4} (re-run extract without --no-video)")
            with tempfile.TemporaryDirectory() as vtmp:
                rend_mp4 = Path(vtmp) / "render.mp4"
                stitch_mp4(rend_dir, fps, rend_mp4)
                stitch_side_by_side(ref_mp4, rend_mp4, Path(args.video))

        passed = not failed_checks
        report = {
            "pass": passed,
            "source_mode": source_mode,
            "frames": n,
            "fps": fps,
            "mutate": args.mutate,
            "metrics": {
                "pixel_mae": pixel_mae,
                "silhouette_iou": mean_iou,
                "loop_seam_mae": loop_seam_mae,
                "determinism_mae": det_mae,
            },
            "failed_checks": failed_checks,
            "sheet": args.sheet,
            "video": args.video,
        }
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            tag = "PASS" if passed else "FAIL"
            print(f"{tag} ({source_mode}): iou={mean_iou:.4f} pixel_mae={pixel_mae} seam={loop_seam_mae} det={det_mae}")
            for f in failed_checks:
                print(f"  - {f}", file=sys.stderr)
        return 0 if passed else 1
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="motion-forge", description="Minimal 3-command video-to-JS loop: extract, capture, verify.")
    sub = p.add_subparsers(dest="cmd", required=True)

    pe = sub.add_parser("extract", help="Trim/crop reference video -> frames/, ref.mp4, sheet.jpg, trace.json")
    pe.add_argument("video")
    pe.add_argument("--from", dest="t_from", type=float, required=True)
    pe.add_argument("--to", dest="t_to", type=float, required=True)
    pe.add_argument("--rect", help="Crop region x,y,w,h")
    pe.add_argument("--fps", type=float, help="Override fps (default: native)")
    pe.add_argument("--no-video", action="store_true", help="Skip writing ref.mp4")
    pe.add_argument("-o", "--out", required=True)
    pe.add_argument("--json", action="store_true")
    pe.set_defaults(func=cmd_extract)

    pc = sub.add_parser("capture", help="Render deterministic HTML/JS page -> rendered/ (+ optional render.mp4)")
    pc.add_argument("html")
    pc.add_argument("-o", "--out", required=True)
    pc.add_argument("--fps", type=float, default=30.0)
    pc.add_argument("--frames", type=int, default=1)
    pc.add_argument("--width", type=int, default=420)
    pc.add_argument("--height", type=int, default=420)
    pc.add_argument("--selector", default="#stage")
    pc.add_argument("--loop-end-sec", type=float)
    pc.add_argument("--check-determinism", action="store_true")
    pc.add_argument("--mp4", action="store_true", help="Stitch rendered frames to render.mp4")
    pc.add_argument("--json", action="store_true")
    pc.set_defaults(func=cmd_capture)

    pv = sub.add_parser("verify", help="Compare rendered frames/HTML against stage: diff sheet, IoU, MAE, seam, determinism")
    pv.add_argument("stage")
    pv.add_argument("--html")
    pv.add_argument("--rendered")
    pv.add_argument("--fps", type=float)
    pv.add_argument("--width", type=int)
    pv.add_argument("--height", type=int)
    pv.add_argument("--selector", default="#stage")
    pv.add_argument("--period-sec", type=float)
    pv.add_argument("--check-loop", action="store_true")
    pv.add_argument("--require-pixels", action="store_true")
    pv.add_argument("--max-pixel-mae", type=float, default=DEFAULT_MAX_PIXEL_MAE)
    pv.add_argument("--min-iou", type=float, default=DEFAULT_MIN_IOU)
    pv.add_argument("--max-seam-mae", type=float, default=DEFAULT_MAX_SEAM_MAE)
    pv.add_argument("--max-det-mae", type=float, default=DEFAULT_MAX_DET_MAE)
    pv.add_argument("--sheet", help="Write REF | RENDER | SILHOUETTE diff sheet image")
    pv.add_argument("--video", help="Write side-by-side ref | render MP4")
    pv.add_argument("--mutate", choices=MUTATIONS)
    pv.add_argument("--json", action="store_true")
    pv.set_defaults(func=cmd_verify)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
