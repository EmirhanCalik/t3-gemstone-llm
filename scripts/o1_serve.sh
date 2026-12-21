#!/usr/bin/env bash
# Serve the chat page and a model from the O1 to the local network (run it on the board).
#
#   scripts/o1_serve.sh [model.gguf]
#
# Env: LLAMA_BIN (~/llama.cpp/build/bin), HOST (0.0.0.0), PORT (8080), CTX (4096), THREADS (4),
#      EXTRA (more llama-server flags, e.g. "-rea off" for Qwen3).
# Then open http://<board address>:8080 from any device on the same network.
# There is no authentication: use it on a network you trust.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
BIN=${LLAMA_BIN:-$HOME/llama.cpp/build/bin}
MODEL=${1:-$HOME/models/gemma-3-1b-it-Q4_0.gguf}
HOST=${HOST:-0.0.0.0}
PORT=${PORT:-8080}
CTX=${CTX:-4096}
THREADS=${THREADS:-4}

# Serve only the page, not the rest of the repository.
WEB=$(mktemp -d)
trap 'rm -rf "$WEB"' EXIT
cp "$REPO/web/chat.html" "$WEB/index.html"

# --swa-full: Gemma 3 uses sliding-window attention, and without a full-size cache llama-server
# re-reads the whole prompt on every new chat. Measured on the O1: a new chat's prompt went from
# 62 tokens in 3.9 s to 13 tokens in 0.9 s, for 28 MB more memory.
# shellcheck disable=SC2086  # EXTRA is a list of flags
"$BIN/llama-server" -m "$MODEL" -t "$THREADS" -c "$CTX" --host "$HOST" --port "$PORT" \
  --jinja --swa-full --path "$WEB" ${EXTRA:-}
