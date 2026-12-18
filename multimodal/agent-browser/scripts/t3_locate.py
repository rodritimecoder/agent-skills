#!/usr/bin/env python3
"""t3-locate — convert box vision detections into CSS viewport (x, y) coords.

Designed as the deterministic coordinate bridge between `preview_snapshot(save=true)`
screenshots and `preview_act(x=..., y=...)` pointer actions.

The vision backend is `jev box` (which delegates to `decision-model box`); point
`CLIP_BOX_BIN` at another front door if the decision slot is occupied elsewhere.

Exit codes:
  0  target located and within viewport bounds
  2  rejected by gate (not found, low present/confidence, or out of viewport bounds)
  1  invalid CLI input, unreadable image, or box backend error
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

BOX_FRONT_DOOR = "jev box"
# `decision-model box` takes transport from DECISION_PORT / DECISION_HOST only;
# an inherited CLIP_BOX_PORT still points it at a standalone shim (:8761).
MODEL_FRONT_DOORS = ("decision-model", "decision_model.py")

ANCHORS = (
    "center",
    "top-left",
    "top-right",
    "bottom-left",
    "bottom-right",
    "top",
    "bottom",
    "left",
    "right",
)


def parse_viewport(raw: str) -> tuple[int, int]:
    cleaned = raw.strip().lower().replace(",", "x")
    parts = cleaned.split("x")
    if len(parts) != 2:
        raise ValueError(f"invalid --viewport {raw!r}; expected WxH (e.g. 1280x720)")
    w, h = int(parts[0]), int(parts[1])
    if w <= 0 or h <= 0:
        raise ValueError(f"--viewport must be positive, got {w}x{h}")
    return w, h


def parse_offset(raw: str) -> tuple[int, int]:
    parts = raw.strip().split(",")
    if len(parts) != 2:
        raise ValueError(f"invalid --offset {raw!r}; expected dx,dy (e.g. 0,24)")
    return int(parts[0]), int(parts[1])


def read_image_size(path: Path) -> tuple[int, int]:
    """Read (width, height) from PNG/JPEG headers, falling back to Pillow."""
    data = path.read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        if w > 0 and h > 0:
            return int(w), int(h)
    if data[:2] == b"\xff\xd8":
        idx = 2
        while idx + 9 < len(data):
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                h, w = struct.unpack(">HH", data[idx + 5 : idx + 9])
                if w > 0 and h > 0:
                    return int(w), int(h)
                break
            if idx + 4 >= len(data):
                break
            seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
            if seg_len < 2:
                break
            idx += 2 + seg_len
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as img:
            return int(img.width), int(img.height)
    except Exception as exc:
        raise ValueError(f"could not determine image dimensions for {path}: {exc}") from exc


def anchor_fraction(box: dict[str, Any], anchor: str) -> tuple[float, float]:
    left = float(box["left"])
    top = float(box["top"])
    right = float(box["right"])
    bottom = float(box["bottom"])
    cx = (left + right) / 2.0
    cy = (top + bottom) / 2.0
    mapping = {
        "center": (cx, cy),
        "top-left": (left, top),
        "top-right": (right, top),
        "bottom-left": (left, bottom),
        "bottom-right": (right, bottom),
        "top": (cx, top),
        "bottom": (cx, bottom),
        "left": (left, cy),
        "right": (right, cy),
    }
    if anchor not in mapping:
        raise ValueError(f"unsupported anchor: {anchor}")
    return mapping[anchor]


def locate_from_payload(
    payload: dict[str, Any],
    viewport: tuple[int, int],
    *,
    anchor: str = "center",
    offset: tuple[int, int] = (0, 0),
    min_present: float = 0.5,
    min_confidence: float = 0.3,
) -> tuple[int, dict[str, Any]]:
    vw, vh = viewport
    found = bool(payload.get("found", False))
    present = payload.get("present")
    confidence = float(payload.get("confidence", 0.0))
    box = payload.get("box")
    point = payload.get("point")

    if not found:
        return 2, {"accepted": False, "reason": "target not found", "payload": payload}
    if present is not None and float(present) < min_present:
        return 2, {
            "accepted": False,
            "reason": f"present {float(present):.3f} < {min_present:.3f}",
            "present": float(present),
            "confidence": confidence,
        }
    if confidence < min_confidence:
        return 2, {
            "accepted": False,
            "reason": f"confidence {confidence:.3f} < {min_confidence:.3f}",
            "present": present,
            "confidence": confidence,
        }

    if isinstance(box, dict) and all(k in box for k in ("left", "top", "right", "bottom")):
        fx, fy = anchor_fraction(box, anchor)
    elif isinstance(point, (list, tuple)) and len(point) == 2 and anchor == "center":
        fx, fy = float(point[0]), float(point[1])
    else:
        return 2, {"accepted": False, "reason": "missing usable box/point in box payload"}

    x = int(round(fx * vw)) + offset[0]
    y = int(round(fy * vh)) + offset[1]

    if not (0 <= x < vw and 0 <= y < vh):
        return 2, {
            "accepted": False,
            "reason": f"coordinates ({x}, {y}) outside viewport {vw}x{vh}",
            "x": x,
            "y": y,
            "viewport": [vw, vh],
            "box": box,
        }

    result: dict[str, Any] = {
        "accepted": True,
        "found": True,
        "x": x,
        "y": y,
        "viewport": [vw, vh],
        "anchor": anchor,
        "offset": [offset[0], offset[1]],
        "box": box,
        "present": present,
        "confidence": confidence,
    }
    return 0, result


def box_front_door() -> list[str]:
    """The command that answers `--image/--target`; `CLIP_BOX_BIN` overrides it."""
    parts = shlex.split(os.environ.get("CLIP_BOX_BIN", BOX_FRONT_DOOR))
    return parts or shlex.split(BOX_FRONT_DOOR)


def call_box(
    image: Path,
    target: str,
    *,
    min_present: float,
    min_confidence: float,
    port: int,
    host: str,
    timeout: float,
) -> tuple[int, dict[str, Any]]:
    front = box_front_door()
    env = os.environ.copy()
    env["DECISION_PORT"] = str(port)
    env["DECISION_HOST"] = host

    cmd = list(front) + [
        "--image",
        str(image),
        "--target",
        target,
        "--min-present",
        str(min_present),
        "--min-confidence",
        str(min_confidence),
    ]
    if Path(front[0]).name not in MODEL_FRONT_DOORS:
        cmd += ["--port", str(port), "--host", host]
    cmd += ["--timeout", str(timeout), "--json"]

    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    raw = (proc.stdout or "").strip()
    if proc.returncode == 1:
        err = (proc.stderr or raw or "box backend failed").strip()
        return 1, {"accepted": False, "reason": err}
    if not raw:
        err = (proc.stderr or f"box backend returned empty stdout (exit {proc.returncode})").strip()
        return (2 if proc.returncode == 2 else 1), {"accepted": False, "reason": err}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        return 1, {"accepted": False, "reason": f"invalid JSON from box backend: {exc}"}
    if proc.returncode == 2:
        parsed.setdefault("accepted", False)
        return 2, parsed
    return 0, parsed


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="t3-locate",
        description="Locate a UI target in a screenshot and emit CSS viewport (x, y) coordinates.",
        epilog='Exit codes: 0 target located; 2 rejected by gate; 1 invalid input or backend error.',
    )
    p.add_argument("--image", help="Screenshot PNG/JPG path (from preview_snapshot)")
    p.add_argument("--target", help="Visual target phrase to locate")
    p.add_argument("--viewport", help="CSS viewport WxH (e.g. 1280x720); defaults to image dimensions")
    p.add_argument("--anchor", choices=ANCHORS, default="center", help="Box anchor point (default: center)")
    p.add_argument("--offset", default="0,0", metavar="N", help="Pixel offset dx,dy after anchor (default: 0,0)")
    p.add_argument("--min-present", type=float, default=0.5, help="Minimum presence score (default: 0.5)")
    p.add_argument("--min-confidence", type=float, default=0.3, help="Minimum confidence score (default: 0.3)")
    p.add_argument("--port", type=int, default=int(os.environ.get("DECISION_PORT", 8083)),
                   help="Decision-service port for the box endpoint (default: $DECISION_PORT or 8083). "
                        "A standalone h2o shim is selected with CLIP_BOX_PORT=8761, not with --port.")
    p.add_argument("--host", default=os.environ.get("DECISION_HOST", "127.0.0.1"))
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("--box-json", help="Offline/test mode: raw JSON string or path to box-backend JSON output")
    p.add_argument("--json", action="store_true", help="Emit single JSON object on stdout")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        offset = parse_offset(args.offset)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    img_size: tuple[int, int] | None = None
    if args.image:
        img_path = Path(args.image)
        if not img_path.is_file():
            print(f"error: image not found: {img_path}", file=sys.stderr)
            return 1
        try:
            img_size = read_image_size(img_path)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    if args.viewport:
        try:
            viewport = parse_viewport(args.viewport)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    elif img_size is not None:
        viewport = img_size
    else:
        print("error: provide --image or --viewport", file=sys.stderr)
        return 1

    if args.box_json:
        raw_box = args.box_json.strip()
        try:
            if raw_box.startswith("{"):
                payload = json.loads(raw_box)
            else:
                payload = json.loads(Path(raw_box).read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"error: invalid --box-json: {exc}", file=sys.stderr)
            return 1
    else:
        if not args.image or not args.target:
            print("error: --image and --target are required unless --box-json is supplied", file=sys.stderr)
            return 1
        rc, payload = call_box(
            Path(args.image),
            args.target,
            min_present=args.min_present,
            min_confidence=args.min_confidence,
            port=args.port,
            host=args.host,
            timeout=args.timeout,
        )
        if rc != 0:
            if args.json:
                print(json.dumps(payload))
            else:
                print(f"REJECTED: {payload.get('reason', 'box backend rejected')}", file=sys.stderr)
            return rc

    exit_code, result = locate_from_payload(
        payload,
        viewport,
        anchor=args.anchor,
        offset=offset,
        min_present=args.min_present,
        min_confidence=args.min_confidence,
    )
    if img_size is not None:
        result["image_size"] = [img_size[0], img_size[1]]

    if args.json:
        print(json.dumps(result))
    elif exit_code == 0:
        print(
            f"x={result['x']} y={result['y']} viewport={viewport[0]}x{viewport[1]} "
            f"anchor={args.anchor} confidence={result['confidence']:.3f}"
        )
    else:
        print(f"REJECTED: {result.get('reason', 'rejected')}", file=sys.stderr)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
