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

"""Check local files offline and scope one RUAInfer stack to a run."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from typing import TextIO

import yaml

from deploy.runtime.profile import Profile
from experiments.lento.plan import ROOT

RUA = ROOT / ".venv-infer/bin/ruainfer"
RPENT = ROOT / ".venv-sim/bin/rpent"
RUNTIME = ROOT / ".cache/runtime"


def revision(repo: Path) -> str:
    """Read a revision on the submitter, where both Git checkouts are available."""
    return subprocess.check_output(
        ["git", "-C", repo, "rev-parse", "HEAD"], text=True
    ).strip()


def _weights(folder: Path) -> str:
    index = json.loads((folder / "model.safetensors.index.json").read_text())
    shards = set(index["weight_map"].values())
    metadata = json.loads(
        (ROOT / f"outputs/legacy/logs/{folder.name}.json").read_text()
    )
    sizes = {
        row["rfilename"]: row["size"]
        for row in metadata["siblings"]
        if row["rfilename"].endswith(".safetensors")
    }
    if not shards or shards != sizes.keys():
        raise ValueError(f"Shard index for {folder} differs from the download manifest")
    for name, expected in sizes.items():
        actual = (folder / name).stat().st_size
        if actual != expected:
            raise ValueError(
                f"Expected {expected} bytes in {folder / name}, got {actual}"
            )
    return metadata["sha"]


def check_local(config: dict, roles: list[str]) -> dict:
    """Validate the selected weights, sandbox, CLI and offline service plan."""
    for path in (RUA, RPENT, RUNTIME / "bin/nono", Path(os.environ["BLACKWELL_PTXAS"])):
        if not os.access(path, os.X_OK):
            raise ValueError(f"Expected an executable at {path}")
    compat = Path(os.environ["CUDA_COMPAT"])
    files = [compat / "libcuda.so.1", compat / "libnvidia-ptxjitcompiler.so.1"]
    assets = ROOT / "datasets/libero"
    installed = ROOT / ".venv-sim/lib/python3.11/site-packages/libero/libero/assets"
    if not (assets / "scenes").is_dir() or not installed.samefile(assets):
        raise ValueError(f"Expected LIBERO scenes in {assets} linked from {installed}")
    versions = {}
    for role in roles:
        endpoint = config["endpoints"][config["roles"][role]]
        if role == "segmenter":
            opts = endpoint["options"]
            detector = Path(opts["detector_checkpoint"])
            matcher = Path(opts["matcher_checkpoint"])
            files += [matcher / "model.safetensors", matcher / "config.json"]
            metadata = ROOT / f"outputs/legacy/logs/{matcher.name}.json"
            versions[matcher.name] = json.loads(metadata.read_text())["sha"]
            digest = hashlib.sha256()
            with detector.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            versions[detector.name] = digest.hexdigest()
            if (
                digest.hexdigest()
                != (RUNTIME / "fastsam.sha256").read_text().split()[0]
            ):
                raise ValueError(f"SHA-256 mismatch for {detector}")
        else:
            model = Path(endpoint["model"])
            files.append(model / "config.json")
            if role == "planner":
                files.append(model / "chat_template.jinja")
            versions[model.name] = _weights(model)
    for path in files:
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Expected a nonempty local file at {path}")
    with TemporaryDirectory() as tmp:
        plan = Path(tmp) / "inference.yaml"
        plan.write_text(yaml.safe_dump(config))
        for command in (
            [RUNTIME / "bin/nono", "--version"],
            [RUA, "serve", "--config", plan, "--roles", ",".join(roles), "--dry-run"],
            [RPENT, "--robot", "libero", "--help"],
        ):
            subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
    return versions


def gateway(config: dict) -> str:
    """Return the local stack URL used for readiness and episodes."""
    return f"http://{config['gateway']['host']}:{config['gateway']['port']}"


@contextmanager
def serve(
    profile: Profile, config: dict, roles: list[str], out: Path, log: TextIO
) -> Iterator[None]:
    """Start and stop only the detached stack with this attempt's state directory."""
    services = out / "services"
    services.mkdir(exist_ok=True)
    state = Path(mkdtemp(prefix="state-", dir=out))
    launch = [
        "bash",
        ROOT / "deploy/runtime/gpu.sh",
        str(profile.runtime.simulation_gpu),
        RUA,
        "serve",
        "--config",
        out / "inference.yaml",
        "--roles",
        ",".join(roles),
        "--log-dir",
        services,
        "--state-dir",
        state,
        "--timeout",
        str(profile.inference.timeout_s),
        "--detach",
    ]
    health = [
        RPENT,
        "check-inference",
        "--ruainfer-url",
        gateway(config),
        "--roles",
        *roles,
        "--timeout-s",
        "30",
    ]
    try:
        for command in (launch, health):
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
        yield
    finally:
        subprocess.run(
            [RUA, "stop", "--name", config["name"], "--state-dir", state],
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        )
