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

"""Input checks shared by the DOS-W1 snapshot and the proposal probe."""

from __future__ import annotations

import math
from dataclasses import dataclass


def vector(value: list, size: int) -> list:
    """Reject non-JSON or non-finite vectors, including booleans."""
    if (
        not isinstance(value, list)
        or len(value) != size
        or not all(type(x) in (float, int) and math.isfinite(x) for x in value)
    ):
        raise ValueError(f"Expected {size} finite numbers")
    return value


def check_reply(data: dict, oid: str, phase: str) -> None:
    """Check a response against the immutable observation and planner."""
    if (
        data["id"] != oid
        or data["phase"] != phase
        or data["executed"] is not False
        or data["model"].split("/")[-1] != "Lento-1.0"
    ):
        raise ValueError("Unexpected worker receipt")


@dataclass
class Probe:
    """Accept at most one horizontal 3 mm candidate per observation."""

    oid: str
    origin: list
    proposal: dict | None = None
    status: str = "observed"

    def propose(self, arm: str, delta: list, target: list) -> dict:
        """Validate a right-base translation before any site-side checks."""
        if self.status != "observed":
            raise ValueError("A new observation is required")
        self.status = "rejected"
        dx, dy, dz = vector(delta, 3)
        tx, ty, _ = vector(target, 3)
        x, y, z = vector(self.origin, 3)
        dist = math.hypot(dx, dy)
        reach = math.hypot(tx - x, ty - y)
        if (
            arm != "right"
            or z <= 0.18
            or dz != 0
            or not 0.0029 <= dist <= 0.0031
            or reach <= 0.01
            or dx * (tx - x) + dy * (ty - y) < 0.98 * reach * dist
        ):
            raise ValueError(
                "Expected one high, horizontal right-arm probe toward the target"
            )
        self.proposal = {"arm": arm, "dxyz": list(delta)}
        self.status = "proposed"
        return {
            "status": self.status,
            "executed": False,
            "observation_id": self.oid,
            "proposal": self.proposal,
        }

    def stop(self) -> None:
        """Discard an uncommitted proposal."""
        self.status = "stopped"
        self.proposal = None
