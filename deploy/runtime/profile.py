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

"""Resolve PRO 6K resources and RUAInfer paths before starting any services."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, PositiveInt

from experiments.lento.plan import ROOT, Settings, read_yaml


class _Resources(Settings):
    replicas: Literal[1]
    gpu_type: str
    gpus_per_instance: Literal[2]
    cpu: PositiveInt
    memory_gib: PositiveInt
    shared_memory_gib: PositiveInt


class _Runtime(Settings):
    timeout: str = Field(pattern=r"^[1-9][0-9]*[smh]$")
    fault_tolerance: Literal[False]
    # Linked environments must resolve to the same absolute paths inside the job.
    mount_path: str = str(ROOT.parent)
    simulation_gpu: Literal[0, 1]


class _Inference(Settings):
    config: str
    timeout_s: PositiveInt


class Profile(Settings):
    """Platform settings shared by preview, submission and execution."""

    resources: _Resources
    runtime: _Runtime
    inference: _Inference

    def render(self, checkpoint: str) -> dict:
        """Resolve weight paths for RUAInfer before copying the YAML into a run."""
        config = read_yaml(ROOT / self.inference.config)
        endpoints = config["endpoints"]
        roles = config["roles"]
        planner = endpoints[roles["planner"]]
        planner["model"] = str(ROOT / "checkpoints" / checkpoint)
        grounder = endpoints[roles["grounder"]]
        grounder["model"] = str(ROOT / grounder["model"])
        options = endpoints[roles["segmenter"]]["options"]
        for key in ("detector_checkpoint", "matcher_checkpoint"):
            options[key] = str(ROOT / options[key])
        return config
