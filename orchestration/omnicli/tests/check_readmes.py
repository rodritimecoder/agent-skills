#!/usr/bin/env python3
"""Lint the public README face of this checkout (compat shim).

The generic checker now lives at orchestration/readme-check/readme_check.py
and is driven by the repo-root readme-check.json. This shim keeps the
historical entry point and its legacy profile (pinned domains, one-way
domain tables, legacy absolute-path patterns) so existing callers and
fixture tests keep their exact behavior.

Exit codes: 0 clean (or any result with --observe), 1 violations, 2 fatal.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

DOMAINS = ("academic", "engineering", "glitch-cat", "hardware", "multimodal", "orchestration")
LEGACY_RAW_CONFIG = {
    "scan_files": ["README.md"],
    "h1_max_chars": 140,
    "require_h1": True,
    "require_root_readme": False,
    "abs_patterns_mode": "replace",
    "abs_path_patterns": [
        r"/home/{user}\b",
        r"/run/media/{user}\b",
        r"~/\.gemini/config/skills",
        r"~/\.pi/agent/skills",
        r"(?:\$HOME|/home/\$USER)/\.(?:gemini/config|pi/agent)/skills",
    ],
    "skills": {
        "enabled": True,
        "marker": "SKILL.md",
        "domains": list(DOMAINS),
        "domain_table_mode": "one_way",
        "require_marker_link": False,
        "root_domain_mention": False,
    },
}


def default_root() -> Path:
    return Path(__file__).resolve().parents[3]


def load_core():
    core_path = Path(__file__).resolve().parents[2] / "readme-check" / "readme_check.py"
    spec = importlib.util.spec_from_file_location("readme_check_core", core_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=default_root())
    parser.add_argument(
        "--observe",
        action="store_true",
        help="report findings as WARN and always exit 0 (calibration mode)",
    )
    parser.add_argument("--json", action="store_true", help="emit findings as JSON")
    args = parser.parse_args(argv)

    core = load_core()
    root = args.root.resolve()
    if not root.is_dir():
        print(f"FATAL: root is not a directory: {root}", file=sys.stderr)
        return 2
    cfg = core.normalize_config(LEGACY_RAW_CONFIG, root)
    findings, skills, readmes, domains = core.check(root, cfg)
    return core.emit(findings, skills, readmes, domains, args.observe, args.json)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
