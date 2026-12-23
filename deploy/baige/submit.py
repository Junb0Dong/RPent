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

"""Preview offline, query the queue, or explicitly submit one Baige job."""

from __future__ import annotations

import argparse
import fcntl
import json
import re
import shlex
import subprocess
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlencode

import yaml

from deploy.runtime.stack import RUNTIME, revision
from experiments.lento.plan import ROOT
from experiments.lento.run import Run, add_arguments

JOBS = ROOT / "outputs/jobs"
LEGACY = ROOT / "outputs/legacy/runs"
TERMINAL = {"succeeded", "failed", "stopped", "completed", "terminated", "deleted"}


def _settings() -> dict[str, str]:
    required = {"AIHC_QUEUE_ID", "AIHC_IMAGE", "AIHC_DATASET_ID", "AIHC_SOURCE_PATH"}
    path = ROOT / "deploy/baige/job.env"
    data = {}
    for line in path.read_text().splitlines():
        tokens = shlex.split(line, comments=True)
        if not tokens:
            continue
        key, _, value = tokens[0].partition("=")
        if key not in required or not value or len(tokens) != 1:
            raise ValueError(
                f"Expected a nonempty setting from {sorted(required)} in {path}"
            )
        data[key] = value
    if required != data.keys():
        raise ValueError(f"Missing {sorted(required - data.keys())} in {path}")
    return data


def _api(queue: str, action: str, payload: dict) -> dict:
    params = {"action": action, "resourcePoolId": "aihc-serverless"}
    if action == "CreateJob":
        params["queueID"] = queue
    raw = subprocess.check_output(
        [
            RUNTIME / "bin/aihc",
            "curl",
            "/?" + urlencode(params),
            "-X",
            "POST",
            "-H",
            "X-API-Version: v2",
            "-d",
            json.dumps(payload),
        ],
        text=True,
        timeout=60,
    )
    # aihc may print an update notice before the status line.
    start = raw.find("HTTP Status:")
    if start < 0:
        raise ValueError(f"{action} failed: expected an HTTP status line from aihc")
    raw = raw[start:]
    response = json.loads(raw[raw.index("{") :])
    if response.get("code") or not raw.startswith("HTTP Status: 200"):
        raise ValueError(
            f"{action} failed: {response.get('code')} {response.get('message')}"
        )
    return response


def _jobs(queue: str) -> list[dict]:
    data = _api(
        queue,
        "DescribeJobs",
        {"queue": queue, "name": "lento", "pageNumber": 1, "pageSize": 100},
    )
    jobs = data["jobs"] or []
    if data["totalCount"] > len(jobs):
        raise ValueError("Incomplete job listing, check the remaining pages in Baige")
    return jobs


def _arguments(args: argparse.Namespace, run: Run) -> list[str]:
    options = ["--signature", run.signature]
    for field in ("config", "deployment", "suite", "resume"):
        path = getattr(args, field)
        if path:
            options += ["--" + field, str(path.resolve().relative_to(ROOT))]
    if args.shard:
        options += ["--shard", args.shard]
    return options


def job_spec(run: Run, cfg: dict, name: str, options: list[str]) -> dict:
    """Build the single-node PyTorch job for the shared read-write PFS mount."""
    resources = run.profile.resources
    runtime = run.profile.runtime
    if Path(runtime.mount_path) != ROOT.parent or cfg["AIHC_SOURCE_PATH"] != str(
        ROOT.parent
    ):
        raise ValueError(
            f"Expected PFS source and mount at {ROOT.parent} for linked environments"
        )
    quantities = {
        resources.gpu_type: resources.gpus_per_instance,
        "cpu": resources.cpu,
        "memory": resources.memory_gib,
        "sharedMemory": resources.shared_memory_gib,
    }
    command = shlex.join(
        [
            "timeout",
            "-k",
            "30s",
            runtime.timeout,
            "bash",
            str(ROOT / "deploy/baige/entrypoint.sh"),
            *options,
        ]
    )
    return {
        "name": name,
        "jobType": "PyTorchJob",
        "visibleScope": 0,
        "priority": "normal",
        "command": command,
        "jobSpec": {
            "replicas": resources.replicas,
            "image": cfg["AIHC_IMAGE"],
            "resources": [
                {"name": key, "quantity": val} for key, val in quantities.items()
            ],
            "envs": [
                {
                    "name": "NVIDIA_DRIVER_CAPABILITIES",
                    "value": "compute,utility,graphics",
                },
                {"name": "RPENT_REVISION", "value": revision(ROOT)},
                {"name": "RUAINFER_REVISION", "value": revision(RUNTIME / "RUAInfer")},
            ],
            "enableRDMA": False,
            "hostNetwork": False,
        },
        "datasources": [
            {
                "type": "dataset",
                "id": cfg["AIHC_DATASET_ID"],
                "sourcePath": cfg["AIHC_SOURCE_PATH"],
                "mountPath": runtime.mount_path,
                "options": {"datasetVersion": "1", "readOnly": False},
            }
        ],
        "faultTolerance": runtime.fault_tolerance,
    }


def _is_terminal(job: dict) -> bool:
    status = job["status"].lower()
    if status == "manualtermination":
        # Wait for Baige to confirm shutdown before releasing the duplicate guard.
        return bool(job.get("finishedAt")) and "pods" in job and not job["pods"]
    return status in TERMINAL


def _submit(queue: str, spec: dict) -> str:
    name = spec["name"]
    JOBS.mkdir(parents=True, exist_ok=True)
    receipt = JOBS / f"{name}.json"
    with ExitStack() as stack:
        lock = stack.enter_context((JOBS / ".submit.lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        legacy_lock = LEGACY / ".submit.lock"
        if legacy_lock.exists():
            previous = stack.enter_context(legacy_lock.open("r"))
            fcntl.flock(previous, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if receipt.exists() or (LEGACY / receipt.name).exists():
            raise ValueError(f"Found an existing receipt for {name}")
        for job in _jobs(queue):
            if job["name"] == name or not _is_terminal(job):
                raise ValueError(f"Conflicting job {job['name']} ({job['status']})")
        result = _api(queue, "CreateJob", spec)
        with receipt.open("x") as stream:
            json.dump(
                {"queue": queue, "spec": spec, "result": result}, stream, indent=2
            )
        if not result.get("jobId"):
            raise ValueError(f"Missing job ID, inspect the queue and {receipt}")
        return result["jobId"]


def main() -> None:
    """Contact AIHC only for status or an explicit named submit operation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("check", "status", "submit"), nargs="?", default="check"
    )
    parser.add_argument("--name", help="Unique job name starting with lento-")
    add_arguments(parser)
    args = parser.parse_args()
    try:
        cfg = _settings()
        queue = cfg["AIHC_QUEUE_ID"]
        if args.action == "status":
            for job in _jobs(queue):
                print(
                    job["jobId"],
                    job["name"],
                    job["status"],
                    job.get("gpuCount"),
                    job["createdAt"],
                )
            return
        if args.action == "submit" and not args.name:
            parser.error("submit requires --name")
        name = args.name or "lento-preview"
        if not re.fullmatch(r"lento-[a-z0-9][a-z0-9-]*", name):
            parser.error("Expected a name like lento-libero-d-01")
        run = Run(args)
        pending = run.preview()["count"]
        if not pending and args.action == "submit":
            parser.error("All episodes already have valid results")
        options = _arguments(args, run)
        subprocess.run(
            ["bash", "deploy/runtime/check.sh", *options],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        spec = job_spec(run, cfg, name, options)
        if args.action == "check":
            print(
                json.dumps(
                    {
                        "roles": run.experiment.roles,
                        "cases": pending,
                        "spec": spec,
                    },
                    indent=2,
                )
            )
        else:
            print(json.dumps({"name": name, "jobId": _submit(queue, spec)}))
    except (
        OSError,
        ValueError,
        KeyError,
        yaml.YAMLError,
        subprocess.SubprocessError,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
