#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
source deploy/runtime/env.sh
exec .venv-sim/bin/python experiments/lento/run.py --execute "$@"
