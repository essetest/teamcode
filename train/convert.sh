#!/usr/bin/env bash
# LoRA → GGUF 변환. 사용: convert.sh <llama.cpp 소스> <safetensors 기반 모델> <LoRA 폴더> <출력.gguf>
set -euo pipefail
PY=${PY:-python}
"$PY" "$1/convert_lora_to_gguf.py" --base "$2" --outtype f16 --outfile "$4" "$3"
ls -l "$4"
