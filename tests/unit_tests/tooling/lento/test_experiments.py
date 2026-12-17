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

"""Offline regression tests for Lento configuration, run ownership and results."""

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from experiments.lento import run
from experiments.lento.plan import ROOT
from experiments.lento.summarize import summarize

CONFIG = ROOT / "experiments/lento/configs"


def _run(*options):
    parser = argparse.ArgumentParser()
    run.add_arguments(parser)
    return run.Run(parser.parse_args([str(arg) for arg in options]))


def test_baseline_and_ablation_match_libero_protocol():
    baseline = _run()
    ablation = _run("--config", CONFIG / "no_map.yaml")
    assert baseline.experiment.roles == ["planner", "grounder", "segmenter"]
    assert ablation.experiment.roles == ["planner", "grounder"]
    args = baseline.preview()["commands"][0]
    other = ablation.preview()["commands"][0]
    assert args == ["--map" if s == "--no-map" else s for s in other]
    assert "--no-map" in other and "--map" in args
    for option in ("--no-async-observer", "--no-code-explanation"):
        assert option in args
    for key, expected in {
        "reset-protocol": "lento",
        "env-cuda-device": "1",
        "planner": "stateless",
        "stateless-backend": "api",
        "pointing-mode": "molmo",
        "code-api": "lento",
        "max-cells": "60",
        "code-max-calls": "32",
        "code-timeout-s": "600",
    }.items():
        assert args[args.index("--" + key) + 1] == expected
    assert json.loads(args[args.index("--model-settings") + 1]) == {
        "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
        "omit_reasoning_effort": True,
    }
    endpoints = baseline.inference["endpoints"]
    assert endpoints["lento"]["gpus"] == [0]
    assert endpoints["lento"]["dtype"] == "bfloat16"
    assert endpoints["lento"]["model"] == str(ROOT / "checkpoints/Lento-1.0")
    assert endpoints["molmo"]["gpus"] == endpoints["fastseg"]["gpus"] == [1]
    assert endpoints["molmo"]["env"]["VLLM_MAX_STOP_STRINGS"] == "5"
    assert "VLLM_MAX_STOP_STRINGS" not in endpoints["lento"]["env"]


def test_matrix_partitions_match_in_d_and_b():
    matrix = CONFIG / "suites/libero.yaml"
    left = _run("--suite", matrix, "--shard", "1/2").cases
    right = _run("--suite", matrix, "--shard", "2/2").cases
    other = _run("--config", CONFIG / "no_map.yaml", "--suite", matrix).cases
    assert len(left) == len(right) == 60
    assert len({c.directory for c in left + right}) == 120
    assert other[::2] == left and other[1::2] == right
    with pytest.raises(ValueError, match="1 <= I"):
        _run("--suite", matrix, "--shard", "0/4")


def test_invalid_overrides_and_duplicate_cases_fail_before_launch(tmp_path):
    child = tmp_path / "bad.yaml"
    child.write_text(
        f"extends: {CONFIG / 'base.yaml'}\nname: test\nvariant: D\nperception: {{maps: false}}"
    )
    with pytest.raises(ValueError, match="maps"):
        _run("--config", child)
    child.write_text("suites: [libero_object]\ntasks: [0, 0]\nseeds: [0]")
    with pytest.raises(ValueError, match="unique"):
        _run("--suite", child)


def test_batch_cli_is_offline_by_default(tmp_path):
    command = [
        sys.executable,
        str(CONFIG.parent / "batch.py"),
        "--suite",
        str(CONFIG / "suites/smoke.yaml"),
    ]
    preview = json.loads(subprocess.check_output(command, cwd=tmp_path))
    assert preview["count"] == 1
    assert preview["commands"][0][-1].endswith("libero_object/task_00/seed_000")
    assert not list(tmp_path.iterdir())


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "OUTPUTS", tmp_path / "runs")
    monkeypatch.setenv("RPENT_REVISION", "sim-test")
    monkeypatch.setenv("RUAINFER_REVISION", "infer-test")
    return run.OUTPUTS


def test_resume_preserves_valid_failures_and_retries_incomplete_cases(
    workspace, monkeypatch, tmp_path
):
    matrix = tmp_path / "suite.yaml"
    matrix.write_text("suites: [libero_goal]\ntasks: [0]\nseeds: [0, 1, 2]")
    calls = []
    states = []

    def external(command, **kwargs):
        argv = list(map(str, command))
        if "--state-dir" in argv:
            states.append(argv[argv.index("--state-dir") + 1])
        if "--output-dir" in argv:
            seed = int(argv[argv.index("--seed") + 1])
            calls.append(seed)
            directory = Path(argv[-1])
            if seed != 2 or calls.count(seed) > 1:
                data = {
                    "task": {"suite": "libero_goal", "task": 0, "seed": seed},
                    "valid": seed != 1 or calls.count(seed) > 1,
                    "environment_success": seed != 0,
                    "finish_status": "success",
                }
                (directory / "result.json").write_text(json.dumps(data))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(subprocess, "run", external)
    assert _run("--suite", matrix).execute({}) == 1
    (folder,) = workspace.iterdir()
    _, before = summarize(folder, tmp_path / "summaries")
    assert (
        before["all"]["missing"]
        == before["all"]["invalid"]
        == before["all"]["failure"]
        == 1
    )
    assert states[0] == states[1]
    with pytest.raises(ValueError, match="differs"):
        _run("--suite", matrix, "--resume", folder, "--config", CONFIG / "no_map.yaml")
    retry = _run("--suite", matrix, "--resume", folder)
    preview = retry.preview()
    assert preview["count"] == 2
    assert all(cmd[-1].endswith("/retry_1") for cmd in preview["commands"])
    assert not list(folder.rglob("retry_1"))
    assert retry.execute({}) == 0
    complete = _run("--suite", matrix, "--resume", folder)
    assert complete.preview()["count"] == 0
    assert complete.execute({}) == 0
    assert calls == [0, 1, 2, 1, 2]
    assert len(states) == 4 and states[2] == states[3] != states[0]
    assert len(list(folder.rglob("result.json"))) == 4
    out, after = summarize(workspace, tmp_path / "summaries")
    assert after["all"]["planned"] == 3
    assert after["all"]["success_rate"] == 2 / 3
    with (out / "episodes.csv").open() as stream:
        assert len(list(csv.DictReader(stream))) == 3


def test_health_failure_stops_only_attempt_stack(workspace, monkeypatch):
    commands = []

    def external(command, **kwargs):
        commands.append(command)
        if "check-inference" in command:
            raise subprocess.CalledProcessError(1, command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", external)
    with pytest.raises(subprocess.CalledProcessError):
        _run().execute({})
    launch, health, stop = commands
    assert "serve" in launch and "check-inference" in health and "stop" in stop
    assert launch[launch.index("--state-dir") + 1] == stop[-1]
    assert stop[-1].is_relative_to(workspace)


def test_legacy_pairing_uses_only_unambiguous_valid_results(tmp_path):
    for name, success in (("D-a", True), ("B-a", False), ("B-b", 1), ("D-b", None)):
        folder = tmp_path / name
        (folder / "episode").mkdir(parents=True)
        (folder / "job.log").touch()
        if success is not None:
            data = {
                "task": {"suite": "libero_object", "task": 0, "seed": 0},
                "valid": True,
                "environment_success": success,
            }
            (folder / "episode/result.json").write_text(json.dumps(data))
    _, stats = summarize(tmp_path, tmp_path / "stats")
    assert stats["all"]["planned"] == 4
    assert stats["all"]["valid"] == 2
    assert stats["all"]["invalid"] == stats["all"]["missing"] == 1
    assert stats["paired"]["D_minus_B"] == 1
    assert stats["paired"]["count"] == 1
