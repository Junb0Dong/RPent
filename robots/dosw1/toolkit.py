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

"""Lento tools on a DOS-W1 snapshot. Actions are recorded for the station, never sent."""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from robots.dosw1.env_client import Snapshot
from robots.dosw1.executor import Probe, vector
from rpent.dashboard.events import DashboardEventSink
from rpent.session import EnvState
from rpent.tools import Toolkit, ToolResult, tool

# Each grounding is one Molmo call, or two with the cross-view fallback.
MAX_GROUNDS_PER_CELL = 4


class DosW1Toolkit(Toolkit):
    """Offer the five Lento actions per episode turn or an isolated probe."""

    def __init__(
        self,
        source: Snapshot,
        output: Path,
        events: DashboardEventSink,
        *,
        episode: bool = False,
    ) -> None:
        if episode and ("episode" not in source.obs or source.recorded is not None):
            raise ValueError("Expected an episode observation without a recorded probe")
        super().__init__(
            dashboard_events=events,
            state=EnvState(output),
            memory=None,
            action_model_available=False,
        )
        self.source = source
        self.probe = Probe(source.oid, source.origin)
        self.point = None
        self.grounds: list[dict] = []
        self.episode = episode
        self.pending: dict | None = None
        if self.episode:
            self.add_tool(self.finish, replace=True)
            self.add_tools(
                (
                    self._ground_view,
                    self.move_pose,
                    self.move_delta,
                    self.set_gripper,
                )
            )
        else:
            self.add_tools(
                (
                    self.observe,
                    self.ground,
                    self.move_delta,
                    self.get_status,
                    self.stop,
                )
            )

    def _request(self, name: str, **args) -> ToolResult:
        if self.pending is not None:
            return ToolResult(data={"error": "One action per observation"})
        self.pending = {"name": name, "args": args}
        return ToolResult(data={"executed": False, "pending_local_checks": True})

    @tool(uncertain_on_error=False)
    def move_pose(self, arm: Literal["right"], xyz: list[float]) -> ToolResult:
        """Request a listed right-base point in metres, keeping the current orientation."""
        return self._request("move_pose", arm=arm, xyz=vector(xyz, 3))

    @tool(uncertain_on_error=False)
    def set_gripper(
        self, arm: Literal["right"], mode: Literal["open", "close"]
    ) -> ToolResult:
        """Request one right gripper operation at the current stage."""
        return self._request("set_gripper", arm=arm, mode=mode)

    @tool(uncertain_on_error=False)
    def finish(self, success: bool) -> ToolResult:
        """End the episode without changing either arm or releasing the gripper."""
        return self._request("finish", success=success)

    def snapshot_observation_images(self) -> tuple[list[dict], list[bytes]]:
        """Return head, then wrist, in the DOS-W1 deployment order."""
        return [{"camera": name} for name in self.source.rgb], list(self.source.png)

    @tool(readonly=True)
    def observe(self) -> ToolResult:
        """Inspect the right base, joint state and camera images of this observation."""
        meta, images = self.snapshot_observation_images()
        return ToolResult(
            data={
                "state": {
                    "observation_id": self.source.oid,
                    "right": self.source.obs["right"],
                    "frame": "right_base_m",
                    "mode": "proposal_only",
                    "executed": False,
                },
                "images": meta,
            },
            images=images,
        )

    @tool(name="ground", readonly=True)
    def _ground_view(
        self,
        query: Annotated[str, Field(min_length=1, max_length=300)],
        camera: Literal["agentview", "wrist"] = "agentview",
    ) -> ToolResult:
        """Point at a visible surface in one current camera image and measure its right-base xyz.

        Args:
            query: What to point at, such as an object, a part or a surface.
            camera: agentview is the fixed head camera, wrist is the right wrist camera.
        """
        if self.pending is not None:
            return ToolResult(
                data={
                    "error": "An action is already requested in this cell and runs after it ends. "
                    "Ground before the action, or again next turn on the fresh images."
                }
            )
        if len(self.grounds) >= MAX_GROUNDS_PER_CELL:
            return ToolResult(
                data={"error": f"At most {MAX_GROUNDS_PER_CELL} ground calls per cell"}
            )
        try:
            point = self.source.ground(query, camera)
        except ValueError as exc:
            point = {"camera": camera, "query": query, "error": str(exc)}
        self.grounds.append(point)
        return ToolResult(data=point)

    @tool(readonly=True)
    def ground(
        self, query: Literal["red cube"], camera: Literal["head"] = "head"
    ) -> ToolResult:
        """Localize the red cube in the head image using aligned depth."""
        if self.point is None:
            self.point = self.source.locate()
        return ToolResult(data=self.point)

    @tool(uncertain_on_error=False)
    def move_delta(self, arm: Literal["right"], dxyz: list[float]) -> ToolResult:
        """Request a right-base translation in metres from the measured pose."""
        if self.episode:
            return self._request("move_delta", arm=arm, dxyz=vector(dxyz, 3))
        if self.point is None:
            return ToolResult(data={"error": "Ground the red cube first"})
        try:
            return ToolResult(data=self.probe.propose(arm, dxyz, self.point["xyz"]))
        except ValueError as exc:
            return ToolResult(data={"error": str(exc), "executed": False})

    @tool(readonly=True)
    def get_status(self) -> ToolResult:
        """Read the proposal status without querying a driver."""
        return ToolResult(data={"status": self.probe.status, "executed": False})

    @tool(capture_after=False, uncertain_on_error=False)
    def stop(self) -> ToolResult:
        """Discard the pending candidate. This cannot stop physical hardware."""
        self.probe.stop()
        return ToolResult(data={"status": "stopped", "executed": False})

    def get_env_state(
        self, *, command: dict, result: dict, elapsed_s: float
    ) -> ToolResult:
        """Save the input boundary without representing it as post-motion feedback."""
        observed = self.observe()
        state = observed.data["state"]
        with self.state.record_step(
            state=state, command=command, result=result, elapsed_s=elapsed_s
        ) as step:
            for name, image in self.source.rgb.items():
                self.state.save(f"{self.source.oid}-{name}.png", image)
        observed.data.update(step=step, tool_result=result)
        return observed
