#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source_root=$(cd "${1:-../lento-baige}" && pwd -P)

# Check every destination before creating links. Never follow a symlinked parent.
for dir in checkpoints datasets outputs outputs/{legacy,jobs,logs,experiments,experiments/lento,summaries} .cache .cache/runtime; do
    if [[ -L $dir || ( -e $dir && ! -d $dir ) ]]; then
        echo "Expected a local directory at $dir, found a file or link" >&2
        exit 1
    fi
done
links=(
    .venv-sim:sim .venv-infer:infer
    datasets/libero:assets/libero
    .cache/hf:hf .cache/uv:uv-cache .cache/gpu:gpu-cache
    .cache/cuda-compat:cuda-compat .cache/libero-config:libero-config
    .cache/yolo-config:yolo-config .cache/runtime/python:python
    .cache/runtime/bin:bin .cache/runtime/RUAInfer:RUAInfer
    .cache/runtime/fastsam.sha256:fastsam.sha256
    outputs/legacy/runs:runs outputs/legacy/logs:logs
)
for model in Lento-1.0 Molmo2-8B FastSAM-x.pt siglip2-base-patch16-224; do
    links+=("checkpoints/$model:models/$model")
done
for pair in "${links[@]}"; do
    dest=${pair%%:*}
    src=$source_root/${pair#*:}
    [[ -e $src ]] || { echo "Missing resource $src" >&2; exit 1; }
    if [[ -L $dest && $dest -ef $src ]]; then continue; fi
    if [[ -e $dest || -L $dest ]]; then
        echo "Expected $dest to link to $src, found a different target or local file" >&2
        exit 1
    fi
done
mkdir -p checkpoints datasets .cache/runtime outputs/{legacy,jobs,logs,experiments/lento,summaries}
for pair in "${links[@]}"; do
    dest=${pair%%:*}
    [[ -L $dest ]] || ln -sT "$source_root/${pair#*:}" "$dest"
done
echo "Verified ${#links[@]} resource links in $PWD"
