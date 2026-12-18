"""CP3 tests for the okf-architect v0.3 baseline (scripts/validate.py +
scripts/scan.py verbatim upstream, scripts/okf_architect.py local shim).

Hermetic: every test works on a throwaway tmp_path copy of the fixture
bundle, pins --now, and never touches the in-tree fixture.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]  # academic/okf-architect
SCRIPTS = ROOT / "scripts"
VALIDATE = SCRIPTS / "validate.py"
SCAN = SCRIPTS / "scan.py"
SHIM = SCRIPTS / "okf_architect.py"
FIXTURE = ROOT / "tests" / "fixtures" / "acme_retail"

NOW = "2026-01-01T00:00:00Z"

TARGET_ID = "metrics/gross-margin"
TARGET_REL = "metrics/gross-margin.md"

DROPPED = (
    "compile-tree",
    "tree",
    "curriculum",
    "graph",
    "audit",
    "scaffold",
    "index",
    "normalize",
)



def copy_fixture(tmp_path: Path) -> Path:
    dest = tmp_path / "acme_retail"
    shutil.copytree(FIXTURE, dest)
    return dest


def run_cmd(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        capture_output=True,
        text=True,
        timeout=30,
    )


def run_validate(bundle: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return run_cmd([str(VALIDATE), str(bundle), "--now", NOW, *extra])


def run_scan(bundle: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return run_cmd([str(SCAN), str(bundle), "--now", NOW, *extra])


def run_shim(*args: str) -> subprocess.CompletedProcess[str]:
    return run_cmd([str(SHIM), *args])


def shim_validate(bundle: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return run_shim("validate", str(bundle), "--now", NOW, *extra)


def shim_scan(bundle: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return run_shim("scan", str(bundle), "--now", NOW, *extra)


def parse_json(proc: subprocess.CompletedProcess[str]) -> dict:
    return json.loads(proc.stdout)


def scrub(value, bundle: Path):
    """Replace the absolute bundle path anywhere in parsed JSON output."""
    needles = {str(bundle), str(bundle.resolve())}
    if isinstance(value, dict):
        return {key: scrub(val, bundle) for key, val in value.items()}
    if isinstance(value, list):
        return [scrub(item, bundle) for item in value]
    if isinstance(value, str):
        for needle in needles:
            if needle in value:
                value = value.replace(needle, "<BUNDLE>")
        return value
    return value


def edit(bundle: Path, rel: str, old: str, new: str) -> None:
    path = bundle / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, f"mutation anchor not found in {rel}: {old!r}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def scan_concept(bundle: Path, concept_id: str = TARGET_ID, *extra: str) -> dict:
    proc = run_scan(bundle, "--json", *extra)
    assert proc.returncode == 0, proc.stderr
    payload = parse_json(proc)
    for concept in payload["concepts"]:
        if concept["id"] == concept_id:
            return concept
    raise AssertionError(f"concept {concept_id!r} not in scan output")


def scan_ids(bundle: Path, *extra: str) -> list[str]:
    proc = run_scan(bundle, "--json", *extra)
    assert proc.returncode == 0, proc.stderr
    return [c["id"] for c in parse_json(proc)["concepts"]]



def test_differential_validate_direct_vs_shim(tmp_path):
    bundle = copy_fixture(tmp_path)

    direct = run_validate(bundle, "--json")
    via_shim = shim_validate(bundle, "--json")

    assert direct.returncode == 0, direct.stderr
    assert via_shim.returncode == 0, via_shim.stderr
    assert via_shim.returncode == direct.returncode
    assert scrub(parse_json(via_shim), bundle) == scrub(parse_json(direct), bundle)

    payload = parse_json(direct)
    assert payload["files_checked"] == 17
    assert payload["errors"] == 0
    assert payload["warnings"] == 0


def test_differential_scan_direct_vs_shim(tmp_path):
    bundle = copy_fixture(tmp_path)

    direct = run_scan(bundle, "--json")
    via_shim = shim_scan(bundle, "--json")

    assert direct.returncode == 0, direct.stderr
    assert via_shim.returncode == 0, via_shim.stderr
    assert via_shim.returncode == direct.returncode
    assert scrub(parse_json(via_shim), bundle) == scrub(parse_json(direct), bundle)

    payload = parse_json(direct)
    assert payload["summary"]["concepts"] == 9
    assert payload["summary"]["selected"] == 9
    assert scan_concept(bundle)["trust"] == "human-reviewed"



def test_m1_verified_before_generated_drops_tier_to_unverified(tmp_path):
    bundle = copy_fixture(tmp_path)
    assert scan_concept(bundle)["trust"] == "human-reviewed"

    edit(
        bundle,
        TARGET_REL,
        "  - { by: human:jsmith@acme, at: 2026-07-01T09:00:00Z }",
        "  - { by: human:jsmith@acme, at: 2026-06-29T09:00:00Z }",
    )

    concept = scan_concept(bundle)
    assert concept["trust"] == "unverified"
    assert concept["verified_before_change"] is True
    assert TARGET_ID in scan_ids(bundle, "--unverified")


def test_m2_duplicate_yaml_key_validate_exit1(tmp_path):
    bundle = copy_fixture(tmp_path)
    edit(
        bundle,
        TARGET_REL,
        "title: Gross Margin\n",
        "title: Gross Margin\ntitle: Gross Margin Again\n",
    )

    direct = run_validate(bundle, "--json")
    assert direct.returncode == 1
    payload = parse_json(direct)
    assert payload["errors"] >= 1
    assert any(f["code"] == "E007" for f in payload["findings"])

    assert shim_validate(bundle, "--json").returncode == 1


def test_m3_malformed_stale_after_w101_and_scan_stale(tmp_path):
    bundle = copy_fixture(tmp_path)
    edit(
        bundle,
        TARGET_REL,
        "stale_after: 2026-12-31T00:00:00Z",
        "stale_after: not-a-date",
    )

    proc = run_validate(bundle, "--json")
    assert proc.returncode == 0
    payload = parse_json(proc)
    assert payload["errors"] == 0
    assert payload["warnings"] >= 1
    w101 = [f for f in payload["findings"] if f["code"] == "W101"]
    assert w101, payload["findings"]
    assert any(f["path"] == TARGET_REL for f in w101)

    assert run_validate(bundle, "--json", "--strict").returncode == 1

    concept = scan_concept(bundle)
    assert concept["stale"] is True
    assert concept["stale_after"] == "not-a-date"
    assert any("malformed" in note for note in concept["notes"])
    assert TARGET_ID in scan_ids(bundle, "--stale")


def test_m4_unknown_status_excluded_from_current(tmp_path):
    bundle = copy_fixture(tmp_path)
    edit(bundle, TARGET_REL, "status: stable", "status: bogus-status")

    concept = scan_concept(bundle)  # still present unfiltered
    assert concept["status"] == "bogus-status"
    assert concept["current"] is False
    assert any("unknown status" in note for note in concept["notes"])

    assert TARGET_ID not in scan_ids(bundle, "--current")


def test_m5_bare_mapping_verified_still_human_reviewed(tmp_path):
    bundle = copy_fixture(tmp_path)
    edit(
        bundle,
        TARGET_REL,
        "verified:\n  - { by: human:jsmith@acme, at: 2026-07-01T09:00:00Z }",
        "verified: { by: human:jsmith@acme, at: 2026-07-01T09:00:00Z }",
    )

    concept = scan_concept(bundle)
    assert concept["trust"] == "human-reviewed"
    assert concept["verified_before_change"] is False



@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_shim_help_exit0_lists_only_validate_and_scan(flag):
    proc = run_shim(flag)
    assert proc.returncode == 0
    out = proc.stdout + proc.stderr
    assert "validate" in out
    assert "scan" in out
    for dropped in DROPPED:
        assert dropped not in out


def test_shim_validate_fixture_exit0(tmp_path):
    bundle = copy_fixture(tmp_path)
    proc = shim_validate(bundle)
    assert proc.returncode == 0, proc.stderr
    assert "17 files checked: 0 errors, 0 warnings" in proc.stdout


def test_shim_scan_fixture_exit0(tmp_path):
    bundle = copy_fixture(tmp_path)
    proc = shim_scan(bundle)
    assert proc.returncode == 0, proc.stderr
    assert TARGET_ID in proc.stdout


def test_shim_viz_bogus_flag_exit2():
    assert run_shim("viz", "--bogus").returncode == 2


@pytest.mark.parametrize("cmd", DROPPED)
def test_shim_dropped_command_exit2(cmd):
    proc = run_shim(cmd)
    assert proc.returncode == 2


def test_shim_unknown_subcommand_exit2():
    assert run_shim("frobnicate").returncode == 2


def test_shim_bogus_top_level_flag_exit2():
    assert run_shim("--bogus").returncode == 2


def test_shim_no_args_exit2():
    assert run_shim().returncode == 2


@pytest.mark.parametrize(
    "cmd", ["validate", "scan"], ids=["validate-bogus-flag", "scan-bogus-flag"]
)
def test_shim_bogus_flag_for_subcommand_exit2(tmp_path, cmd):
    bundle = copy_fixture(tmp_path)
    proc = run_shim(cmd, str(bundle), "--bogus")
    assert proc.returncode == 2
