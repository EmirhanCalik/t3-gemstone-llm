#!/usr/bin/env bash
# Measure llama.cpp speed and peak memory on the O1 (run it on the board).
#
#   scripts/o1_llm_bench.sh <llama.cpp/build/bin> <models dir or .gguf> <out dir>
#
# Env: THREADS (llama-bench list, default 4), PP (prompt tokens, 128), TG (generated
# tokens, 64), REPS (3), EXTRA (more llama-bench args, e.g. "--repack 0").
# Writes per model <name>.jsonl, <name>.rss and env.txt.
# Summarise with: python -m o1evl.llmbench <out dir>
set -euo pipefail

BIN=${1:?llama.cpp bin dir}
MODELS=${2:?models dir or .gguf file}
OUT=${3:?output dir}
THREADS=${THREADS:-4}
PP=${PP:-128}
TG=${TG:-64}
REPS=${REPS:-3}
read -r -a EXTRA_ARGS <<< "${EXTRA:-}"

REPO=$(cd "$(dirname "$0")/.." && pwd)
export PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
mkdir -p "$OUT"

temps() {
  local z out=""
  for z in /sys/class/thermal/thermal_zone*; do
    [ -r "$z/temp" ] && out+="$(cat "$z/type")=$(( $(cat "$z/temp") / 1000 ))C "
  done
  echo "${out% }"
}

{
  echo "date: $(date -Is)"
  echo "host: $(uname -srm)"
  echo "cpu: $(nproc) cores, $(grep -m1 Features /proc/cpuinfo)"
  echo "mem: $(free -m | awk '/Mem:/ {print $2 " MB total, " $7 " MB available"}')"
  echo "llama.cpp: $("$BIN/llama-bench" --version 2>&1 | head -n1 || true)"
  echo "params: threads=$THREADS pp=$PP tg=$TG reps=$REPS extra=${EXTRA:-}"
} > "$OUT/env.txt"

if [ -f "$MODELS" ]; then files=("$MODELS"); else files=("$MODELS"/*.gguf); fi

for m in "${files[@]}"; do
  name=$(basename "$m" .gguf)
  echo "== $name ($(temps))" | tee -a "$OUT/env.txt"
  python3 -m o1evl.peakrss --out "$OUT/$name.rss" -- \
    "$BIN/llama-bench" -m "$m" -t "$THREADS" -p "$PP" -n "$TG" -r "$REPS" -o jsonl "${EXTRA_ARGS[@]}" \
    > "$OUT/$name.jsonl"
  echo "   done ($(temps))" | tee -a "$OUT/env.txt"
done
