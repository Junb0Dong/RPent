#!/usr/bin/env bash
set -euo pipefail
nvidia-smi --query-gpu=index,name,memory.total,driver_version --format=csv
df -h /dev/shm
.venv-sim/bin/python - "$1" <<'PY'
import sys

from rpent.utils.egl import configure_egl_device

configure_egl_device(int(sys.argv[1]))
import mujoco

ctx = mujoco.GLContext(64, 64)
ctx.make_current()
ctx.free()
print("MuJoCo EGL OK")
PY
mkdir -p /dev/shm/ruainfer/media

# Only the inference process and its children need CUDA 13.2 forward compatibility.
shift
export FLASHINFER_WORKSPACE_BASE="$PWD/.cache/gpu/pro6k-cu130"
export TRITON_CACHE_DIR="$FLASHINFER_WORKSPACE_BASE/triton"
export LD_LIBRARY_PATH="$CUDA_COMPAT${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export TRITON_PTXAS_BLACKWELL_PATH="$BLACKWELL_PTXAS"
export PATH="$PWD/.venv-infer/bin:$PATH"
.venv-infer/bin/python - <<'PY'
import torch
from vllm.vllm_flash_attn import flash_attn_varlen_func

if torch.cuda.device_count() != 2:
    raise SystemExit(f"Expected two visible GPUs, found {torch.cuda.device_count()}")
for i in range(2):
    with torch.cuda.device(i):
        print(i, torch.cuda.get_device_name(i), torch.cuda.get_device_capability(i))
        cu = torch.tensor([0, 16], device="cuda", dtype=torch.int32)
        for d in (72, 128 if i else 256):
            q = torch.ones((16, 2, d), device="cuda", dtype=torch.bfloat16)
            result = flash_attn_varlen_func(q, q, q, 16, cu, 16, cu, fa_version=2)
            torch.testing.assert_close(result, q)
        print(f"GPU {i} FlashAttention 2 BF16 OK")
PY
exec "$@"
