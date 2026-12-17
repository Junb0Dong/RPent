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

"""Translate a Lento configuration into the existing LIBERO CLI contract."""

from __future__ import annotations

import json
from itertools import product
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt

ROOT = Path(__file__).resolve().parents[2]
OUTPUTS = ROOT / "outputs/experiments/lento"
Suite = Literal["libero_object", "libero_spatial", "libero_goal", "libero_10"]
Task = Annotated[int, Field(ge=0, lt=10)]
Label = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")]


class Settings(BaseModel):
    """Reject unrecognized parameters and implicit type conversions."""

    model_config = ConfigDict(extra="forbid", strict=True)


class Case(Settings):
    """Identify one standard LIBERO initial state."""

    suite: Suite
    task: Task
    seed: NonNegativeInt

    @property
    def directory(self) -> Path:
        """Return this case's path relative to a run."""
        return (
            Path("episodes")
            / self.suite
            / f"task_{self.task:02}"
            / f"seed_{self.seed:03}"
        )


class _Environment(Case):
    libero_type: Literal["standard"]
    reset_protocol: Literal["upstream", "seeded", "lento", "xr3"]


class _Planner(Settings):
    type: Literal["stateless"]
    backend: Literal["api"]
    policy_mode: Literal["code"]
    code_api: Literal["lento"]
    checkpoint: Label
    enable_thinking: bool
    code_explanation: bool
    tool_choice: Literal["auto", "required", "python"]
    omit_reasoning_effort: bool


class _Perception(Settings):
    pointing_mode: Literal["molmo", "pixel"]
    map: bool
    async_observer: Literal[False]


class _Budget(Settings):
    max_cells: PositiveInt
    code_max_calls: PositiveInt
    code_timeout_s: PositiveInt


class Experiment(Settings):
    """A turn-based Lento experiment independent of service placement."""

    name: Label
    variant: Label
    robot: Literal["libero"]
    environment: _Environment
    planner: _Planner
    perception: _Perception
    budget: _Budget

    @classmethod
    def load(cls, path: Path) -> Experiment:
        """Merge one base file with section overrides relative to the child."""
        data = read_yaml(path)
        if "extends" in data:
            parent = data.pop("extends")
            if not isinstance(parent, str):
                raise ValueError(f"Expected a base YAML filename, got {parent!r}")
            base = read_yaml(path.parent / parent)
            for key, value in data.items():
                if isinstance(value, dict) and isinstance(base.get(key), dict):
                    base[key].update(value)
                else:
                    base[key] = value
            data = base
        return cls.model_validate(data)

    @property
    def roles(self) -> list[str]:
        """Return the services needed by the configured observations."""
        roles = ["planner"]
        if self.perception.pointing_mode == "molmo":
            roles.append("grounder")
        if self.perception.map:
            roles.append("segmenter")
        return roles

    def command(self, case: Case, url: str, device: int, output: Path) -> list[str]:
        """Build argv for one episode, keeping JSON and paths as single arguments."""
        p = self.planner
        settings = {
            "extra_body": {
                "chat_template_kwargs": {"enable_thinking": p.enable_thinking}
            },
            "omit_reasoning_effort": p.omit_reasoning_effort,
        }
        # fmt: off
        return [
            str(ROOT / ".venv-sim/bin/rpent"),
            "--robot", self.robot, "--libero-type", self.environment.libero_type,
            "--suite", case.suite, "--task", str(case.task), "--seed", str(case.seed),
            "--env-cuda-device", str(device), "--reset-protocol", self.environment.reset_protocol,
            "--planner", p.type, "--stateless-backend", p.backend,
            "--policy-mode", p.policy_mode, "--code-api", p.code_api,
            "--ruainfer-url", url, "--pointing-mode", self.perception.pointing_mode,
            "--map" if self.perception.map else "--no-map", "--no-async-observer",
            "--code-explanation" if p.code_explanation else "--no-code-explanation",
            "--stateless-tool-choice", p.tool_choice,
            "--model-settings", json.dumps(settings, separators=(",", ":")),
            "--max-cells", str(self.budget.max_cells),
            "--code-max-calls", str(self.budget.code_max_calls),
            "--code-timeout-s", str(self.budget.code_timeout_s),
            "--output-dir", str(output),
        ]
        # fmt: on


def read_yaml(path: Path) -> dict:
    """Load a YAML mapping from a local configuration file."""
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(
            f"Expected a YAML mapping in {path}, got {type(data).__name__}"
        )
    return data


class _Matrix(Settings):
    suites: list[Suite]
    tasks: list[Task]
    seeds: list[NonNegativeInt]


def cases_for(
    experiment: Experiment, suite: Path | None, shard: str | None
) -> list[Case]:
    """Expand a Cartesian product and select a one-based I/N partition."""
    if suite is None:
        if shard:
            raise ValueError("--shard requires --suite")
        env = experiment.environment
        return [Case(suite=env.suite, task=env.task, seed=env.seed)]
    matrix = _Matrix.model_validate(read_yaml(suite))
    for field, values in matrix.model_dump().items():
        if not values or len(values) != len(set(values)):
            raise ValueError(f"Expected unique nonempty {field}, got {values}")
    cases = [
        Case(suite=s, task=t, seed=i)
        for s, t, i in product(matrix.suites, matrix.tasks, matrix.seeds)
    ]
    if shard:
        index, count = map(int, shard.split("/"))
        if not 1 <= index <= count <= len(cases):
            raise ValueError(
                f"Expected I/N with 1 <= I <= N <= {len(cases)}, got {shard}"
            )
        cases = cases[index - 1 :: count]
    return cases
