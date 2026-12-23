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

"""A single high-clearance right-arm probe in the RPent Lento interface."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from rpent.robots.prompt_bundle import PromptBundle
from rpent.robots.robot_spec import RobotSpec, RunConfig

if TYPE_CHECKING:
    from rpent.dashboard.events import DashboardEventSink
    from rpent.tools import Toolkit


def _add(parser: argparse.ArgumentParser, use_dashboard: bool) -> None:
    parser.add_argument("--w1-snapshot", type=Path, required=not use_dashboard)
    parser.add_argument("--w1-calibration", type=Path, required=not use_dashboard)
    parser.add_argument(
        "--w1-recorded", type=Path, help="Recorded Lento probe result with Molmo points"
    )


def _parse(args: argparse.Namespace) -> RunConfig:
    tag = "dosw1_" + uuid4().hex[:12]
    return RunConfig(
        recipe_tag=tag,
        output_dir=Path(args.output_dir or Path("outputs") / tag),
        prompt_vars={
            "task_language": "Locate the red cube. Propose one 3 mm horizontal step toward it with the right arm."
        },
        task_desc={"env": "dosw1", "mode": "proposal_only", "arm": "right"},
        use_memory=False,
    )


def _runtime(
    args: argparse.Namespace,
    output_dir: Path,
    dashboard_events: DashboardEventSink,
    components: set[str] | None,
) -> tuple[list, dict]:
    if components is not None and "env" not in components:
        return [], {}
    from robots.dosw1.env_client import Snapshot

    source = Snapshot(args.w1_snapshot, args.w1_calibration, args.w1_recorded)
    if args.w1_recorded is None:
        from components.models.molmo.client import MolmoClient

        source.grounder = MolmoClient(args.inference_context.grounder)
    return [], {"source": source}


def get_robot_spec() -> RobotSpec:
    """Register the station without spawning daemons or initializing hardware."""
    return RobotSpec(
        name="dosw1",
        is_real_robot=True,
        supports_no_am=True,
        prompts=PromptBundle(
            system=lambda *_: (
                "Use observe and ground(query='red cube', camera='head'). Propose one move_delta(arm='right', dxyz=[dx,dy,0.0]) in right base metres. No physical execution. Stop on uncertainty."
            ),
            user=lambda *_: "{{task_language}}",
        ),
        add_cli_args=_add,
        parse_config=_parse,
        init_runtime=_runtime,
    )


def get_toolkit(
    *,
    runtime_kwargs: dict[str, Any],
    dashboard_events: DashboardEventSink,
    config: RunConfig,
) -> Toolkit:
    """Use the same toolkit for archived and endpoint-backed grounding."""
    from robots.dosw1.toolkit import DosW1Toolkit

    return DosW1Toolkit(runtime_kwargs["source"], config.output_dir, dashboard_events)
