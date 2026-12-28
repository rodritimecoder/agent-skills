"""Model-agnostic persistent visual loop helper for motion-forge."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DURATION_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([smhd]?)\s*$", re.IGNORECASE)
ASSET_REF_RE = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
EDITABLE_EXTS = {".js", ".mjs", ".css", ".html", ".json", ".glsl", ".vert", ".frag", ".svg"}

PARETO_METRICS = (
    ("silhouette_iou", "higher", "min_iou", 0.005),
    ("aspect_mae", "lower", "max_aspect_mae", 0.005),
    ("center_err", "lower", "max_center_err", 0.005),
    ("palette_err", "lower", "max_palette_err", 2.0),
    ("pixel_mae", "lower", "max_pixel_mae", 0.005),
    ("velocity_mae", "lower", "max_velocity_mae", 0.01),
    ("audio_onset_lift", "higher", "min_audio_onset_lift", 0.03),
    ("loop_seam_mae", "lower", "max_loop_seam", 0.005),
    ("determinism_mae", "lower", "max_determinism_mae", 0.002),
)
HOLDOUT_KEYS = {"silhouette_iou", "aspect_mae", "center_err", "pixel_mae"}


def parse_duration_sec(text: str) -> float:
    m = DURATION_RE.match(text or "")
    if not m:
        raise ValueError(f"invalid duration: {text!r} (expected e.g. 90s, 30m, 2h)")
    val = float(m.group(1))
    unit = (m.group(2) or "s").lower()
    sec = val * {"s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}[unit]
    if sec <= 0:
        raise ValueError(f"duration must be > 0: {text!r}")
    return sec


def discover_editable_files(html_path: Path, extra_files: list[str]) -> tuple[Path, list[Path]]:
    html_abs = html_path.resolve()
    if not html_abs.is_file():
        raise ValueError(f"no such html file: {html_path}")
    root = html_abs.parent
    rel_set: set[Path] = {html_abs.relative_to(root)}
    html_text = html_abs.read_text(encoding="utf-8", errors="replace")
    skip_prefixes = ("http://", "https://", "//", "data:", "javascript:", "mailto:", "#")
    for raw_ref in ASSET_REF_RE.findall(html_text):
        ref = raw_ref.strip()
        if not ref or ref.startswith(skip_prefixes):
            continue
        clean = ref.split("?")[0].split("#")[0].strip()
        if not clean:
            continue
        cand = (root / clean).resolve()
        if cand.is_file() and cand.suffix.lower() in EDITABLE_EXTS:
            try:
                rel_set.add(cand.relative_to(root))
            except ValueError:
                continue

    for extra in extra_files:
        raw_p = Path(extra)
        cand = raw_p.resolve() if raw_p.exists() else (root / extra).resolve()
        if not cand.is_file():
            raise ValueError(f"no such editable file: {extra}")
        try:
            rel_set.add(cand.relative_to(root))
        except ValueError as exc:
            raise ValueError(f"editable file {extra} must live under {root}") from exc

    return root, sorted(rp for rp in rel_set if not rp.name.endswith((".params.json", ".feedback.md")))


def _file_hashes(base_dir: Path, rel_paths: list[Path]) -> dict[str, str]:
    return {
        rp.as_posix(): hashlib.sha256((base_dir / rp).read_bytes()).hexdigest()
        for rp in rel_paths
        if (base_dir / rp).is_file()
    }


def _snapshot_files(src_root: Path, dst_root: Path, rel_paths: list[Path]) -> None:
    for rp in rel_paths:
        dst = dst_root / rp
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_root / rp, dst)


def _copy_if_file(src: Path, dst: Path) -> None:
    if src.is_file():
        shutil.copy2(src, dst)


def _file_str_or(path: Path | None, default: str | None = None) -> str | None:
    return str(path) if path is not None and path.is_file() else default


def _prepare_candidate_dir(
    project_root: Path,
    best_snapshot: Path,
    candidate_dir: Path,
    run_dir: Path,
    rel_paths: list[Path],
) -> None:
    shutil.rmtree(candidate_dir, ignore_errors=True)
    candidate_dir.mkdir(parents=True, exist_ok=True)
    rel_set = set(rel_paths)
    tracked_dirs = {p for rp in rel_paths for p in rp.parents if p != Path(".")}
    run_resolved = run_dir.resolve()
    skip_names = {".git", ".motion-loop", "__pycache__"}

    def copy_level(src_dir: Path, dst_dir: Path, prefix: Path) -> None:
        for entry in src_dir.iterdir():
            if entry.resolve() == run_resolved or entry.name in skip_names:
                continue
            rel_p = Path(entry.name) if prefix == Path(".") else prefix / entry.name
            if rel_p in rel_set:
                continue
            if entry.is_dir() and entry.name == "node_modules":
                os.symlink(entry, dst_dir / entry.name)
            elif entry.is_dir() and rel_p in tracked_dirs:
                sub_dst = dst_dir / entry.name
                sub_dst.mkdir(parents=True, exist_ok=True)
                copy_level(entry, sub_dst, rel_p)
            elif entry.is_dir():
                shutil.copytree(entry, dst_dir / entry.name, ignore=shutil.ignore_patterns(*skip_names))
            elif entry.is_file():
                shutil.copy2(entry, dst_dir / entry.name)

    copy_level(project_root, candidate_dir, Path("."))
    _snapshot_files(best_snapshot, candidate_dir, rel_paths)


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}"
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def format_cmd_template(template: str, mapping: dict[str, object]) -> str:
    cmd = template
    for key in sorted(mapping.keys(), key=len, reverse=True):
        cmd = cmd.replace("{" + key + "}", str(mapping[key]))
    return cmd


def _select_holdout_indices(n_frames: int, stride: int) -> list[int]:
    if stride <= 1 or n_frames < max(8, stride * 2):
        return []
    return [i for i in range(1, n_frames - 1) if i % stride == (stride - 1)]


def _build_worker_stage(
    real_stage: Path,
    trace_data: dict,
    holdout_indices: list[int],
    worker_stage: Path,
    mf,
) -> dict:
    if not holdout_indices:
        return {
            "stage": real_stage,
            "trace": real_stage / "trace.json",
            "sheet": real_stage / "sheet.jpg",
            "heroes_dir": real_stage / "heroes",
            "heroes": list(trace_data.get("heroes") or []),
            "zooms_dir": real_stage / "zooms",
            "zooms": list(trace_data.get("zooms") or []),
            "bbox_sheet": real_stage / "bbox_sheet.jpg",
            "zoom_sheet": real_stage / "zoom_sheet.jpg",
        }

    ho_set = set(holdout_indices)
    series = list(trace_data.get("series") or [])
    vis_indices = [i for i in range(len(series)) if i not in ho_set]

    shutil.rmtree(worker_stage, ignore_errors=True)
    worker_stage.mkdir(parents=True, exist_ok=True)

    vis_trace = copy.deepcopy(trace_data)
    vis_trace["window"]["visible_frames"] = len(vis_indices)
    vis_trace["window"]["holdout_redacted"] = True
    vis_trace["series"] = [series[i] for i in vis_indices]

    audio = vis_trace.get("audio")
    if isinstance(audio, dict):
        aframes = audio.get("frames") or []
        if len(aframes) == len(series):
            audio["frames"] = [aframes[i] for i in vis_indices]

    heroes_dir = worker_stage / "heroes"
    heroes_dir.mkdir(parents=True, exist_ok=True)
    vis_heroes: list[dict] = []
    for h in trace_data.get("heroes") or []:
        if int(h.get("frame", 0)) - 1 in ho_set:
            continue
        rel_h = str(h.get("file") or "")
        src_h = real_stage / rel_h
        if src_h.is_file():
            dst_h = worker_stage / rel_h
            dst_h.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_h, dst_h)
            vis_heroes.append(h)
    vis_trace["heroes"] = vis_heroes

    sheet_path = worker_stage / "sheet.jpg"
    raw_frames_dir = real_stage / "frames"
    raw_frames = sorted(raw_frames_dir.glob("f_*.png")) if raw_frames_dir.is_dir() else []
    vis_zooms: list[dict] = []
    zooms_dir = worker_stage / "zooms"
    bbox_sheet_path = worker_stage / "bbox_sheet.jpg"
    zoom_sheet_path = worker_stage / "zoom_sheet.jpg"
    if len(raw_frames) >= len(series) and vis_indices:
        fps_val = float(trace_data["window"]["fps"])
        vis_frame_files = [raw_frames[i] for i in vis_indices]
        vis_series = [series[i] for i in vis_indices]
        mf.make_contact_sheet(vis_frame_files, fps_val, sheet_path)
        vis_zooms = mf.export_zoom_frames(vis_frame_files, vis_series, zooms_dir)
        mf.make_bbox_sheet(vis_frame_files, vis_series, fps_val, bbox_sheet_path)
        mf.make_zoom_sheet(vis_zooms, worker_stage, zoom_sheet_path)
    else:
        _copy_if_file(real_stage / "sheet.jpg", sheet_path)
    vis_trace["zooms"] = vis_zooms

    trace_out = worker_stage / "trace.json"
    _write_atomic(trace_out, json.dumps(vis_trace, indent=2) + "\n")
    return {
        "stage": worker_stage,
        "trace": trace_out,
        "sheet": sheet_path,
        "heroes_dir": heroes_dir,
        "heroes": vis_heroes,
        "zooms_dir": zooms_dir,
        "zooms": vis_zooms,
        "bbox_sheet": bbox_sheet_path if bbox_sheet_path.is_file() else None,
        "zoom_sheet": zoom_sheet_path if zoom_sheet_path.is_file() else None,
    }


def _extract_holdout(rep: dict | None) -> tuple[bool | None, dict | None]:
    if not rep or not isinstance(rep.get("holdout"), dict):
        return None, None
    ho = rep["holdout"]
    return bool(ho.get("pass")), dict(ho.get("metrics") or {})


def _sanitize_report_for_worker(rep: dict | None) -> dict | None:
    if rep is None:
        return None
    out = dict(rep)
    ho = out.get("holdout")
    if isinstance(ho, dict):
        out["holdout"] = {"count": int(ho.get("count") or 0), "pass": bool(ho.get("pass"))}
    return out


def check_holdout_regression(
    best_ho_metrics: dict | None,
    cand_ho_metrics: dict | None,
    best_ho_pass: bool | None,
    cand_ho_pass: bool | None,
    cand_pass: bool,
    best_pass: bool,
) -> list[str]:
    if cand_pass and not best_pass:
        return []
    if best_ho_pass is True and cand_ho_pass is False:
        return ["holdout_regression: passed holdout regressed to fail"]
    if not best_ho_metrics or not cand_ho_metrics or cand_ho_pass is not False:
        return []
    out: list[str] = []
    for key, direction, _, tol in PARETO_METRICS:
        if key not in HOLDOUT_KEYS:
            continue
        bv, cv = best_ho_metrics.get(key), cand_ho_metrics.get(key)
        if bv is None or cv is None:
            continue
        worse = float(cv) < float(bv) - tol if direction == "higher" else float(cv) > float(bv) + tol
        if worse:
            out.append(f"holdout_regression: {key} worsened on held-out frames")
    return out


def check_pareto_regression(
    best_rep: dict | None,
    cand_rep: dict | None,
    best_pass: bool,
    cand_pass: bool,
    wobble_spreads: dict[str, float] | None = None,
) -> list[str]:
    if (cand_pass and not best_pass) or not best_rep or not cand_rep:
        return []
    bm = best_rep.get("metrics") or {}
    cm = cand_rep.get("metrics") or {}
    bt = best_rep.get("thresholds") or {}
    regressions: list[str] = []
    for key, direction, thresh_key, base_tol in PARETO_METRICS:
        bv, cv = bm.get(key), cm.get(key)
        if bv is None or cv is None:
            continue
        tv = bt.get(thresh_key)
        tol = max(float(base_tol), float((wobble_spreads or {}).get(key, 0.0)))
        bval, cval = float(bv), float(cv)
        higher = direction == "higher"
        b_ok = True if tv is None else (bval >= float(tv) if higher else bval <= float(tv))
        c_ok = True if tv is None else (cval >= float(tv) if higher else cval <= float(tv))
        worse = cval < bval - tol if higher else cval > bval + tol
        delta_str = f"{bval:.4f} -> {cval:.4f} ({direction} better, tol={tol:.4f})"
        if b_ok and not c_ok:
            regressions.append(f"pareto_regression {key}: crossed threshold ({delta_str})")
        elif best_pass and worse:
            regressions.append(f"pareto_regression {key}: regressed while passing ({delta_str})")
        elif not best_pass and not b_ok and worse:
            regressions.append(f"pareto_regression {key}: failing metric worsened ({delta_str})")
    return regressions


def _run_wobble_check(
    eval_fn,
    cand_html: Path,
    base_diff: Path,
    wobble_runs: int,
    wobble_tol: float,
) -> tuple[bool, float, list[str], dict | None, str | None, dict[str, float], bool]:
    runs = max(1, int(wobble_runs))
    results = [eval_fn(cand_html, base_diff if idx == 0 else None) for idx in range(runs)]
    base_pass, base_score, base_failed, base_rep, base_err = results[0]
    spreads: dict[str, float] = {}
    exceeded = False
    if runs >= 2:
        errs = [r[4] for r in results]
        if any(e is not None for e in errs) and any(e is None for e in errs):
            exceeded = True
            spreads["capture"] = 1.0
        elif all(e is None for e in errs):
            scores = [float(r[1]) for r in results]
            score_spread = max(scores) - min(scores)
            spreads["score"] = round(score_spread, 5)
            exceeded = score_spread > wobble_tol
            for key, _, _, _ in PARETO_METRICS:
                vals = [
                    float((r[3].get("metrics") or {})[key])
                    for r in results
                    if r[3] and (r[3].get("metrics") or {}).get(key) is not None
                ]
                if len(vals) >= 2:
                    raw_sp = max(vals) - min(vals)
                    spreads[key] = round(raw_sp, 5)
                    if (raw_sp / 255.0 if key == "palette_err" else raw_sp) > wobble_tol:
                        exceeded = True
    return base_pass, base_score, base_failed, base_rep, base_err, spreads, exceeded


def write_critique_packet(run_dir: Path, state: dict, brief_path: Path, state_path: Path) -> None:
    _write_atomic(state_path, json.dumps(state, indent=2) + "\n")
    clock = state.get("clock") or {}
    stage_dir = Path(state["stage"])
    lines = [
        f"# Motion-Forge Loop Brief (Iter {clock.get('iter', 0)} / {state.get('max_iters')})",
        "",
        "## Clock & Status",
        f"- Status: `{state.get('status')}` | Active Tier: `{state.get('active_tier', 'base')}` | Pareto Mode: `{'tradeoffs-allowed' if state.get('allow_tradeoffs') else 'strict-non-regression'}`",
        (
            f"- Elapsed: `{clock.get('elapsed_sec', 0.0):.1f}s` / "
            f"Remaining: `{clock.get('remaining_sec', state.get('deadline_sec', 0.0)):.1f}s` "
            f"(Deadline `{state.get('deadline_sec', 0.0):.1f}s`)"
        ),
        f"- Plateau: `{state.get('plateau_count', 0)}` / `{state.get('plateau_iters')}` | Consecutive Rejects: `{state.get('consecutive_fails', 0)}`",
        "",
        "## Target & Candidate Workspace",
        f"- Driver mode: `{'scroll' if state.get('scroll') else 'window.film.frame(t) / window.seek(t)'}`",
        f"- Candidate dir: `{state.get('candidate_dir')}`",
        f"- Candidate HTML: `{state.get('candidate_html')}`",
        f"- Editable files: `{', '.join(state.get('tracked_files') or [])}`",
    ]
    if state.get("params_file"):
        lines.append(f"- Human param overrides (read-only sidecar): `{state.get('params_file')}`")
    if state.get("feedback_file"):
        lines.append(f"- Human feedback file (read-only sidecar): `{state.get('feedback_file')}`")
    lines.extend([
        "",
        "## Reference & Diff Visual Artifacts",
        f"- Motion overview contact sheet: `{state.get('sheet') or (stage_dir / 'sheet.jpg')}`",
        f"- Measured trace JSON: `{stage_dir / 'trace.json'}`",
    ])
    if state.get("latest_diff"):
        lines.append(f"- Latest silhouette diff (`Gray=overlap, Red=ref-only missed, Cyan=render-only extra`): `{state['latest_diff']}`")
    if state.get("latest_inspect"):
        lines.append(f"- Latest 3D multi-view / normals diagnostic sheet: `{state['latest_inspect']}`")
    for label, key in (
        ("- Full-res hero frames:", "heroes"),
        ("- Subject zoom crops (bbox +15% margin, enlarged):", "zooms"),
    ):
        items = state.get(key) or []
        if items:
            lines.append(label)
            for item in items:
                lines.append(f"  - `{item.get('role')}` (frame {item.get('frame')} @ {item.get('t_sec')}s): `{stage_dir / item['file']}`")
        if key == "heroes" and state.get("bbox_sheet"):
            lines.append(f"- Bounding-box overlay sheet (`red=bbox, cyan=hole_bbox, yellow=centre`): `{state['bbox_sheet']}`")
    if state.get("zoom_sheet"):
        lines.append(f"- Zoom contact sheet: `{state['zoom_sheet']}`")

    best_score = state.get("best_score", 0.0)
    best_pass = state.get("best_pass", False)
    lines.extend(["", f"## Best Gate State (`score={best_score:.4f}`, `pass={best_pass}`)"])
    best_report = state.get("best_report") or {}
    metrics = best_report.get("metrics") or {}
    thresholds = best_report.get("thresholds") or {}
    if metrics:
        lines.extend(["", "| Metric | Value | Threshold |", "| :--- | :---: | :---: |"])
        for key, direction, thresh_key, _ in PARETO_METRICS:
            if key == "audio_onset_lift" and metrics.get(key) is None:
                continue
            op = ">=" if direction == "higher" else "<="
            lines.append(f"| `{key}` | {metrics.get(key)} | {op} {thresholds.get(thresh_key)} |")

    if isinstance(best_report.get("inspect_3d"), dict):
        i3d = best_report["inspect_3d"]
        im = i3d.get("mesh") or {}
        lines.extend([
            "",
            "## 3D Structural Gate",
            f"- `inspect_3d`: `{'PASS' if i3d.get('pass') else 'FAIL'}` | `renderer={im.get('renderer')}` | `triangles={im.get('triangles')}` | `drawCalls={im.get('drawCalls')}` | `nanVertices={im.get('nanVertices')}`",
        ])

    ho = best_report.get("holdout")
    lines.extend(["", "## Holdout Gate"])
    if isinstance(ho, dict) and ho.get("count"):
        lines.append(f"- Private holdout frames (`{ho.get('count')}` withheld): `{'PASS' if ho.get('pass') else 'FAIL (details withheld)'}`")
    else:
        lines.append("- Private holdout frames: `disabled`")

    human_fb = state.get("human_feedback") or []
    if human_fb:
        lines.extend(["", f"## Human Pinned Feedback ({len(human_fb)} open)"])
        lines.extend(f"- #{note.get('id')}: {note.get('text')}" for note in human_fb)
        lines.append("- Rule: address these notes in your HTML/JS code; do NOT edit `.feedback.md` or `.params.json`.")

    failed = best_report.get("failed_checks") or state.get("best_failed_checks") or []
    if failed:
        lines.extend(["", "- Failed checks:", *(f"  - {chk}" for chk in failed)])

    lines.extend(["", "## Last Attempt Feedback", f"- {state.get('last_feedback', 'baseline evaluated')}"])

    forbidden = state.get("forbidden") or []
    if forbidden:
        lines.extend(["", "## Dead Ends (Do Not Repeat)"])
        for dead in forbidden[-25:]:
            lines.append(f"- iter {dead.get('iter')} (`{dead.get('tier', 'base')}`, `{dead.get('reason')}`): {dead.get('detail')}")

    history = state.get("history") or []
    if history:
        lines.extend([
            "",
            "## Zero-Loss Attempt Ledger",
            "",
            "| Iter | Tier | Kept | Reason | Score | Failed Checks |",
            "| :---: | :---: | :---: | :--- | :---: | :--- |",
        ])
        for row in history:
            fc = "; ".join(row.get("failed_checks") or []) or "none"
            lines.append(
                f"| {row.get('iter')} | {row.get('tier', 'base')} | {row.get('kept')} | "
                f"{row.get('reason')} | {row.get('score'):.4f} | {fc} |"
            )

    _write_atomic(brief_path, "\n".join(lines) + "\n")


def run_worker_bounded(
    cmd_template: str,
    mapping: dict[str, object],
    cwd: Path,
    timeout_sec: float,
    log_path: Path,
) -> dict:
    cmd = format_cmd_template(cmd_template, mapping)
    env = os.environ.copy()
    for key, val in mapping.items():
        env[f"MOTION_FORGE_{key.upper()}"] = str(val)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    timed_out = False
    rc = 1
    with log_path.open("w", encoding="utf-8") as lf:
        proc = subprocess.Popen(
            cmd,
            shell=True,
            cwd=str(cwd),
            env=env,
            stdout=lf,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        try:
            proc.communicate(timeout=timeout_sec)
            rc = int(proc.returncode or 0)
        except subprocess.TimeoutExpired:
            timed_out = True
            rc = 124
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
    return {"ok": (not timed_out and rc == 0), "timed_out": timed_out, "returncode": rc, "log": str(log_path)}


def _run_design_pack_check(html_path: Path, look: str | None) -> tuple[bool, str]:
    dp_script = HERE / "design_pack.py"
    if not dp_script.is_file():
        return False, f"missing design_pack.py at {dp_script}"
    cmd = [sys.executable, str(dp_script), "check", str(html_path)]
    if look:
        cmd.extend(["--look", look])
    cmd.append("--json")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode == 0:
        return True, "pass"
    detail = (proc.stdout or proc.stderr).strip()
    try:
        parsed = json.loads(detail)
        issues = [
            f"{iss.get('check')}: {iss.get('message')}"
            for tgt in parsed.get("targets") or []
            for iss in tgt.get("issues") or []
        ]
        if issues:
            return False, "; ".join(issues[:5])
    except json.JSONDecodeError:
        pass
    return False, detail[:240] or f"exit {proc.returncode}"


def _validate_loop_args(args, mf) -> tuple[float, bool, list[str], list[str]]:
    try:
        deadline_sec = parse_duration_sec(args.deadline)
    except ValueError as exc:
        mf.fail_usage(str(exc))
    for check, msg in (
        (args.max_iters < 1, "--max-iters must be >= 1"),
        (args.plateau_iters < 1, "--plateau-iters must be >= 1"),
        (args.worker_timeout <= 0, "--worker-timeout must be > 0"),
        (args.step_up_after < 1, "--step-up-after must be >= 1"),
        (args.wobble_runs < 1, "--wobble-runs must be >= 1"),
        (args.wobble_tol < 0, "--wobble-tol must be >= 0"),
        (args.holdout_stride < 0, "--holdout-stride must be >= 0"),
        (args.target_score is not None and not (0.0 <= args.target_score <= 1.0), "--target-score must be in [0.0, 1.0]"),
    ):
        if check:
            mf.fail_usage(msg)
    use_inspect_3d = bool(
        getattr(args, "inspect_3d", False)
        or getattr(args, "max_triangles", None) is not None
        or getattr(args, "max_draw_calls", None) is not None
    )
    inspect_views = [v.strip() for v in str(getattr(args, "inspect_views", "front,right,top,iso")).split(",") if v.strip()]
    inspect_modes = [m.strip() for m in str(getattr(args, "inspect_mode", "shaded,normals")).split(",") if m.strip()]
    if use_inspect_3d:
        if not inspect_views or any(v not in mf.VALID_INSPECT_VIEWS for v in inspect_views):
            mf.fail_usage(f"--inspect-views entries must be in {','.join(mf.VALID_INSPECT_VIEWS)}")
        if not inspect_modes or any(m not in mf.VALID_INSPECT_MODES for m in inspect_modes):
            mf.fail_usage(f"--inspect-mode entries must be in {','.join(mf.VALID_INSPECT_MODES)}")
    return deadline_sec, use_inspect_3d, inspect_views, inspect_modes


def _eval_target(
    args, mf, stage_dir: Path, holdout_indices: list[int], params_path: Path | None,
    use_inspect_3d: bool, inspect_views: list[str], inspect_modes: list[str],
    cand_html: Path, sheet_out: Path | None, inspect_dir: Path | None = None,
) -> tuple[bool, float, list[str], dict | None, str | None]:
    try:
        rep = mf.evaluate_stage(
            stage_dir, html=str(cand_html), fps=args.fps, selector=args.selector,
            scroll=args.scroll, scroll_max_px=args.scroll_max_px,
            max_aspect_mae=args.max_aspect_mae, max_center_err=args.max_center_err,
            max_palette_err=args.max_palette_err, min_iou=args.min_iou,
            max_pixel_mae=args.max_pixel_mae, require_pixels=getattr(args, "require_pixels", False),
            max_velocity_mae=args.max_velocity_mae, check_audio_sync=args.check_audio_sync,
            min_audio_onset_lift=args.min_audio_onset_lift, audio_lag_frames=args.audio_lag_frames,
            holdout_indices=holdout_indices or None, params_path=params_path,
            check_loop=args.check_loop, max_loop_seam=args.max_loop_seam,
            no_check_determinism=args.no_check_determinism, max_determinism_mae=args.max_determinism_mae,
            period_sec=args.period_sec, sheet=str(sheet_out) if sheet_out is not None else None,
            raise_on_capture_error=True,
        )
    except mf.CaptureError as exc:
        return False, 0.0, [f"capture_error: {exc}"], None, str(exc)

    ok, score, failed = bool(rep["pass"]), float(rep["score"]), list(rep.get("failed_checks") or [])

    def apply_penalty(extra: list[str]) -> None:
        nonlocal ok, score
        ok = False
        failed.extend(extra)
        score = round(score * 0.85, 4)
        rep.update({"pass": False, "failed_checks": failed, "score": score})

    if args.design_pack_check:
        dp_ok, dp_msg = _run_design_pack_check(cand_html, args.look)
        rep["design_pack_check"] = {"pass": dp_ok, "message": dp_msg}
        if not dp_ok:
            apply_penalty([f"design_pack_check: {dp_msg}"])

    if use_inspect_3d:
        cm = contextlib.nullcontext(inspect_dir) if inspect_dir is not None else tempfile.TemporaryDirectory()
        try:
            with cm as insp_out:
                insp_rep = mf.inspect_target(
                    str(cand_html), Path(insp_out), views=inspect_views, modes=inspect_modes,
                    t_sec=float(getattr(args, "inspect_t", 0.0)), selector=args.selector or "#stage",
                    max_triangles=getattr(args, "max_triangles", None),
                    max_draw_calls=getattr(args, "max_draw_calls", None),
                    params_path=params_path, raise_on_capture_error=True,
                )
        except mf.CaptureError as exc:
            return False, 0.0, [f"inspect_3d capture_error: {exc}"], rep, str(exc)
        rep["inspect_3d"] = {
            "pass": bool(insp_rep["pass"]),
            "failed_checks": list(insp_rep.get("failed_checks") or []),
            "mesh": insp_rep.get("mesh"),
        }
        if not insp_rep["pass"]:
            apply_penalty([f"inspect_3d: {chk}" for chk in insp_rep.get("failed_checks") or []])
    return ok, score, failed, rep, None


def _active_tier(args, consecutive_fails: int) -> str:
    return "step_up" if (args.step_up_worker and consecutive_fails >= args.step_up_after) else "base"


def _is_passing_done(args, best_pass: bool, best_score: float) -> bool:
    return bool(best_pass and (best_score >= args.target_score if args.target_score is not None else not args.keep_going))


def _evaluate_candidate(
    it: int, args, w_res: dict, changed: bool, iter_diff: Path, iter_inspect_dir: Path | None,
    eval_target, cand_html: Path, best_report: dict | None, best_pass: bool, best_score: float,
    best_ho_metrics: dict | None, best_ho_pass: bool | None, wobble_spreads: dict[str, float],
) -> tuple[bool, str, bool, float, list[str], dict | None, bool | None, dict | None, str]:
    if not w_res["ok"]:
        reason = "worker_timeout" if w_res["timed_out"] else "worker_failed"
        msg = f"iter {it}: {reason} (exit {w_res['returncode']}), reverted to best {best_score:.4f}"
        return False, reason, False, 0.0, [f"{reason}: returncode={w_res['returncode']} (see {w_res['log']})"], None, None, None, msg
    if not changed:
        return False, "no_change", False, best_score, ["worker produced no changes in tracked files"], None, None, None, f"iter {it}: no changes written to tracked files"

    cand_pass, cand_score, cand_failed, cand_rep, cap_err = eval_target(cand_html, iter_diff, inspect_dir=iter_inspect_dir)
    if cap_err is not None:
        return False, "capture_error", cand_pass, cand_score, cand_failed, cand_rep, None, None, f"iter {it}: capture_error ({cap_err[:180]}), reverted"

    cand_ho_pass, cand_ho_metrics = _extract_holdout(cand_rep)
    regressions = [] if args.allow_tradeoffs else check_pareto_regression(best_report, cand_rep, best_pass, cand_pass, wobble_spreads)
    ho_regs = check_holdout_regression(best_ho_metrics, cand_ho_metrics, best_ho_pass, cand_ho_pass, cand_pass, best_pass)
    regressions.extend(ho_regs)

    improved = cand_score > best_score + 1e-6 and (not best_pass or cand_pass)
    would_keep = (cand_pass and not best_pass) or improved
    if regressions and would_keep:
        reason = "holdout_regression" if ho_regs and len(ho_regs) == len(regressions) else "pareto_regression"
        cand_failed.extend(regressions)
        return False, reason, cand_pass, cand_score, cand_failed, cand_rep, cand_ho_pass, cand_ho_metrics, f"iter {it}: {regressions[0]}, reverted"
    if would_keep:
        reason = "passed" if cand_pass else "improved"
        return True, reason, cand_pass, cand_score, cand_failed, cand_rep, cand_ho_pass, cand_ho_metrics, f"iter {it}: {reason} score={cand_score:.4f} (pass={cand_pass})"
    msg = f"iter {it}: score={cand_score:.4f} did not beat best {best_score:.4f} (pass={cand_pass}), reverted"
    return False, "no_improvement", cand_pass, cand_score, cand_failed, cand_rep, cand_ho_pass, cand_ho_metrics, msg


def run_loop(args, mf) -> int:
    deadline_sec, use_inspect_3d, inspect_views, inspect_modes = _validate_loop_args(args, mf)
    stage_dir = Path(args.stage).resolve()
    trace_path = stage_dir / "trace.json"
    if not trace_path.is_file():
        mf.fail_usage(f"{trace_path} missing — run `extract` first")
    trace_data = json.loads(trace_path.read_text(encoding="utf-8"))

    html_path = Path(args.html).resolve()
    try:
        project_root, rel_paths = discover_editable_files(html_path, args.files or [])
    except ValueError as exc:
        mf.fail_usage(str(exc))
    html_rel = html_path.relative_to(project_root)

    feedback_arg = getattr(args, "feedback", None)
    feedback_path = Path(feedback_arg).resolve() if feedback_arg else mf.resolve_feedback_path(html_path)
    params_path = mf.resolve_params_path(str(html_path), getattr(args, "params", None))

    run_dir = Path(args.out).resolve() if args.out else (project_root / ".motion-loop").resolve()
    best_snapshot, candidate_dir, worker_stage_dir = run_dir / "best_snapshot", run_dir / "candidate", run_dir / "worker_stage"
    state_path, brief_path, ledger_path = run_dir / "state.json", run_dir / "brief.md", run_dir / "ledger.jsonl"
    latest_diff, latest_inspect, private_eval_path = run_dir / "latest_diff.jpg", run_dir / "latest_inspect.jpg", run_dir / ".private_eval.json"

    holdout_indices: list[int] = []
    wobble_spreads: dict[str, float] = {}
    history: list[dict] = []
    forbidden: list[dict] = []
    consecutive_fails = plateau_count = 0
    prior_elapsed = 0.0
    best_holdout_pass: bool | None = None
    best_holdout_metrics: dict | None = None

    if args.resume:
        if not state_path.is_file() or not private_eval_path.is_file() or not best_snapshot.is_dir():
            mf.fail_usage("--resume requires existing state.json, .private_eval.json, and best_snapshot/ in -o/--out")
        prev_state = json.loads(state_path.read_text(encoding="utf-8"))
        priv_data = json.loads(private_eval_path.read_text(encoding="utf-8"))
        if priv_data.get("real_stage"):
            stage_dir = Path(priv_data["real_stage"]).resolve()
            trace_data = json.loads((stage_dir / "trace.json").read_text(encoding="utf-8"))
        holdout_indices = [int(i) for i in (priv_data.get("holdout_indices") or [])]
        wobble_spreads = {str(k): float(v) for k, v in (priv_data.get("wobble_spreads") or {}).items()}
        best_holdout_pass, best_holdout_metrics = priv_data.get("best_holdout_pass"), priv_data.get("best_holdout_metrics")
        history, forbidden = list(prev_state.get("history") or []), list(prev_state.get("forbidden") or [])
        consecutive_fails = int(prev_state.get("consecutive_fails") or 0)
        prior_status = str(prev_state.get("status") or "")
        plateau_count = 0 if prior_status in {"plateau", "deadline_reached", "max_iters"} else int(prev_state.get("plateau_count") or 0)
        prior_elapsed = float((prev_state.get("clock") or {}).get("elapsed_sec") or 0.0)
        _snapshot_files(best_snapshot, project_root, rel_paths)
    else:
        shutil.rmtree(best_snapshot, ignore_errors=True)
        shutil.rmtree(worker_stage_dir, ignore_errors=True)
        if ledger_path.exists():
            ledger_path.unlink()
        _snapshot_files(project_root, best_snapshot, rel_paths)
        holdout_indices = _select_holdout_indices(len(trace_data.get("series") or []), args.holdout_stride)

    worker_stage_info = _build_worker_stage(stage_dir, trace_data, holdout_indices, worker_stage_dir, mf)

    def eval_target(cand_html: Path, sheet_out: Path | None, inspect_dir: Path | None = None):
        return _eval_target(
            args, mf, stage_dir, holdout_indices, params_path,
            use_inspect_3d, inspect_views, inspect_modes, cand_html, sheet_out, inspect_dir,
        )

    def save_private() -> None:
        _write_atomic(private_eval_path, json.dumps({
            "real_stage": str(stage_dir), "holdout_indices": holdout_indices,
            "wobble_spreads": wobble_spreads, "best_holdout_pass": best_holdout_pass,
            "best_holdout_metrics": best_holdout_metrics,
        }, indent=2) + "\n")
        os.chmod(private_eval_path, 0o600)

    state: dict = {
        "schema": "motion-forge.loop.v1",
        "stage": str(worker_stage_info["stage"]),
        "sheet": str(worker_stage_info["sheet"]),
        "project_root": str(project_root),
        "html": str(html_path),
        "tracked_files": [rp.as_posix() for rp in rel_paths],
        "scroll": bool(args.scroll),
        "deadline_sec": deadline_sec,
        "max_iters": args.max_iters,
        "plateau_iters": args.plateau_iters,
        "target_score": args.target_score,
        "keep_going": bool(args.keep_going),
        "allow_tradeoffs": bool(args.allow_tradeoffs),
        "holdout_count": len(holdout_indices),
        "heroes": worker_stage_info["heroes"],
        "zooms": worker_stage_info.get("zooms") or [],
        "zooms_dir": str(worker_stage_info["zooms_dir"]) if worker_stage_info.get("zooms_dir") else None,
        "bbox_sheet": str(worker_stage_info["bbox_sheet"]) if worker_stage_info.get("bbox_sheet") else None,
        "zoom_sheet": str(worker_stage_info["zoom_sheet"]) if worker_stage_info.get("zoom_sheet") else None,
        "history": history,
        "candidate_dir": str(candidate_dir),
        "candidate_html": str(candidate_dir / html_rel),
    }

    def sync_state(iter_num: int, elapsed: float, remaining: float) -> None:
        state.update({
            "status": status, "wobble_spreads": wobble_spreads,
            "active_tier": _active_tier(args, consecutive_fails),
            "consecutive_fails": consecutive_fails, "baseline_pass": base_pass, "baseline_score": base_score,
            "best_pass": best_pass, "best_score": best_score, "best_failed_checks": best_failed,
            "best_report": _sanitize_report_for_worker(best_report),
            "latest_diff": _file_str_or(latest_diff), "latest_inspect": _file_str_or(latest_inspect),
            "params_file": str(params_path) if params_path is not None else None,
            "feedback_file": _file_str_or(feedback_path),
            "human_feedback": mf.parse_feedback_file(feedback_path)["open"],
            "forbidden": forbidden, "last_feedback": last_feedback, "plateau_count": plateau_count,
            "clock": {
                "iter": iter_num, "elapsed_sec": round(prior_elapsed + elapsed, 2),
                "remaining_sec": round(max(0.0, remaining), 2), "deadline_sec": deadline_sec,
            },
        })

    loop_t0 = time.monotonic()
    status = "running"

    try:
        _prepare_candidate_dir(project_root, best_snapshot, candidate_dir, run_dir, rel_paths)
        if args.resume:
            base_pass, base_score = bool(prev_state.get("baseline_pass")), float(prev_state.get("baseline_score") or 0.0)
            best_pass, best_score = bool(prev_state.get("best_pass")), float(prev_state.get("best_score") or 0.0)
            best_failed = list(prev_state.get("best_failed_checks") or [])
            best_report = prev_state.get("best_report")
            last_feedback = str(prev_state.get("last_feedback") or "resumed from best snapshot")
            wobble_exceeded = False
        else:
            base_diff = run_dir / "iter_000_diff.jpg"
            base_inspect_dir = (run_dir / "inspect_000") if use_inspect_3d else None
            base_pass, base_score, base_failed, base_rep, base_err, wobble_spreads, wobble_exceeded = _run_wobble_check(
                lambda h, s_out: eval_target(h, s_out, inspect_dir=base_inspect_dir if s_out is not None else None),
                candidate_dir / html_rel, base_diff, args.wobble_runs, args.wobble_tol,
            )
            _copy_if_file(base_diff, latest_diff)
            if base_inspect_dir is not None:
                _copy_if_file(base_inspect_dir / "inspect_sheet.jpg", latest_inspect)
            best_pass, best_score, best_failed, best_report = base_pass, base_score, base_failed, base_rep
            best_holdout_pass, best_holdout_metrics = _extract_holdout(base_rep)
            last_feedback = f"baseline evaluated: pass={best_pass}, score={best_score:.4f}" + (f", err={base_err}" if base_err else "")
            save_private()

        if wobble_exceeded:
            status, last_feedback = "wobble_exceeded", f"baseline wobble exceeded tol={args.wobble_tol}: {wobble_spreads}"
            _write_atomic(ledger_path, "")
        elif _is_passing_done(args, best_pass, best_score):
            status = "already_passing"
            if not ledger_path.exists():
                _write_atomic(ledger_path, "")
        else:
            files_str = " ".join(rp.as_posix() for rp in rel_paths)
            for it in range(len(history) + 1, args.max_iters + 1):
                elapsed = time.monotonic() - loop_t0
                remaining = max(0.0, deadline_sec - elapsed)
                if remaining <= 0.0:
                    status = "deadline_reached"
                    break

                active_tier = _active_tier(args, consecutive_fails)
                worker_cmd = args.step_up_worker if active_tier == "step_up" else args.worker
                _prepare_candidate_dir(project_root, best_snapshot, candidate_dir, run_dir, rel_paths)
                cand_html = candidate_dir / html_rel
                sync_state(it, elapsed, remaining)
                write_critique_packet(run_dir, state, brief_path, state_path)

                before_hashes = _file_hashes(candidate_dir, rel_paths)
                mapping: dict[str, object] = {
                    "work_dir": str(candidate_dir), "html": str(cand_html),
                    "brief": str(brief_path), "state": str(state_path), "diff": str(latest_diff),
                    "inspect_sheet": _file_str_or(latest_inspect, ""), "feedback": _file_str_or(feedback_path, ""),
                    "params": str(params_path) if params_path is not None else "",
                    "stage": str(worker_stage_info["stage"]), "trace": str(worker_stage_info["trace"]),
                    "sheet": str(worker_stage_info["sheet"]), "heroes_dir": str(worker_stage_info["heroes_dir"]),
                    "zooms_dir": str(worker_stage_info.get("zooms_dir") or ""),
                    "bbox_sheet": str(worker_stage_info.get("bbox_sheet") or ""),
                    "zoom_sheet": str(worker_stage_info.get("zoom_sheet") or ""),
                    "iter": it, "tier": active_tier, "best_score": f"{best_score:.4f}",
                    "elapsed_sec": f"{prior_elapsed + elapsed:.2f}", "remaining_sec": f"{remaining:.2f}",
                    "deadline_sec": f"{deadline_sec:.2f}", "files": files_str,
                }
                w_res = run_worker_bounded(
                    worker_cmd, mapping, candidate_dir, min(args.worker_timeout, remaining),
                    run_dir / f"worker_{it:03d}.log",
                )
                changed = _file_hashes(candidate_dir, rel_paths) != before_hashes
                iter_diff = run_dir / f"iter_{it:03d}_diff.jpg"
                iter_inspect_dir = (run_dir / f"inspect_{it:03d}") if use_inspect_3d else None
                kept, reason, cand_pass, cand_score, cand_failed, cand_rep, cand_ho_pass, cand_ho_metrics, last_feedback = _evaluate_candidate(
                    it, args, w_res, changed, iter_diff, iter_inspect_dir, eval_target, cand_html,
                    best_report, best_pass, best_score, best_holdout_metrics, best_holdout_pass, wobble_spreads,
                )

                if kept:
                    _snapshot_files(candidate_dir, best_snapshot, rel_paths)
                    _snapshot_files(candidate_dir, project_root, rel_paths)
                    _copy_if_file(iter_diff, latest_diff)
                    if iter_inspect_dir is not None:
                        _copy_if_file(iter_inspect_dir / "inspect_sheet.jpg", latest_inspect)
                    best_pass, best_score, best_failed, best_report = cand_pass, cand_score, cand_failed, cand_rep
                    best_holdout_pass, best_holdout_metrics = cand_ho_pass, cand_ho_metrics
                    plateau_count = consecutive_fails = 0
                    save_private()
                else:
                    plateau_count += 1
                    consecutive_fails += 1
                    forbidden.append({"iter": it, "tier": active_tier, "reason": reason, "score": round(cand_score, 4), "detail": last_feedback})

                rec: dict[str, object] = {
                    "iter": it, "tier": active_tier, "kept": kept, "reason": reason,
                    "score": round(cand_score, 4), "pass": cand_pass, "failed_checks": cand_failed,
                    "elapsed_sec": round(prior_elapsed + (time.monotonic() - loop_t0), 2),
                }
                if holdout_indices:
                    rec["holdout_pass"] = cand_ho_pass
                history.append(rec)
                _write_atomic(ledger_path, "\n".join(json.dumps(r) for r in history) + "\n")

                if _is_passing_done(args, best_pass, best_score):
                    status = "target_reached" if args.target_score is not None else "passed"
                    break
                if plateau_count >= args.plateau_iters:
                    status = "plateau"
                    break
                if (time.monotonic() - loop_t0) >= deadline_sec:
                    status = "deadline_reached"
                    break

            if status == "running":
                status = "max_iters"
    finally:
        shutil.rmtree(candidate_dir, ignore_errors=True)

    run_elapsed = round(time.monotonic() - loop_t0, 2)
    final_elapsed = round(prior_elapsed + run_elapsed, 2)
    final_ok = bool(status != "wobble_exceeded" and best_pass and (args.target_score is None or best_score >= args.target_score))
    sync_state(len(history), run_elapsed, deadline_sec - run_elapsed)
    write_critique_packet(run_dir, state, brief_path, state_path)

    summary = {
        "ok": final_ok, "status": status, "iterations": len(history), "elapsed_sec": final_elapsed,
        "baseline_score": base_score, "best_score": best_score, "best_pass": best_pass,
        "holdout_count": len(holdout_indices), "best_holdout_pass": best_holdout_pass,
        "wobble_spreads": wobble_spreads, "forbidden": forbidden,
        "run_dir": str(run_dir), "brief": str(brief_path), "state": str(state_path), "ledger": str(ledger_path),
        "latest_diff": state["latest_diff"], "latest_inspect": state["latest_inspect"],
        "params_file": state["params_file"], "feedback_file": state["feedback_file"], "history": history,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"loop  status={status}  iters={len(history)}  elapsed={final_elapsed:.1f}s  score {base_score:.4f} -> {best_score:.4f}  pass={best_pass}")
        print(f"  brief={brief_path}  state={state_path}")
    return 0 if final_ok else 1
