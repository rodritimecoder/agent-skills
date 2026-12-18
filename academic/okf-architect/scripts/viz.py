#!/usr/bin/env python3
"""LOCAL CLI (not upstream): render an OKF bundle to a self-contained HTML graph visualization.

Wraps the verbatim upstream `viewer.generator.generate_visualization`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from viewer.generator import generate_visualization


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="viz.py",
        description="Render an OKF bundle as a single self-contained HTML visualization.",
    )
    parser.add_argument("bundle", help="path to the OKF bundle directory")
    parser.add_argument(
        "--out",
        default=None,
        help="output HTML path (default: <bundle>/viz.html)",
    )
    parser.add_argument(
        "--name",
        default=None,
        help="bundle display name (default: bundle directory name)",
    )
    args = parser.parse_args(argv)

    bundle = Path(args.bundle)
    out = Path(args.out) if args.out is not None else bundle / "viz.html"
    try:
        counts = generate_visualization(bundle, out, bundle_name=args.name)
    except FileNotFoundError as e:
        print(f"viz: {e}", file=sys.stderr)
        return 1
    print(f"{counts['concepts']} concepts, {counts['edges']} edges -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
