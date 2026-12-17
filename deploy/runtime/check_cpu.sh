#!/usr/bin/env bash
# Render the smoke case without NVIDIA, using the existing simulation environment.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
source deploy/runtime/env.sh
export CUDA_VISIBLE_DEVICES="" LIBERO_TYPE=standard ROBOT_PLATFORM=LIBERO
export MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa
export PATH="$PWD/.venv-sim/bin:$PATH"
exec .venv-sim/bin/python -m deploy.runtime.cpu
