#!/usr/bin/env python3
"""Render pi local providers + the llama-swap :8080 llm block from ports.json.

ports.json (repo root) is the single source of truth for local chat models:

- pi: every candidate carrying a `pi` block contributes its model to
  orchid-pi's agent/models.json under pi.provider_id, served at
  http://127.0.0.1:<slot port>/v1. The pi block embeds provider_name,
  compat and the full model object (sampling, thinkingLevelMap, ...).
- llama-swap: slot 8080 candidates with status candidate/current (and no
  swap.include=false) become launcher-delegated models between the
  GENERATED markers in config/llama-swap.yaml. Everything outside the
  markers (macros, aux decision/OCR models, swap matrix) is hand-kept.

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
SWAP_YAML = SCRIPT_DIR.parent / "config" / "llama-swap.yaml"
DEFAULT_PI_MODELS = REPO_ROOT.parent / "orchid-pi" / "agent" / "models.json"
BEGIN = "  # BEGIN GENERATED :8080 llm models (ports.json via scripts/render_local_models.py)"
END = "  # END GENERATED :8080 llm models"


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


def swap_block(manifest):
    slot = next(s for s in manifest["slots"] if str(s.get("port")) == "8080")
    lines = [BEGIN]
    count = 0
    for c in slot.get("candidates", []):
        if c.get("status") not in ("candidate", "current"):
            continue
        if (c.get("swap") or {}).get("include") is False:
            continue
        count += 1
        launcher = Path(c.get("launcher", "")).name
        quant = f" — {c['quant']}" if c.get("quant") else ""
        lines.append(f"  # {c['model']}{quant} [ctx={c['ctx']}]" if c.get("ctx") else f"  # {c['model']}{quant}")
        lines.append(f'  "{c["id"]}":')
        if c.get("aliases"):
            lines.append("    aliases:")
            for a in c["aliases"]:
                lines.append(f'      - "{a}"')
        lines.append("    cmd: >")
        lines.append(f"      PORT=${{PORT}} bash $HOME/src/my-agent-skills/launchers/{launcher}")
        lines.append('    proxy: "http://127.0.0.1:${PORT}"')
        lines.append("    ttl: 0")
        lines.append("")
    lines.append(END)
    return "\n".join(lines), count


def swap_yaml_text(manifest):
    text = SWAP_YAML.read_text()
    block, count = swap_block(manifest)
    if BEGIN in text and END in text:
        pre, rest = text.split(BEGIN, 1)
        _, post = rest.split(END, 1)
        new = pre + block + post
    else:
        raise SystemExit(f"generated markers not found in {SWAP_YAML}; insert BEGIN/END around the :8080 llm models first")
    import re
    new = re.sub(r"\(:8080, \d+ candidates", f"(:8080, {count} candidates", new, count=1)
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="exit 1 if outputs differ from disk")
    ap.add_argument("--pi-models", type=Path, default=DEFAULT_PI_MODELS)
    args = ap.parse_args()

    manifest = load_ports()
    targets = [(args.pi_models, pi_models_text(manifest)), (SWAP_YAML, swap_yaml_text(manifest))]
    drift = []
    for path, want in targets:
        have = path.read_text() if path.exists() else ""
        if have != want:
            drift.append(path)
            if not args.check:
                path.write_text(want)
                print(f"wrote {path}")
    if drift and args.check:
        for p in drift:
            print(f"drift: {p}")
        return 1
    if not drift:
        print("render_local_models: no drift")
    return 0


if __name__ == "__main__":
    sys.exit(main())
