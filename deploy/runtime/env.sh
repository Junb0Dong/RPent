#!/usr/bin/env bash
# Source from the workspace root in a fresh process.
export PATH="$PWD/.cache/runtime/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export HF_HOME="$PWD/.cache/hf" HF_HUB_OFFLINE=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1
# RLinf rewrites LIBERO paths on import. Keep writable settings local to RPent.
export LIBERO_CONFIG_PATH="$PWD/.cache/runtime/libero-config"
export YOLO_CONFIG_DIR="$PWD/.cache/runtime/yolo-config" YOLO_OFFLINE=true VLLM_NO_USAGE_STATS=1
mkdir -p "$LIBERO_CONFIG_PATH" "$YOLO_CONFIG_DIR/Ultralytics"
if [[ ! -e $LIBERO_CONFIG_PATH/config.yaml ]]; then
    install -m 600 .cache/libero-config/config.yaml "$LIBERO_CONFIG_PATH/config.yaml"
fi
if [[ ! -e $YOLO_CONFIG_DIR/Ultralytics/settings.json ]]; then
    install -m 600 .cache/yolo-config/Ultralytics/settings.json "$YOLO_CONFIG_DIR/Ultralytics/settings.json"
fi
export OPENAI_API_KEY=EMPTY OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl
export NO_PROXY="localhost,127.0.0.1,${NO_PROXY:-}"
export no_proxy="$NO_PROXY"
export CUDA_COMPAT="$PWD/.cache/cuda-compat/usr/local/cuda-13.2/compat"
export BLACKWELL_PTXAS="$PWD/.venv-infer/lib/python3.11/site-packages/nvidia/cu13/bin/ptxas"
