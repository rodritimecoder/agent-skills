#!/usr/bin/env python3
"""fit3d.py — fast-port pose fitting and registration for motion-forge stages.

Fits a parametric ribbon pose model (yaw/pitch/roll rates + geometry) against
native stage frames in pure PIL (~0.03-0.3s per evaluation) instead of sweeping
through Chromium captures (~18s per verify), and measures the render-vs-reference
mask misregistration field with a loop-safe Fourier bob correction.

    fit3d.py pose   stage/ [--period-sec 12] [--stride 8] [--nu 96]
                           [--max-evals 240] [--init-json <params9.json>] [--out pose.json]
    fit3d.py shifts stage/ --rendered cap/rendered/ [--period-sec 12]
                           [--stride 8] [--out shifts.json]

Stage must carry raw frames/ (89 native frames); exit 3 when absent, mirroring
verify --require-pixels. `pose` emits JS-ready setParams overrides
(params_js.rollRate is per twistPhase with a 2s secondary period, matching
sampleState in scaffolded pages). Stdout is one JSON document per invocation.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("motion_forge", HERE / "motion_forge.py")
mf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mf)

WORK = 210


def load_stage(stage: Path):
    trace_path = stage / "trace.json"
    if not trace_path.is_file():
        print(f"fit3d: no trace.json in {stage}", file=sys.stderr)
        raise SystemExit(3)
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    frames = sorted((stage / "frames").glob("f_*.png")) if (stage / "frames").is_dir() else []
    series = trace.get("series") or []
    if len(frames) < len(series):
        print("fit3d: stage has no raw frames/ covering the trace (pixel fitting unavailable)", file=sys.stderr)
        raise SystemExit(3)
    params = trace.get("params") or {}
    crop_wh = (trace.get("window") or {}).get("crop_wh") or [840, 840]
    bg_tol = int(params.get("bg_tol", 35))
    close_px = int(params.get("close_px", 5))
    return trace, frames, series, crop_wh, bg_tol, close_px


def measure_mask(im: Image.Image, crop_wh, bg_tol: int, close_px: int) -> Image.Image:
    rm = mf.measure_image(im.convert("RGB"), list(crop_wh), bg_tol, close_px, WORK)
    return Image.frombytes("L", (WORK, WORK), bytes(bytearray(255 if v else 0 for v in rm["clean_mask"])))


def mismatch(a: Image.Image, b: Image.Image) -> int:
    h = ImageChops.difference(a, b).histogram()
    return h[255] if len(h) > 255 else 0


def best_shift(rm: Image.Image, fm: Image.Image):
    best = (mismatch(rm, fm), 0, 0)
    for dy in range(-14, 15, 2):
        for dx in range(-14, 15, 2):
            m = mismatch(ImageChops.offset(rm, dx, dy), fm)
            if m < best[0]:
                best = (m, dx, dy)
    _, bx, by = best
    for dy in range(by - 2, by + 3):
        for dx in range(bx - 2, bx + 3):
            m = mismatch(ImageChops.offset(rm, dx, dy), fm)
            if m < best[0]:
                best = (m, dx, dy)
    return best


def solve_lin(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        piv = M[c][c] or 1e-12
        for r in range(n):
            if r != c:
                f = M[r][c] / piv
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def lstsq(rows, ys):
    n = len(rows[0])
    A = [[sum(r[i] * r[j] for r in rows) for j in range(n)] for i in range(n)]
    b = [sum(r[i] * y for r, y in zip(rows, ys)) for i in range(n)]
    return solve_lin(A, b)


def cmd_shifts(args) -> int:
    stage = Path(args.stage)
    trace, frames, series, crop_wh, bg_tol, close_px = load_stage(stage)
    rend_dir = Path(args.rendered)
    rendered = sorted(rend_dir.glob("f_*.png")) if rend_dir.is_dir() else []
    if not rendered:
        print(f"fit3d: no rendered frames in {rend_dir}", file=sys.stderr)
        return 3
    period = float(args.period_sec)
    n = min(len(series), len(rendered), len(frames))
    shifts = []
    for idx in range(0, n, max(1, args.stride)):
        fm = measure_mask(Image.open(frames[idx]), crop_wh, bg_tol, close_px)
        rim = Image.open(rendered[idx])
        rm = measure_mask(rim, list(rim.size), bg_tol, close_px)
        m0, dx, dy = best_shift(rm, fm)
        t = float(series[idx].get("t_sec") or idx / 30.0)
        shifts.append({"frame": idx + 1, "t_sec": round(t, 4), "dx_px210": dx, "dy_px210": dy,
                       "dx_norm": round(dx / WORK, 6), "dy_norm": round(dy / WORK, 6),
                       "resid_mismatch": m0})
    rows = []
    for s in shifts:
        ph = 2 * math.pi * s["t_sec"] / period
        rows.append([1.0, math.cos(ph), math.sin(ph), math.cos(6 * ph), math.sin(6 * ph)])
    cx = lstsq(rows, [s["dx_norm"] for s in shifts])
    cy = lstsq(rows, [s["dy_norm"] for s in shifts])
    bob = {"bobCx0": cx[0], "bobCx1c": cx[1], "bobCx1s": cx[2], "bobCx6c": cx[3], "bobCx6s": cx[4],
           "bobCy0": cy[0], "bobCy1c": cy[1], "bobCy1s": cy[2], "bobCy6c": cy[3], "bobCy6s": cy[4]}
    out = {"command": "shifts", "stage": str(stage), "period_sec": period,
           "shifts": shifts, "bob_correction": {k: round(v, 6) for k, v in bob.items()}}
    text = json.dumps(out, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


def render_mask(p, entry, nu):
    yaw0, yawr, pitch, roll0, rollr, radius, halfw, halfd, camm = p
    t = float(entry.get("t_sec") or 0.0)
    yaw = yaw0 + yawr * t
    roll = roll0 + rollr * t
    R = WORK * radius
    HALFW = WORK * halfw
    HALFD = WORK * halfd
    CAM = WORK * camm
    sy, cy = math.sin(yaw), math.cos(yaw)
    sx, cx = math.sin(pitch), math.cos(pitch)
    cxp = float(entry.get("cx_norm") or 0.5) * WORK
    cyp = float(entry.get("cy_norm") or 0.5) * WORK
    wob = 0.06
    toff = -1.72
    frames = []
    for i in range(nu + 1):
        u = (i / nu) * 2 * math.pi
        cu, su = math.cos(u), math.sin(u)
        a = 0.5 * u + roll + wob * math.sin(u - toff)
        ca, sa = math.cos(a), math.sin(a)
        frames.append(((R * cu, R * su, 0.0), (ca * cu, ca * su, sa), (-sa * cu, -sa * su, ca)))

    def proj(pt):
        x1 = pt[0] * cy + pt[2] * sy
        z1 = -pt[0] * sy + pt[2] * cy
        y2 = pt[1] * cx - z1 * sx
        z2 = pt[1] * sx + z1 * cx
        persp = CAM / (CAM - z2)
        return (cxp + x1 * persp, cyp + y2 * persp)

    def sp(fr, x, y):
        c, e1, e2 = fr
        return proj((c[0] + x * e1[0] + y * e2[0], c[1] + x * e1[1] + y * e2[1], c[2] + x * e1[2] + y * e2[2]))

    im = Image.new("L", (WORK, WORK), 0)
    dr = ImageDraw.Draw(im)

    def quad_surface(pts_fn, cols):
        grid = [[pts_fn(i, j) for j in range(cols)] for i in range(nu + 1)]
        for i in range(nu):
            for j in range(cols - 1):
                dr.polygon([grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]], fill=255)

    for sgn in (1, -1):
        quad_surface(lambda i, j, sgn=sgn: sp(frames[i], -HALFW + 2 * HALFW * j / 6, sgn * HALFD), 7)
    for sgn in (1, -1):
        quad_surface(lambda i, j, sgn=sgn: sp(frames[i], sgn * HALFW, -HALFD + HALFD * j), 3)
    return im


class Budget:
    def __init__(self, limit):
        self.limit = limit
        self.used = 0

    def exhausted(self):
        return self.used >= self.limit


def climb(total_fn, init, steps, budget: Budget, fixed_idx=()):
    cur, cur_s = list(init), total_fn(init)
    budget.used += 1
    steps = list(steps)
    while not budget.exhausted():
        improved = False
        for pi in range(len(cur)):
            if pi in fixed_idx or budget.exhausted():
                continue
            for sgn in (1, -1):
                if budget.exhausted():
                    break
                cand = list(cur)
                cand[pi] += sgn * steps[pi]
                s = total_fn(cand)
                budget.used += 1
                if s < cur_s:
                    cur, cur_s = cand, s
                    improved = True
        if not improved:
            steps = [s / 2 for s in steps]
            if steps[0] < 0.003:
                break
    return cur, cur_s


def cmd_pose(args) -> int:
    t0 = time.time()
    stage = Path(args.stage)
    trace, frames, series, crop_wh, bg_tol, close_px = load_stage(stage)
    period = float(args.period_sec)
    nu = int(args.nu)
    sampled = list(range(0, len(series), max(1, args.stride)))
    refs = {i: measure_mask(Image.open(frames[i]), crop_wh, bg_tol, close_px) for i in sampled}

    def total(p):
        return sum(mismatch(render_mask(p, series[i], nu), refs[i]) for i in sampled)

    if args.init_json:
        inits = [json.loads(Path(args.init_json).read_text(encoding="utf-8"))]
    else:
        inits = [
            [0.0, 2 * math.pi / period, 0.2, 0.86, 0.0, 0.32, 0.116, 0.055, 3.1],
            [-0.04, -0.47, 0.0, 1.7, 0.9, 0.32, 0.116, 0.055, 3.1],
        ]
    steps9 = [0.15, 0.04, 0.12, 0.25, 0.08, 0.01, 0.01, 0.01, 0.3]
    total_budget = int(args.max_evals)
    budget = Budget(int(total_budget * 0.55))
    init_scores = [total(p) for p in inits]
    best = None
    for init in inits:
        cand = climb(total, init, steps9, budget)
        if best is None or cand[1] < best[1]:
            best = cand
    unconstrained = {"params": best[0], "score": best[1]}

    loop_safe = None
    used_phase1 = budget.used
    if not args.no_loop_safe:
        budget = Budget(total_budget - used_phase1)
        yawr, rollr = best[0][1], best[0][4]
        k = round(yawr * period / (2 * math.pi)) or (1 if yawr >= 0 else -1)
        m = round(rollr * period / math.pi)
        cands = []
        for mm in (m, m - 1, m + 1):
            cand0 = list(best[0])
            cand0[1] = k * 2 * math.pi / period
            cand0[4] = mm * math.pi / period
            cands.append(cand0)
        lb = Budget(max(1, budget.limit))
        best_ls = None
        for cand0 in cands:
            got = climb(total, cand0, steps9, lb, fixed_idx=(1, 4))
            if best_ls is None or got[1] < best_ls[1]:
                best_ls = got
            if lb.exhausted():
                break
        loop_safe = {"params": best_ls[0], "score": best_ls[1], "yaw_k": k, "roll_m": round(best_ls[0][4] * period / math.pi)}
    chosen = loop_safe if loop_safe else unconstrained
    p = chosen["params"]
    params_js = {
        "yawOffset": round(p[0], 6), "yawRate": round(p[1], 6), "angX": round(p[2], 6),
        "rollOffset": round(p[3], 6), "rollRate": round(p[4] / math.pi, 6),
        "radius": round(p[5], 6), "halfW": round(p[6], 6), "halfD": round(p[7], 6),
        "camDist": round(p[8], 6),
    }
    out = {
        "command": "pose", "stage": str(stage), "period_sec": period,
        "sampled_frames": [i + 1 for i in sampled],
        "params_js": params_js,
        "params_internal": [round(v, 6) for v in p],
        "diagnostics": {
            "init_mismatch": init_scores,
            "unconstrained": {"score": unconstrained["score"]},
            "loop_safe": ({"score": loop_safe["score"], "yaw_k": loop_safe["yaw_k"], "roll_m": loop_safe["roll_m"]} if loop_safe else None),
            "chosen": "loop_safe" if loop_safe else "unconstrained",
            "total_mismatch": chosen["score"],
            "evals_used": used_phase1 + (lb.used if loop_safe else 0),
            "wall_sec": round(time.time() - t0, 2),
            "rollRate_note": "params_js.rollRate is per twistPhase (2s secondary period): rollRate_js = rollRate_rad_per_sec / pi",
        },
    }
    text = json.dumps(out, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="fit3d.py", description="Fast-port pose fitting and registration for motion-forge stages.")
    sub = parser.add_subparsers(dest="command", required=True)
    ps = sub.add_parser("shifts", help="measure render-vs-reference misregistration + Fourier bob correction")
    ps.add_argument("stage")
    ps.add_argument("--rendered", required=True)
    ps.add_argument("--period-sec", default=12.0, type=float)
    ps.add_argument("--stride", default=8, type=int)
    ps.add_argument("--out", default=None)
    ps.set_defaults(fn=cmd_shifts)
    pp = sub.add_parser("pose", help="fit global analytic ribbon pose against native silhouettes")
    pp.add_argument("stage")
    pp.add_argument("--period-sec", default=12.0, type=float)
    pp.add_argument("--stride", default=8, type=int)
    pp.add_argument("--nu", default=96, type=int)
    pp.add_argument("--max-evals", default=900, type=int)
    pp.add_argument("--init-json", default=None)
    pp.add_argument("--no-loop-safe", action="store_true")
    pp.add_argument("--out", default=None)
    pp.set_defaults(fn=cmd_pose)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
