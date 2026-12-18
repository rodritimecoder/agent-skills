#!/usr/bin/env bash
# launcher.sh — rebuild (optional) and serve the ColBERT MaxSim loopback index.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: launcher.sh [--rebuild] [--help]

Rebuild (optional) or serve the ColBERT MaxSim loopback skill router (:8791).

Options:
  --rebuild    Rebuild the .npz skill index cache via build_index.py and exit
  -h, --help   Show this help message and exit

Environment variables:
  COLBERT_PORT         Loopback HTTP port (default: 8791)
  COLBERT_MODEL_DIR    ColBERT ONNX model directory (default: $HOME/.cache/colbert-router)
  COLBERT_INDEX        Path to the .npz index cache (default: $COLBERT_MODEL_DIR/index.npz)
  COLBERT_SKILLS_ROOT  Checkout root scanned for SKILL.md (default: /home/rodri/src/my-agent-skills)
  EMBED_RERANK_PYTHON  Python interpreter override (default: /home/rodri/.venvs/colbert-router/bin/python)

Exit codes:
  0   Success (or --help)
  2   Invalid arguments or missing index cache
  *   Non-zero status from build_index.py or serve.py
EOF
}

REBUILD=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --rebuild)
      REBUILD=1
      shift
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

PY="${EMBED_RERANK_PYTHON:-/home/rodri/.venvs/colbert-router/bin/python}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

SKILLS_ROOT="${COLBERT_SKILLS_ROOT:-/home/rodri/src/my-agent-skills}"
MODEL_DIR="${COLBERT_MODEL_DIR:-$HOME/.cache/colbert-router}"
INDEX="${COLBERT_INDEX:-$MODEL_DIR/index.npz}"
PORT="${COLBERT_PORT:-8791}"

if [[ "$REBUILD" -eq 1 ]]; then
  exec "$PY" "$SCRIPT_DIR/build_index.py" \
    --skills-root "$SKILLS_ROOT" \
    --out "$INDEX" \
    --model-dir "$MODEL_DIR"
fi

exec "$PY" "$SCRIPT_DIR/serve.py" \
  --index "$INDEX" \
  --model-dir "$MODEL_DIR" \
  --port "$PORT"
