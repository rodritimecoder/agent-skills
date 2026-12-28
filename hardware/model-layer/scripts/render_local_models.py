#!/usr/bin/env python3
"""Render pi local providers from ports.json.

ports.json (repo root) is the single source of truth for local chat models:
every candidate carrying a `pi` block contributes its model to orchid-pi's
agent/models.json under pi.provider_id, served at
http://127.0.0.1:<slot port>/v1. The pi block embeds provider_name, compat and
the full model object (sampling, thinkingLevelMap, ...).

Run after editing ports.json candidates. --check exits 1 on drift.
"""
import argparse
import collections
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
PORTS = REPO_ROOT / "ports.json"
DEFAULT_PI_MODELS = REPO_ROOT.parent / "orchid-pi" / "agent" / "models.json"


def load_ports():
    return json.loads(PORTS.read_text(), object_pairs_hook=collections.OrderedDict)


def pi_models_text(manifest):
    providers = collections.OrderedDict()
    for slot in manifest["slots"]:
        for c in slot.get("candidates", []):
            pi = c.get("pi")
            if not pi:
                continue
            pid = pi["provider_id"]
            if pid not in providers:
                providers[pid] = collections.OrderedDict([
                    ("name", pi["provider_name"]),
                    ("baseUrl", f"http://127.0.0.1:{slot['port']}/v1"),
                    ("api", "openai-completions"),
                    ("apiKey", "local"),
                    ("compat", pi["compat"]),
                    ("models", []),
                ])
            providers[pid]["models"].append(pi["model"])
    providers = collections.OrderedDict((k, providers[k]) for k in sorted(providers))
    doc = collections.OrderedDict([
        ("$schema", "https://pi.dev/schemas/models.schema.json"),
        ("providers", providers),
    ])
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="exit 1 if outputs differ from disk")
    ap.add_argument("--pi-models", type=Path, default=DEFAULT_PI_MODELS)
    args = ap.parse_args()

    manifest = load_ports()
    want = pi_models_text(manifest)
    have = args.pi_models.read_text() if args.pi_models.exists() else ""
    if have == want:
        print("render_local_models: no drift")
        return 0
    if args.check:
        print(f"drift: {args.pi_models}")
        return 1
    args.pi_models.write_text(want)
    print(f"wrote {args.pi_models}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
