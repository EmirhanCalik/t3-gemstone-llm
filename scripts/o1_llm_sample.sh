#!/usr/bin/env bash
# One fixed scene-summary prompt per model and language, to judge answer quality and
# end-to-end speed.
#
#   scripts/o1_llm_sample.sh <llama.cpp/build/bin> <models dir> <out dir>
#
# Env: THREADS (4), NGEN (128), LANGS ("tr en").
# Writes <out>/<name>.<lang>.txt: the answer followed by llama.cpp's timing lines.
# Qwen3 models get the "/no_think" switch: llama-completion does not pass
# enable_thinking to the chat template.
set -euo pipefail

BIN=${1:?llama.cpp bin dir}
MODELS=${2:?models dir}
OUT=${3:?output dir}
THREADS=${THREADS:-4}
NGEN=${NGEN:-128}
LANGS=${LANGS:-"tr en"}
mkdir -p "$OUT"

SYS_tr='Sen bir kamera asistanısın. Sana nesne tespitlerini JSON olarak veririm. Sahneyi 2-3 kısa Türkçe cümleyle anlat. Uydurma; yalnızca JSON'"'"'daki nesneleri kullan.'
SYS_en='You are a camera assistant. I give you object detections as JSON. Describe the scene in 2-3 short English sentences. Do not invent anything; use only the objects in the JSON.'
PROMPT='{"frame":412,"image":[1280,720],"detections":[{"label":"person","score":0.91,"box":[102,180,260,640]},{"label":"person","score":0.84,"box":[880,200,1010,600]},{"label":"car","score":0.77,"box":[400,350,760,560]},{"label":"dog","score":0.62,"box":[300,520,380,620]}]}'

for m in "$MODELS"/*.gguf; do
  name=$(basename "$m" .gguf)
  prompt=$PROMPT
  case "${name,,}" in qwen3*) prompt="$PROMPT /no_think" ;; esac
  for lang in $LANGS; do
    sys_var="SYS_$lang"
    sys=${!sys_var:?unknown language $lang}
    echo "== $name ($lang)"
    "$BIN/llama-completion" -m "$m" -t "$THREADS" -c 1024 -n "$NGEN" --temp 0 --seed 1 \
      --repeat-penalty 1.1 --jinja -st -sys "$sys" -p "$prompt" \
      > "$OUT/$name.$lang.txt" 2> "$OUT/$name.$lang.log" < /dev/null \
      || echo "   failed, see $name.$lang.log"
    grep -E "prompt eval time|eval time|load time" "$OUT/$name.$lang.log" \
      >> "$OUT/$name.$lang.txt" || true
  done
done
