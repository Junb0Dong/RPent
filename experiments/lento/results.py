# Copyright 2026 The RPent Authors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Read the native LIBERO verdict for summaries and resumable batches."""

from __future__ import annotations

import json
from pathlib import Path

from experiments.lento.plan import Case


def episode_path(directory: Path, entry: dict) -> Path:
    """Keep interrupted attempts intact when retrying a case."""
    path = directory / Case.model_validate(entry["case"]).directory
    return path if not entry["attempt"] else path / f"retry_{entry['attempt']}"


def outcome(path: Path, expected: dict | None = None) -> dict:
    """Classify missing, malformed, invalid and valid attempts separately."""
    if not path.is_file():
        return {"status": "missing", "reason": "missing_result"}
    try:
        result = json.loads(path.read_text())
    except (ValueError, UnicodeError):
        return {"status": "invalid", "reason": "unreadable_result"}
    if not isinstance(result, dict) or not isinstance(result.get("task"), dict):
        return {"status": "invalid", "reason": "malformed_result"}
    if expected is not None and result["task"] != expected:
        return {"status": "invalid", "reason": "unexpected_task"}
    status = "invalid"
    if result.get("valid") is True and type(result.get("environment_success")) is bool:
        status = "success" if result["environment_success"] else "failure"
    return {
        "status": status,
        "reason": result.get("termination_reason"),
        "elapsed_s": result.get("elapsed_s"),
        "task": result["task"],
    }
