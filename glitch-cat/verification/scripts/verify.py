#!/usr/bin/env python3
"""verification — Verification Stack runner, hands-and-eyes CDP gate, differential oracle, and repo forge.

Carries the full stack: multi-surface verification (web CDP + ARIA, CLI, HTTP),
pixel diff, Storybook state crawl, Sentry live checks, immutable git-ref passes,
flake detection, differential oracles, mutation control, diff-fired check selection,
incident replay, 8-stage stack audit, and forge/maintain project skill lifecycle.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "modules"))
import cdp_lite

from verify_common import (
    EXIT_PASS,
    EXIT_FAIL,
    EXIT_USAGE,
    EXIT_DEPENDENCY,
    EXIT_UNCONFIGURED,
    QUESTIONS,
    Dependency,
    _json_line,
    init_config,
    is_loopback_url,
    guard_target_url,
    git_head_info,
    build_attestation,
)
from pixels import _write_png, _decode_png, compare_pixels
from surface_web import (
    Eyes,
    _parse_viewport,
    _ms,
    _step_label,
    probe,
    storybook_states,
)
from surface_cli import run_cli_surface, run_http_surface
from observability import sentry_errors, _resolve_token, doctor
from differential import diff_oracle
from stack_ops import (
    load_pass_from_ref,
    run_repeated,
    affected_checks,
    replay_incidents,
    audit_stack,
)
from verify_forge import (
    SURFACE_TOOLS,
    HARNESS_ROOTS,
    PROTECTED_PARTS,
    PROTECTED_SUFFIXES,
    ROUTE_GLOBS,
    API_PATTERNS,
    SCAN_SUFFIXES,
    REQUIRED_SKILL_HEADINGS,
    _slug,
    _title,
    _rel,
    _json_or,
    _pkg,
    _deps,
    _pyproject,
    _requirements,
    _detect_surfaces,
    _detect_run,
    _detect_drivers,
    _detect_harness,
    _routes,
    _endpoints,
    _commands,
    _tool_present,
    interview_repo,
    _surface_names,
    _render_feature_page,
    _render_features_index,
    _doctor_requirement,
    _render_skill,
    _render_tree,
    adoption_line,
    adopt,
    forge,
    maintain_skill,
)
from verify_control import (
    _sha256,
    _guard_target,
    control,
)
import common as gate_common
from commit_gate import check_commit
from review_brief import build_review_brief


def load_pass(path: Path) -> dict:
    """Load a pass.json artifact from disk."""
    if not path.exists():
        raise Dependency(f"no pass file at {path} — run `verify.py init --out {path.parent}` first")
    return json.loads(path.read_text())


def _unanswered(config: dict) -> list[str]:
    """Identify missing configuration answers across web, CLI, or HTTP surfaces."""
    gaps = []
    has_web = bool((config.get("api") or {}).get("url"))
    has_cli = "cli" in config
    has_http = "http" in config

    if (has_cli or has_http) and not has_web:
        if has_cli:
            cli_cfg = config.get("cli") or {}
            if not cli_cfg.get("command"):
                gaps.append("cli.command — CLI command to verify")
            expect_keys = ("expect_exit", "expect_stdout", "expect_stderr", "expect_regex", "expect_json", "expect_files")
            if not any(k in cli_cfg and cli_cfg[k] not in ("", None, [], {}) for k in expect_keys):
                gaps.append("cli.expect — observable CLI exit code, stdout, JSON, or file proof")
        if has_http:
            http_cfg = config.get("http") or {}
            if not http_cfg.get("url"):
                gaps.append("http.url — HTTP endpoint to verify")
            expect_keys = ("expect_status", "expect_body", "expect_headers", "expect_json")
            if not any(k in http_cfg and http_cfg[k] not in ("", None, [], {}) for k in expect_keys):
                gaps.append("http.expect — expected HTTP status, headers, or body")
        return gaps

    if not has_web:
        gaps.append("api.url — question 1: which journey, on which viewport?")
    if not config.get("journey"):
        gaps.append("journey — question 1: the steps a person performs")
    expect = config.get("expect") or {}
    if not expect.get("text") and not expect.get("requests") and not expect.get("eval"):
        gaps.append("expect — questions 2 and 3: what proves it worked, on screen and behind it")
    if not (config.get("pixels") or {}).get("baseline"):
        gaps.append("pixels.baseline — question 4: which pixels must not move")
    sentry = (config.get("errors") or {}).get("sentry") or {}
    if not (sentry.get("org") and sentry.get("project")):
        gaps.append("errors.sentry — question 5: which real-user error do we watch")
    return gaps


def run_pass(config: dict, only: list[str] | None = None, port: int = 9222,
             out_dir: Path | None = None, allow_remote: bool = False,
             pass_source: dict | None = None, pass_label: str = ".verify/pass.json",
             repo: Path | None = None) -> dict:
    """Execute configured verification layers and emit verify.json evidence."""
    artifacts = Path(config.get("artifacts", ".verify/artifacts"))
    if out_dir:
        artifacts = out_dir
    api = config.get("api", {})
    expect = config.get("expect", {})
    layers: dict[str, dict] = {}

    has_web = bool(api.get("url"))
    has_cli = bool(config.get("cli"))
    has_http = bool(config.get("http"))
    has_pixels = bool((config.get("pixels") or {}).get("baseline"))
    has_states = bool((config.get("states") or {}).get("storybook"))
    has_errors = bool(((config.get("errors") or {}).get("sentry") or {}).get("org"))

    if only:
        wanted = set(only)
    elif (has_cli or has_http) and not (has_web or has_pixels or has_states):
        wanted = set()
        if has_cli:
            wanted.add("cli")
        if has_http:
            wanted.add("http")
        if has_errors:
            wanted.add("errors")
    else:
        wanted = {"hands", "eyes", "pixels", "states", "errors"}
        if has_cli:
            wanted.add("cli")
        if has_http:
            wanted.add("http")

    shot = artifacts / f"{config.get('name', 'pass')}-after.png"
    aria_path_raw = api.get("aria_snapshot")
    aria_path = Path(aria_path_raw) if aria_path_raw else None
    if "hands" in wanted or "eyes" in wanted:
        try:
            probe_report = probe(
                api.get("url", ""), viewport=api.get("viewport"), settle_ms=api.get("settle_ms", 800),
                journey=config.get("journey"), expect=expect, screenshot=shot, port=port,
                aria_snapshot=aria_path, allow_remote=allow_remote,
            )
            hands_layer = probe_report.get("hands") or {
                "layer": "hands", "status": "pass", "steps": len(probe_report.get("journey") or []),
                "problems": [],
            }
            if "hands" in wanted:
                layers["hands"] = hands_layer
            if "eyes" in wanted or "hands" not in wanted:
                layers["eyes"] = probe_report
        except Dependency as exc:
            err_layer = {"layer": "eyes", "status": "error", "detail": str(exc), "problems": []}
            if "hands" in wanted:
                layers["hands"] = {"layer": "hands", "status": "error", "detail": str(exc), "problems": []}
            if "eyes" in wanted or "hands" not in wanted:
                layers["eyes"] = err_layer

    if "cli" in wanted:
        layers["cli"] = run_cli_surface(config.get("cli") or {}, cwd=repo)

    if "http" in wanted:
        try:
            layers["http"] = run_http_surface(config.get("http") or {}, allow_remote=allow_remote)
        except Dependency as exc:
            layers["http"] = {"layer": "http", "status": "error", "detail": str(exc), "problems": []}

    if "pixels" in wanted:
        pixels = config.get("pixels", {})
        raw_baseline = pixels.get("baseline") or ""
        baseline = Path(raw_baseline)
        if raw_baseline and baseline.is_file() and shot.exists():
            try:
                layers["pixels"] = {"layer": "pixels", **compare_pixels(
                    baseline, shot, tolerance=pixels.get("tolerance", 8),
                    max_changed=pixels.get("max_changed", 0.0),
                    diff_out=artifacts / f"{config.get('name', 'pass')}-diff.png",
                )}
            except Dependency as exc:
                layers["pixels"] = {"layer": "pixels", "status": "error", "detail": str(exc)}
        else:
            layers["pixels"] = {"layer": "pixels", "status": "skip",
                                "detail": f"no baseline at {raw_baseline or '(unset)'}"
                                if not (raw_baseline and baseline.is_file())
                                else "no screenshot produced by the eyes layer"}

    if "states" in wanted:
        states = config.get("states", {})
        if states.get("storybook"):
            try:
                layers["states"] = storybook_states(
                    states["storybook"], prefix=states.get("filter", ""),
                    limit=states.get("max_stories", 30),
                    screenshot_dir=artifacts / "states" if states.get("screenshots", True) else None,
                    port=port, allow_remote=allow_remote,
                )
            except Dependency as exc:
                layers["states"] = {"layer": "states", "status": "error", "detail": str(exc)}
        else:
            layers["states"] = {"layer": "states", "status": "skip", "detail": "no storybook configured"}

    if "errors" in wanted:
        sentry = config.get("errors", {}).get("sentry", {})
        if sentry.get("org") and sentry.get("project"):
            layers["errors"] = sentry_errors(
                sentry["org"], sentry["project"], stats_period=sentry.get("stats_period", "24h"),
                query=sentry.get("query", "is:unresolved"), max_issues=sentry.get("max_issues", 0),
            )
        else:
            layers["errors"] = {"layer": "errors", "status": "skip", "detail": "no sentry project configured"}

    failed = [name for name, layer in layers.items() if layer.get("status") == "fail"]
    errored = [name for name, layer in layers.items() if layer.get("status") == "error"]
    skipped = [name for name, layer in layers.items() if layer.get("status") == "skip"]
    unconfigured = [name for name, layer in layers.items() if layer.get("status") == "unconfigured"]

    verdict = "pass" if not failed and not errored else "fail"
    if verdict == "fail" and errored and not failed:
        exit_code = EXIT_DEPENDENCY
    elif verdict == "pass" and all(layer.get("status") in ("skip", "unconfigured")
                                   for layer in layers.values()):
        verdict, exit_code = "unconfigured", EXIT_UNCONFIGURED
    else:
        exit_code = EXIT_PASS if verdict == "pass" else EXIT_FAIL

    unanswered = _unanswered(config)
    gate_full = not unanswered and not unconfigured and not skipped
    attestation = build_attestation(verdict, config, pass_label, repo=repo)
    tree_sha = gate_common.git_tree_sha(repo or Path.cwd(), mode="auto")

    report = {
        "schema": gate_common.SCHEMA_VERSION,
        "name": config.get("name", "pass"),
        "url": api.get("url") or (config.get("http") or {}).get("url"),
        "viewport": api.get("viewport"),
        "verdict": verdict,
        "gate": "full" if gate_full else "partial",
        "exit": exit_code,
        "treeSha": tree_sha,
        "failed": failed + errored,
        "skipped": skipped,
        "unconfigured": unconfigured,
        "unanswered": unanswered,
        "layers": layers,
        "attestation": attestation,
        "artifacts": str(artifacts),
    }
    if pass_source is not None:
        report["pass_source"] = pass_source
    artifacts.mkdir(parents=True, exist_ok=True)
    (artifacts / "verify.json").write_text(json.dumps(report, indent=2, sort_keys=True))
    return report


def format_report(report: dict) -> str:
    """Format verify.json summary for human-readable terminal output."""
    badge = {
        "pass": "PASS", "fail": "FAIL", "flaky": "FLAKY",
        "skip": "SKIP", "error": "ERROR", "unconfigured": "NOT CONFIGURED",
    }
    open_count = len(report.get("unanswered", [])) + len(report.get("unconfigured", []))
    gate = "" if report.get("gate", "full") == "full" else f" (partial gate: {open_count} open)"
    lines = [f"{badge.get(report['verdict'], report['verdict'])}  {report['name']}  {report.get('url') or ''}{gate}"]
    for name, layer in report.get("layers", {}).items():
        lines.append(f"  [{badge.get(layer.get('status'), '?'):>4}] {name:<7} {layer.get('detail', '')}")
        for problem in layer.get("problems", [])[:5]:
            lines.append(f"           {problem.get('kind')}: {problem.get('text')}")
        for story in [s for s in layer.get("stories", []) if s.get("status") != "pass"][:5]:
            lines.append(f"           story {story['id']}: {story['detail']}")
        for issue in layer.get("issues", [])[:3]:
            lines.append(f"           sentry: {issue.get('title')} ({issue.get('count')}x)")
    if report.get("unanswered"):
        lines.append("  open questions:")
        for gap in report["unanswered"]:
            lines.append(f"    - {gap}")
    trailer = (report.get("attestation") or {}).get("trailer")
    if trailer:
        lines.append(f"  {trailer}")
    lines.append(f"  artifacts: {report.get('artifacts')}/verify.json")
    return "\n".join(lines)


class _JourneyAction(argparse.Action):
    """Record eyes journey CLI flags in exact command-line invocation order."""

    def __init__(self, option_strings, dest, step_kind=None, **kwargs):
        self.step_kind = step_kind
        super().__init__(option_strings, dest, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        steps = getattr(namespace, "journey_steps", None)
        if steps is None:
            steps = []
            setattr(namespace, "journey_steps", steps)
        if self.step_kind == "click":
            steps.append({"click": values})
        elif self.step_kind == "click_role":
            raw = str(values)
            steps.append({"click": raw if raw.startswith("role=") else f"role={raw}"})
        elif self.step_kind == "fill":
            steps.append({"fill": [values[0], values[1]]})
        elif self.step_kind == "press":
            steps.append({"press": values})
        elif self.step_kind == "wait":
            steps.append({"wait": int(values)})
        elif self.step_kind == "eval":
            steps.append({"eval": values})


def build_parser() -> argparse.ArgumentParser:
    """Build the verify-app CLI parser across all Verification Stack subcommands."""
    common = argparse.ArgumentParser(
        epilog="Exit codes: 0 pass; 1 gate/assertion fail; 2 usage error; 3 dependency down; 4 unconfigured/partial.",
        add_help=False,
    )
    common.add_argument("--port", type=int, default=9222, metavar="PORT")
    common.add_argument("--json", action="store_true")

    parser = argparse.ArgumentParser(
        epilog="Exit codes: 0 pass; 1 gate/assertion fail; 2 usage error; 3 dependency down; 4 unconfigured/partial.",
        prog="verify.py",
        description="Verification Stack runner: hands and eyes, differential oracle, mutation control, diff selection, replay, audit, and forge.",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", parents=[common], help="are all five layers available?").add_argument(
        "--storybook", default=None)
    ask_p = sub.add_parser("ask", parents=[common], help="the five questions a verification gate has to answer")
    ask_p.add_argument("--out", type=Path, default=Path(".verify"))
    ask_p.add_argument("--surface", choices=["web", "cli", "http"], default="web")

    eyes = sub.add_parser("eyes", parents=[common],
                          help="open the app, drive it, and report what the browser did")
    eyes.add_argument("--url", required=True)
    eyes.add_argument("--viewport", default=None)
    eyes.add_argument("--settle", type=int, default=800, metavar="N")
    eyes.add_argument("--click", action=_JourneyAction, step_kind="click", default=argparse.SUPPRESS, metavar="SELECTOR")
    eyes.add_argument("--click-role", action=_JourneyAction, step_kind="click_role", default=argparse.SUPPRESS, metavar="ROLE_SPEC")
    eyes.add_argument("--fill", action=_JourneyAction, step_kind="fill", nargs=2, default=argparse.SUPPRESS, metavar=("SELECTOR", "VALUE"))
    eyes.add_argument("--press", action=_JourneyAction, step_kind="press", default=argparse.SUPPRESS, metavar="KEY")
    eyes.add_argument("--wait", action=_JourneyAction, step_kind="wait", type=int, default=argparse.SUPPRESS, metavar="MS")
    eyes.add_argument("--step-eval", action=_JourneyAction, step_kind="eval", default=argparse.SUPPRESS, metavar="EXPR")
    eyes.add_argument("--expect-text", default=None)
    eyes.add_argument("--expect-eval", action="append", default=[], metavar="EXPR")
    eyes.add_argument("--case-sensitive", action="store_true")
    eyes.add_argument("--expect-request", action="append", default=[], metavar="SUBSTR[:STATUS]")
    eyes.add_argument("--screenshot", type=Path, default=None)
    eyes.add_argument("--aria-snapshot", type=Path, default=None)
    eyes.add_argument("--allow-remote", action="store_true")
    eyes.add_argument("--out", type=Path, default=None)

    pixels = sub.add_parser("pixels", parents=[common], help="compare before and after pixel by pixel")
    pixels.add_argument("--before", type=Path, required=True)
    pixels.add_argument("--after", type=Path, required=True)
    pixels.add_argument("--tolerance", type=int, default=8, metavar="N")
    pixels.add_argument("--max-changed", type=float, default=0.0, metavar="RATIO")
    pixels.add_argument("--diff-out", type=Path, default=None)

    states = sub.add_parser("states", parents=[common], help="walk every Storybook state on its own")
    states.add_argument("--storybook", required=True)
    states.add_argument("--filter", default="")
    states.add_argument("--limit", type=int, default=20, metavar="LIMIT")
    states.add_argument("--fields", default=None, help="Comma-separated story fields to keep in JSON output")
    states.add_argument("--project", default=None, help="Only include states whose id contains this project name")
    states.add_argument("--screenshot-dir", type=Path, default=None)
    states.add_argument("--allow-remote", action="store_true")

    errors = sub.add_parser("errors", parents=[common], help="what real users are hitting right now")
    errors.add_argument("--org", default="")
    errors.add_argument("--project", default="")
    errors.add_argument("--stats-period", default="24h")
    errors.add_argument("--query", default="is:unresolved")
    errors.add_argument("--max-issues", type=int, default=0, metavar="LIMIT")

    run = sub.add_parser("run", parents=[common], help="run the whole gate from a pass file")
    run.add_argument("--pass", dest="pass_file", type=Path, default=Path(".verify/pass.json"))
    run.add_argument("--only", action="append", default=[],
                     choices=["hands", "eyes", "pixels", "states", "errors", "cli", "http"])
    run.add_argument("--out-dir", type=Path, default=None)
    run.add_argument("--from-ref", default=None, metavar="REF")
    run.add_argument("--runs", type=int, default=1, metavar="N")
    run.add_argument("--allow-remote", action="store_true")
    run.add_argument("--repo", type=Path, default=None)

    init = sub.add_parser("init", parents=[common], help="write the five-question skeleton for this app")
    init.add_argument("--out", type=Path, default=Path(".verify"))
    init.add_argument("--surface", choices=["web", "cli", "http"], default="web")

    forge_p = sub.add_parser("forge", parents=[common],
                             help="interview the repo and generate a project-local verification skill")
    forge_p.add_argument("repo", nargs="?", type=Path, default=Path("."))
    forge_p.add_argument("--out", type=Path, default=None)
    forge_p.add_argument("--harness", choices=["auto", "agents", "opencode", "claude"], default="auto")
    forge_p.add_argument("--apply", action="store_true")
    forge_p.add_argument("--adopt", action="store_true",
                         help="append the adoption line to --instructions (requires --apply)")
    forge_p.add_argument("--instructions", type=Path, default=Path("AGENTS.md"),
                         help="instruction file the adoption line goes into (default: AGENTS.md)")

    maintain_p = sub.add_parser("maintain", parents=[common],
                                help="audit a generated verify-<app> skill and feature map for drift")
    maintain_p.add_argument("repo", nargs="?", type=Path, default=Path("."))
    maintain_p.add_argument("--skill-dir", type=Path, default=None)

    control_p = sub.add_parser("control", parents=[common],
                               help="break one feature on purpose and prove the gate catches it")
    control_p.add_argument("--repo", type=Path, default=Path("."))
    control_p.add_argument("--file", dest="target", type=Path, required=True)
    control_p.add_argument("--find", required=True)
    control_p.add_argument("--replace", required=True)
    control_p.add_argument("--pass", dest="pass_file", type=Path, default=Path(".verify/pass.json"))
    control_p.add_argument("--cmd", default=None, help="Run a custom verification command instead of pass.json")
    control_p.add_argument("--reload", dest="reload_cmd", default=None, help="Reload/rebuild command run after mutate and restore")
    control_p.add_argument("--out-dir", type=Path, default=None)
    control_p.add_argument("--dry-run", action="store_true",
                           help="Print the planned mutation and exit without touching any file")

    diff_p = sub.add_parser("diff", parents=[common],
                            help="differential oracle: run old vs new command on identical inputs")
    diff_p.add_argument("--old-cmd", required=True)
    diff_p.add_argument("--new-cmd", required=True)
    diff_p.add_argument("--inputs", type=Path, required=True, help="JSON file of input cases")
    diff_p.add_argument("--normalize", action="append", default=[], metavar="REGEX")
    diff_p.add_argument("--ignore-json-key", action="append", default=[], metavar="KEY")
    diff_p.add_argument("--allowlist", type=Path, default=None, help="JSON map of {case_id: reason}")
    diff_p.add_argument("--timeout", type=float, default=30.0, metavar="SEC")
    diff_p.add_argument("--out", type=Path, default=None)

    aff_p = sub.add_parser("affected", parents=[common],
                           help="select passes and feature pages matching changed files")
    aff_p.add_argument("--repo", type=Path, default=Path("."))
    aff_p.add_argument("--base", default="HEAD")
    aff_p.add_argument("--staged", action="store_true")
    aff_p.add_argument("--files", nargs="*", default=None)
    aff_p.add_argument("--passes-dir", type=Path, default=Path(".verify"))
    aff_p.add_argument("--features-dir", type=Path, default=None)

    rep_p = sub.add_parser("replay", parents=[common],
                           help="replay past incidents against the verification gates to measure recall")
    rep_p.add_argument("--incidents", type=Path, required=True)
    rep_p.add_argument("--repo", type=Path, default=Path("."))
    rep_p.add_argument("--min-recall", type=float, default=1.0, metavar="RATIO")
    rep_p.add_argument("--out", type=Path, default=None)

    audit_p = sub.add_parser("audit", parents=[common],
                             help="audit a repo across all 8 Verification Stack lifecycle stages")
    audit_p.add_argument("repo", nargs="?", type=Path, default=Path("."))

    commit_p = sub.add_parser("check-commit", parents=[common],
                              help="gate commit on fresh passing verify.json matching the git tree")
    commit_p.add_argument("--repo", type=Path, default=Path("."))
    commit_p.add_argument("--verify-json", type=Path, default=None)
    commit_tree = commit_p.add_mutually_exclusive_group()
    commit_tree.add_argument("--staged", action="store_true")
    commit_tree.add_argument("--head", action="store_true")

    brief_p = sub.add_parser("review-brief", parents=[common],
                             help="build a deterministic, transcript-free review brief and .diff file")
    brief_p.add_argument("--repo", type=Path, default=Path("."))
    brief_p.add_argument("--plan", type=Path, required=True)
    brief_p.add_argument("--out", type=Path, required=True)
    brief_p.add_argument("--base", default=None)
    brief_p.add_argument("--logs", type=Path, default=None)
    brief_p.add_argument("--verify-json", type=Path, default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for verify-app."""
    args = build_parser().parse_args(argv)
    try:
        if args.command == "doctor":
            result = doctor(port=args.port, storybook=args.storybook)
            if args.json:
                print(_json_line(result))
            else:
                for name in ("hands", "eyes", "pixels", "states", "errors"):
                    layer = result[name]
                    detail = layer["detail"]
                    detail = json.dumps(detail) if isinstance(detail, dict) else detail
                    print(f"  {'ok  ' if layer['ok'] else 'MISS'} {name:<7} {detail}")
                print(f"  ready: {result['ready']}")
            return EXIT_PASS if result["ready"] else EXIT_DEPENDENCY

        if args.command == "ask":
            path = init_config(args.out, surface=args.surface)
            payload = {"questions": QUESTIONS, "pass_file": str(path), "surface": args.surface, "partner_config": None}
            if args.json:
                print(_json_line(payload))
            else:
                print("Five questions, one gate. Unanswered question = layer still missing.\n")
                for number, question in enumerate(QUESTIONS, start=1):
                    print(f"  {number}. {question}")
                print(f"\n  skeleton: {path}")
            return EXIT_PASS

        if args.command == "eyes":
            expect = {"no_failed_requests": True}
            if args.expect_text:
                expect["text"] = args.expect_text
            if args.case_sensitive:
                expect["case_sensitive"] = True
            if args.expect_eval:
                expect["eval"] = [{"expression": expr, "label": expr} for expr in args.expect_eval]
            expect["requests"] = []
            for raw in args.expect_request:
                sub_str, _, status = raw.partition(":")
                expect["requests"].append({"contains": sub_str, "status": int(status) if status else None})
            journey = getattr(args, "journey_steps", [])
            report = probe(
                args.url, viewport=args.viewport, settle_ms=args.settle,
                journey=journey, expect=expect, screenshot=args.screenshot,
                port=args.port, aria_snapshot=args.aria_snapshot, allow_remote=args.allow_remote,
            )
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(report, indent=2, sort_keys=True))
            if args.json:
                print(_json_line(report))
            else:
                print(format_report({"name": "eyes", "verdict": report["status"], "url": args.url,
                                     "layers": {"eyes": report}, "artifacts": str(args.out.parent if args.out else ".")}))
            return EXIT_PASS if report["status"] == "pass" else EXIT_FAIL

        if args.command == "pixels":
            result = compare_pixels(args.before, args.after, tolerance=args.tolerance,
                                    max_changed=args.max_changed, diff_out=args.diff_out)
            print(_json_line(result) if args.json else f"{result['status'].upper()}  {result['detail']}")
            return EXIT_PASS if result["status"] == "pass" else EXIT_FAIL

        if args.command == "states":
            result = storybook_states(args.storybook, prefix=args.filter, limit=args.limit,
                                      screenshot_dir=args.screenshot_dir, port=args.port,
                                      allow_remote=args.allow_remote)
            stories = result["stories"]
            if args.project:
                stories = [s for s in stories if args.project in str(s.get("id", ""))]
            stories = stories[:args.limit]
            if args.fields:
                keep = {f.strip() for f in args.fields.split(",") if f.strip()}
                stories = [{k: v for k, v in s.items() if k in keep} for s in stories]
            result["stories"] = stories
            if args.json:
                print(_json_line(result))
            else:
                print(f"{result['status'].upper()}  {result['detail']}")
                for story in [s for s in stories if s.get("status") != "pass"][:10]:
                    print(f"  {story.get('id', '?')}: {story.get('detail', '')}")
            return EXIT_PASS if result["status"] in ("pass", "skip") else EXIT_FAIL

        if args.command == "errors":
            result = sentry_errors(args.org, args.project, stats_period=args.stats_period,
                                   query=args.query, max_issues=args.max_issues)
            if args.json:
                print(_json_line(result))
            else:
                print(f"{result['status'].upper()}  {result['detail']}")
                for issue in result["issues"][:5]:
                    print(f"  {issue['count']}x {issue['title']} — {issue.get('permalink', '')}")
            if result["status"] == "unconfigured":
                return EXIT_UNCONFIGURED
            return EXIT_PASS if result["status"] == "pass" else EXIT_FAIL

        if args.command == "init":
            path = init_config(args.out, surface=args.surface)
            print(f"wrote {path}")
            for number, question in enumerate(QUESTIONS, start=1):
                print(f"  {number}. {question}")
            return EXIT_PASS

        if args.command == "run":
            if args.from_ref:
                config, pass_source = load_pass_from_ref(args.pass_file, args.from_ref, repo=args.repo)
                pass_label = f"{args.from_ref}:{pass_source['path']}"
            else:
                config = load_pass(args.pass_file)
                pass_source = None
                pass_label = str(args.pass_file)
            report = run_repeated(
                lambda: run_pass(
                    config, only=args.only, port=args.port, out_dir=args.out_dir,
                    allow_remote=args.allow_remote, pass_source=pass_source,
                    pass_label=pass_label, repo=args.repo,
                ),
                args.runs,
            )
            print(_json_line(report) if args.json else format_report(report))
            return report["exit"]

        if args.command == "forge":
            if args.adopt and not args.apply:
                print("verify.py: --adopt writes into the repo, so it needs --apply", file=sys.stderr)
                return EXIT_USAGE
            result = forge(args.repo, out=args.out, harness=args.harness, apply=args.apply,
                           adopt_to=args.instructions if args.adopt else None)
            if args.json:
                print(_json_line(result))
            else:
                interview = result["interview"]
                run = interview.get("run") or {}
                print(f"verify-{result['app']}  →  {result['out_dir']}  ({result['harness']})")
                for row in interview["surfaces"]:
                    print(f"  surface  {row['surface']:<8} {row['evidence']}")
                print(f"  run      {run.get('command', 'UNANSWERED')}  [{run.get('evidence', 'no evidence')}]")
                for tool in interview["tools"]:
                    state = "installed" if tool["present"] else "proposed"
                    print(f"  {tool['tool']:<12} {state:<9} {tool['why']}")
                print(f"  features {len(interview['features'])} detected")
                if interview["open"]:
                    print("  open questions — each one is a layer this gate does not have:")
                    for question in interview["open"]:
                        print(f"    - {question}")
                if result["written"]:
                    print("  written:")
                    for path in result["written"]:
                        print(f"    {path}")
                elif not args.apply:
                    print("  dry run — pass --apply to write the skill")
                if result["adopted"]:
                    state = "added to" if result["adopted"]["changed"] else "already in"
                    print(f"  adoption {state} {result['adopted']['path']}")
            return result["exit"]

        if args.command == "maintain":
            result = maintain_skill(args.repo, skill_dir=args.skill_dir)
            if args.json:
                print(_json_line(result))
            else:
                print(f"{result['outcome'].upper()}  maintain  {result.get('skill_dir') or args.repo}")
                for item in result["findings"]:
                    print(f"  [{item['kind']}] {item['text']}")
                for surf in result["unmapped_surfaces"]:
                    print(f"  [unmapped] {surf['kind']} {surf['entry']} ({surf['source']})")
            return result["exit"]

        if args.command == "control":
            if args.dry_run:
                plan = {"command": "control", "dry_run": True,
                        "repo": str(args.repo), "file": str(args.target),
                        "find": args.find, "replace": args.replace,
                        "pass_file": str(args.pass_file), "cmd": args.cmd,
                        "reload_cmd": args.reload_cmd,
                        "out_dir": str(args.out_dir) if args.out_dir else None}
                print(_json_line(plan) if args.json else
                      f"[dry-run] control: would mutate {args.target} ({args.find!r} -> {args.replace!r}) and re-run the gate")
                return EXIT_PASS
            report = control(args.repo, args.target, args.find, args.replace,
                             pass_file=args.pass_file, out_dir=args.out_dir,
                             reload_cmd=args.reload_cmd, cmd=args.cmd)
            if args.json:
                print(_json_line(report))
            else:
                badge = "PASS" if report["verdict"] == "pass" else "FAIL"
                print(f"{badge}  control  {report['target']}")
                print(f"  red    {report['red']['verdict']} ({report['red']['exit']})  expected a failing gate")
                print(f"  restore {report['sha256_after'][:12]}  {'exact' if report['restored'] else 'DIFFERENT'}")
                print(f"  green  {report['green']['verdict']} ({report['green']['exit']})")
                print(f"  {report['detail']}")
            return report["exit"]

        if args.command == "diff":
            if not args.inputs.is_file():
                raise Dependency(f"no inputs file at {args.inputs}")
            inputs = json.loads(args.inputs.read_text())
            allowlist = json.loads(args.allowlist.read_text()) if args.allowlist and args.allowlist.is_file() else None
            report = diff_oracle(
                args.old_cmd, args.new_cmd, inputs,
                normalize_patterns=args.normalize,
                ignore_json_keys=args.ignore_json_key,
                allowlist=allowlist, timeout_s=args.timeout,
            )
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(report, indent=2, sort_keys=True))
            print(_json_line(report) if args.json else f"{report['verdict'].upper()}  diff  {report['detail']}")
            return report["exit"]

        if args.command == "affected":
            report = affected_checks(
                args.repo, base=args.base, staged=args.staged, files=args.files,
                passes_dir=args.passes_dir, features_dir=args.features_dir,
            )
            if args.json:
                print(_json_line(report))
            else:
                print(f"changed: {len(report['changed_files'])} | passes: {len(report['matched_passes'])} | features: {len(report['matched_features'])}")
                for mp in report["matched_passes"]:
                    print(f"  pass {mp['pass']} <- {', '.join(mp['hits'])}")
                for mf in report["matched_features"]:
                    print(f"  feature {mf['feature']} <- {', '.join(mf['hits'])}")
                if report["unmatched_files"]:
                    print(f"  unmatched: {', '.join(report['unmatched_files'])}")
            return report["exit"]

        if args.command == "replay":
            report = replay_incidents(args.incidents, args.repo, min_recall=args.min_recall)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(report, indent=2, sort_keys=True))
            if args.json:
                print(_json_line(report))
            else:
                print(f"{report['verdict'].upper()}  replay  {report['detail']}")
                for row in report["results"]:
                    mark = "CAUGHT" if row["caught"] else "MISSED"
                    print(f"  [{mark}] {row['id']}: {row['detail']}")
            return report["exit"]

        if args.command == "audit":
            report = audit_stack(args.repo)
            if args.json:
                print(_json_line(report))
            else:
                print(f"Verification Stack Audit: {report['repo']} ({report['covered']}/8 covered, {report['partial']} partial, {len(report['gaps'])} gap(s))")
                for st in report["stages"]:
                    ev = ", ".join(st["evidence"]) or "none"
                    line = f"  [{st['status']:<7}] {st['stage']:<14} by={st['checked_by']:<17} {ev}"
                    if st["fill_with"]:
                        line += f" -> fill with: {st['fill_with']}"
                    print(line)
            return report["exit"]

        if args.command == "check-commit":
            report = check_commit(
                repo=args.repo,
                verify_json=args.verify_json,
                staged=args.staged,
                head=args.head,
                tool_name="verify-app",
            )
            text = report["trailer"] if report["exit"] == EXIT_PASS else f"fail (exit {report['exit']}): {report['detail']}"
            print(_json_line(report) if args.json else text)
            return int(report["exit"])

        if args.command == "review-brief":
            report = build_review_brief(
                repo=args.repo,
                plan_file=args.plan,
                out_file=args.out,
                base=args.base,
                logs_dir=args.logs,
                verify_json=args.verify_json,
            )
            summary = f"wrote {report['out']} and {report['diffFile']} (bytes={report['diffBytes']}, logs={report['logCount']})"
            print(_json_line(report) if args.json else summary)
            return int(report["exit"])

    except (gate_common.UsageError, gate_common.DependencyError) as exc:
        print(f"verify.py: {exc}", file=sys.stderr)
        return exc.exit_code
    except Dependency as exc:
        print(f"verify.py: {exc}", file=sys.stderr)
        return EXIT_DEPENDENCY
    except KeyboardInterrupt:
        return EXIT_USAGE
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
