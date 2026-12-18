"""CP3 tests for the okf-architect viewer + viz dispatch (Tasks 3.1+3.2).

Adapted from upstream tests/test_viewer.py, rewritten for the local layout:
``scripts/`` is put on ``sys.path`` and the generator is imported as
``viewer.generator``. Hermetic: every test builds its own synthetic bundle
under ``tmp_path``; nothing reads the network or the upstream checkout.

The Task 3.2 section additionally pins the CP2 renderer contract on the
generated HTML: no external scripts/CDN, placeholders substituted, palette
and force-simulation markers inlined.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

ROOT = Path(__file__).resolve().parents[1]  # academic/okf-architect
SCRIPTS = ROOT / "scripts"
SHIM = SCRIPTS / "okf_architect.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from viewer.generator import generate_visualization  # noqa: E402

_DASH = "-" * 3


def _write_doc(path: Path, frontmatter: str, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"{_DASH}\n{dedent(frontmatter).strip()}\n{_DASH}\n\n{dedent(body).strip()}\n",
        encoding="utf-8",
    )


def _make_bundle(root: Path) -> None:
    _write_doc(
        root / "datasets" / "my_dataset.md",
        """
        type: BigQuery Dataset
        title: My dataset
        description: A test dataset.
        resource: https://example.com/dataset
        tags: [test]
        generated: {by: 'reference_agent/gemini', at: '2026-05-28T00:00:00+00:00'}
        """,
        "Parent dataset for [users](../tables/users.md).",
    )
    _write_doc(
        root / "tables" / "users.md",
        """
        type: BigQuery Table
        title: Users
        description: User profiles.
        resource: https://example.com/users
        tags: [users]
        status: deprecated
        generated: {by: 'reference_agent/gemini', at: '2026-05-28T00:00:00+00:00'}
        verified:
          - {by: 'process:finance-nightly', at: '2026-05-29T00:00:00+00:00'}
          - {by: 'human:ahormati', at: '2026-05-30T00:00:00+00:00'}
        stale_after: '2020-01-01T00:00:00Z'
        sources:
          - {id: bq, resource: 'https://example.com/users', title: BigQuery}
        """,
        """
        Joinable with [events](events.md) and see
        [DAU](../references/metrics/dau.md).
        """,
    )
    _write_doc(
        root / "tables" / "events.md",
        """
        type: BigQuery Table
        title: Events
        description: User events.
        resource: https://example.com/events
        tags: [events]
        generated: {by: 'reference_agent/gemini', at: '2026-05-28T00:00:00+00:00'}
        """,
        "See [users](users.md).",
    )
    _write_doc(
        root / "references" / "metrics" / "dau.md",
        """
        type: Reference
        title: Daily active users
        description: DAU metric.
        resource: https://example.com/dau
        tags: [metric]
        generated: {by: 'reference_agent/gemini', at: '2026-05-28T00:00:00+00:00'}
        """,
        "COUNT(DISTINCT user_id) per day.",
    )
    _write_doc(root / "index.md", "title: My Bundle", "- tables/users\n- tables/events")
    _write_doc(root / "log.md", "type: Log", "History\n\n2026-05-28\n- Created.")


def _extract_bundle_data(html: str) -> dict:
    m = re.search(r"window\.BUNDLE\s*=\s*(\{.*?\});", html, re.DOTALL)
    assert m, "BUNDLE JSON not found in generated HTML"
    return json.loads(m.group(1))


def _render(tmp_path: Path, **kwargs) -> tuple[Path, dict[str, int], dict]:
    bundle = tmp_path / "bundle"
    _make_bundle(bundle)
    out = tmp_path / "viz.html"
    stats = generate_visualization(bundle, out, **kwargs)
    return out, stats, _extract_bundle_data(out.read_text(encoding="utf-8"))


def _nodes_by_id(data: dict) -> dict[str, dict]:
    return {n["data"]["id"]: n["data"] for n in data["nodes"]}


def test_generate_visualization_writes_html(tmp_path: Path):
    out, stats, _ = _render(tmp_path, bundle_name="My Bundle")

    assert out.exists()
    assert stats["concepts"] == 4
    assert stats["edges"] > 0
    assert stats["bytes"] > 0
    html = out.read_text(encoding="utf-8")
    assert "<title>OKF Bundle Viewer</title>" in html
    assert '"My Bundle"' in html
    assert "__BUNDLE_DATA__" not in html
    assert "__VIZ_JS__" not in html
    assert "__VIZ_CSS__" not in html
    assert "__BUNDLE_NAME__" not in html


def test_graph_payload_has_nodes_edges_bodies_types(tmp_path: Path):
    _, _, data = _render(tmp_path)
    ids = {n["data"]["id"] for n in data["nodes"]}
    assert ids == {
        "datasets/my_dataset",
        "tables/users",
        "tables/events",
        "references/metrics/dau",
    }
    assert "index" not in ids and "log" not in ids
    assert data["types"] == ["BigQuery Dataset", "BigQuery Table", "Reference"]
    assert set(data["bodies"]) == ids
    assert "Parent dataset for" in data["bodies"]["datasets/my_dataset"]
    assert ("datasets/my_dataset", "tables/users") in {
        (e["data"]["source"], e["data"]["target"]) for e in data["edges"]
    }


def test_relative_and_root_links_become_edges(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _make_bundle(bundle)
    _write_doc(
        bundle / "references" / "metrics" / "wau.md",
        """
        type: Reference
        title: Weekly active users
        """,
        """
        Rolls up [DAU](dau.md) over [users](/tables/users.md#columns) and
        [events](/tables/../tables/events.md).
        """,
    )
    out = tmp_path / "viz.html"
    generate_visualization(bundle, out)
    data = _extract_bundle_data(out.read_text(encoding="utf-8"))
    pairs = {(e["data"]["source"], e["data"]["target"]) for e in data["edges"]}
    assert ("references/metrics/wau", "references/metrics/dau") in pairs
    assert ("references/metrics/wau", "tables/users") in pairs
    assert ("references/metrics/wau", "tables/events") in pairs


def test_missing_link_targets_are_skipped(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _write_doc(
        bundle / "tables" / "lonely.md",
        """
        type: BigQuery Table
        title: Lonely
        description: Has a dangling link.
        generated: {by: 'reference_agent/gemini', at: '2026-05-28T00:00:00+00:00'}
        """,
        "Links to [missing](missing.md).",
    )
    out = tmp_path / "viz.html"
    generate_visualization(bundle, out)
    data = _extract_bundle_data(out.read_text(encoding="utf-8"))
    assert data["edges"] == []
    assert len(data["nodes"]) == 1


def test_self_links_and_duplicate_links_are_ignored(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _write_doc(
        bundle / "tables" / "users.md",
        """
        type: BigQuery Table
        title: Users
        """,
        """
        Self: [users](users.md) and again [me](/tables/users.md#top).
        Peer: [events](events.md) and [again](events.md#columns).
        """,
    )
    _write_doc(
        bundle / "tables" / "events.md",
        """
        type: BigQuery Table
        title: Events
        """,
        "Back to [users](users.md).",
    )
    out = tmp_path / "viz.html"
    stats = generate_visualization(bundle, out)
    data = _extract_bundle_data(out.read_text(encoding="utf-8"))
    pairs = [(e["data"]["source"], e["data"]["target"]) for e in data["edges"]]
    assert ("tables/users", "tables/users") not in pairs
    assert pairs.count(("tables/users", "tables/events")) == 1
    assert pairs.count(("tables/events", "tables/users")) == 1
    assert stats["edges"] == 2


def test_trust_signals_appear_in_graph_payload(tmp_path: Path):
    _, _, data = _render(tmp_path)
    users = _nodes_by_id(data)["tables/users"]
    assert users["status"] == "deprecated"
    assert users["trust_tier"] == "human-reviewed"
    assert users["stale"] is True
    assert users["stale_after"] == "2020-01-01T00:00:00Z"
    assert users["generated"]["by"] == "reference_agent/gemini"
    assert len(users["verified"]) == 2
    assert users["sources"][0]["id"] == "bq"
    assert users["tags"] == ["users"]


def test_verification_predating_generation_is_unverified(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _write_doc(
        bundle / "tables" / "early.md",
        """
        type: BigQuery Table
        title: Early
        generated: {by: 'reference_agent/gemini', at: '2026-05-28T00:00:00+00:00'}
        verified:
          - {by: 'human:ahormati', at: '2026-05-01T00:00:00+00:00'}
        """,
        "Verified before the current generation.",
    )
    out = tmp_path / "viz.html"
    generate_visualization(bundle, out)
    data = _extract_bundle_data(out.read_text(encoding="utf-8"))
    early = _nodes_by_id(data)["tables/early"]
    assert early["trust_tier"] == "unverified"


def test_defaults_and_passthrough_for_plain_node(tmp_path: Path):
    _, _, data = _render(tmp_path)
    events = _nodes_by_id(data)["tables/events"]
    assert events["status"] == "stable"
    assert events["stale"] is False
    assert events["stale_after"] == ""
    assert events["tags"] == ["events"]
    assert events["generated"]["at"] == "2026-05-28T00:00:00+00:00"
    assert events["sources"] == []
    assert events["verified"] == []


def test_raises_when_bundle_missing(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        generate_visualization(tmp_path / "nope", tmp_path / "viz.html")


def _run_shim(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SHIM), *args],
        capture_output=True,
        text=True,
    )


def test_shim_viz_renders_bundle(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _make_bundle(bundle)
    out = tmp_path / "out" / "viz.html"
    result = _run_shim("viz", str(bundle), "--out", str(out))
    assert result.returncode == 0, result.stderr
    assert out.exists()
    assert "__BUNDLE_DATA__" not in out.read_text(encoding="utf-8")


def test_shim_viz_rejects_bogus_flag(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _make_bundle(bundle)
    result = _run_shim("viz", str(bundle), "--bogus")
    assert result.returncode == 2


def test_shim_graph_is_dropped(tmp_path: Path):
    bundle = tmp_path / "bundle"
    _make_bundle(bundle)
    result = _run_shim("graph", str(bundle))
    assert result.returncode == 2


def test_shim_viz_missing_bundle_exits_one(tmp_path: Path):
    result = _run_shim("viz", str(tmp_path / "nope"), "--out", str(tmp_path / "viz.html"))
    assert result.returncode == 1


VIZ_JS = SCRIPTS / "viewer" / "static" / "viz.js"


def _render_html(tmp_path: Path) -> str:
    bundle = tmp_path / "bundle"
    _make_bundle(bundle)
    out = tmp_path / "viz.html"
    generate_visualization(bundle, out, bundle_name="My Bundle")
    return out.read_text(encoding="utf-8")


def test_no_external_scripts_or_cdn_dependencies(tmp_path: Path):
    html = _render_html(tmp_path).lower()
    assert "<script src" not in html
    assert "script src=" not in html
    assert "cdn.jsdelivr" not in html
    assert "cytoscape" not in html
    assert "marked" not in html


def test_template_placeholders_fully_substituted(tmp_path: Path):
    html = _render_html(tmp_path)
    for placeholder in ("__BUNDLE_DATA__", "__VIZ_JS__", "__VIZ_CSS__", "__BUNDLE_NAME__"):
        assert placeholder not in html, f"unsubstituted placeholder: {placeholder}"


def test_obsidian_palette_constants_inlined(tmp_path: Path):
    html = _render_html(tmp_path).lower()
    assert "#a882ff" in html
    assert "#1e1e1e" in html


def test_force_simulation_markers_inlined(tmp_path: Path):
    html = _render_html(tmp_path)
    assert "requestAnimationFrame" in html
    assert "graph-canvas" in html


def test_force_simulation_behaviour_fragments_present(tmp_path: Path):
    """Repulsion, edge-spring rest length, and centering pull stay inlined."""
    js = VIZ_JS.read_text(encoding="utf-8")
    repulsion = "(a.r * b.r * 90) / (distSq + 120)"
    spring_rest = "(dist - 130) / dist"
    centering = "-n.x * 0.0015 * alpha"
    for fragment in (repulsion, spring_rest, centering):
        assert fragment in js, f"force fragment missing from viz.js: {fragment}"
    html = _render_html(tmp_path)
    for fragment in (repulsion, spring_rest, centering):
        assert fragment in html, f"force fragment not inlined into HTML: {fragment}"


def test_no_layout_selector_in_output(tmp_path: Path):
    html = _render_html(tmp_path)
    assert 'id="layout"' not in html
    assert "id='layout'" not in html
