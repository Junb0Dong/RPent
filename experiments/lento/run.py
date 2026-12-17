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

"""Preview, check or execute a single experiment with a shared inference stack."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import logging
import os
import signal
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp

import yaml

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from deploy.runtime.profile import Profile
from deploy.runtime.stack import RUNTIME, check_local, gateway, revision, serve
from experiments.lento.plan import OUTPUTS, ROOT, Experiment, cases_for, read_yaml
from experiments.lento.results import episode_path, outcome
from rpent.evaluation import write_json_atomic
from rpent.utils.logging import get_logger

logger = get_logger("lento")


def add_arguments(parser: argparse.ArgumentParser, require_suite: bool = False) -> None:
    """Share run selection across previews, checks and job creation."""
    parser.add_argument(
        "--config", type=Path, default=ROOT / "experiments/lento/configs/baseline.yaml"
    )
    parser.add_argument(
        "--deployment", type=Path, default=ROOT / "deploy/baige/pro6k.yaml"
    )
    parser.add_argument("--suite", type=Path, required=require_suite)
    parser.add_argument("--shard", help="Run partition I/N, starting at 1")
    parser.add_argument(
        "--resume", type=Path, help="Existing run under outputs/experiments/lento"
    )


class Run:
    """Freeze the effective experiment, deployment and task list together."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.experiment = Experiment.load(args.config)
        self.profile = Profile.model_validate(read_yaml(args.deployment))
        self.inference = self.profile.render(self.experiment.planner.checkpoint)
        self.cases = cases_for(self.experiment, args.suite, args.shard)
        self.snapshots = {
            "experiment": self.experiment.model_dump(),
            "deployment": self.profile.model_dump(),
            "inference": self.inference,
        }
        data = {**self.snapshots, "cases": [case.model_dump() for case in self.cases]}
        self.signature = hashlib.sha256(
            json.dumps(data, sort_keys=True).encode()
        ).hexdigest()
        self.resume = args.resume.resolve() if args.resume else None
        if self.resume and self.resume.parent != OUTPUTS.resolve():
            raise ValueError(
                f"Expected a direct run directory under {OUTPUTS}, got {self.resume}"
            )
        self.previous = self._manifest(self.resume) if self.resume else None

    def _manifest(self, out: Path) -> dict:
        manifest = json.loads((out / "manifest.json").read_text())
        if (
            manifest["signature"] != self.signature
            or any(
                read_yaml(out / f"{name}.yaml") != data
                for name, data in self.snapshots.items()
            )
            or [entry["case"] for entry in manifest["episodes"]]
            != [c.model_dump() for c in self.cases]
        ):
            raise ValueError(f"Configuration or task list differs from run {out}")
        return manifest

    def _command(self, index: int, path: Path) -> list[str]:
        return self.experiment.command(
            self.cases[index],
            gateway(self.inference),
            self.profile.runtime.simulation_gpu,
            path,
        )

    def _pending(self, out: Path, manifest: dict) -> dict[int, dict]:
        pending = {}
        for index, entry in enumerate(manifest["episodes"]):
            path = episode_path(out, entry)
            verdict = outcome(path / "result.json", entry["case"])
            if verdict["status"] in {"success", "failure"}:
                entry["status"] = verdict["status"]
                continue
            # Only advance the manifest when a retry actually starts. A failed
            # service launch must leave the previous verdict visible.
            pending[index] = {
                "case": entry["case"],
                "attempt": entry["attempt"] + int(path.exists()),
                "status": "running",
            }
        return pending

    def preview(self) -> dict:
        """Show only the commands that would run, including retry paths."""
        if self.resume and self.previous:
            pending = {
                i: episode_path(self.resume, entry)
                for i, entry in self._pending(self.resume, self.previous).items()
            }
        else:
            pending = {
                i: OUTPUTS / "<run>" / c.directory for i, c in enumerate(self.cases)
            }
        return {
            "experiment": self.snapshots["experiment"],
            "signature": self.signature,
            "roles": self.experiment.roles,
            "count": len(pending),
            "commands": [self._command(i, path) for i, path in pending.items()],
        }

    def execute(self, versions: dict) -> int:
        """Save snapshots and run pending cases sequentially under an exclusive lock."""
        if self.resume:
            out = self.resume
        else:
            OUTPUTS.mkdir(parents=True, exist_ok=True)
            prefix = (
                datetime.now().strftime("%Y%m%d-%H%M%S_") + self.experiment.name + "_"
            )
            out = Path(mkdtemp(dir=OUTPUTS, prefix=prefix))
        logger.info("Run directory %s", out)
        with (out / ".lock").open("a") as lock, (out / "job.log").open("a") as log:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            metadata = {
                "rpent": os.getenv("RPENT_REVISION") or revision(ROOT),
                "ruainfer": os.getenv("RUAINFER_REVISION")
                or revision(RUNTIME / "RUAInfer"),
                "weights": versions,
            }
            if self.resume:
                manifest = self._manifest(out)
                if metadata != json.loads((out / "metadata.json").read_text()):
                    raise ValueError(f"Code or model revision differs from run {out}")
            else:
                for name, data in self.snapshots.items():
                    (out / f"{name}.yaml").write_text(
                        yaml.safe_dump(data, sort_keys=False)
                    )
                write_json_atomic(out / "metadata.json", metadata)
                manifest = {
                    "signature": self.signature,
                    "variant": self.experiment.variant,
                    "episodes": [
                        {"case": c.model_dump(), "attempt": 0, "status": "pending"}
                        for c in self.cases
                    ],
                }
            pending = self._pending(out, manifest)
            write_json_atomic(out / "manifest.json", manifest)
            if not pending:
                return 0
            failed = False
            with serve(self.profile, self.inference, self.experiment.roles, out, log):
                for index, entry in pending.items():
                    path = episode_path(out, entry)
                    path.mkdir(parents=True)
                    manifest["episodes"][index] = entry
                    write_json_atomic(out / "manifest.json", manifest)
                    logger.info("Running %s", path)
                    code = subprocess.run(
                        self._command(index, path), stdout=log, stderr=subprocess.STDOUT
                    ).returncode
                    status = outcome(path / "result.json", entry["case"])["status"]
                    entry.update(status=status, returncode=code)
                    write_json_atomic(out / "manifest.json", manifest)
                    logger.info("%s returned %s, result %s", path, code, status)
                    failed |= code != 0 or status not in {"success", "failure"}
            return int(failed)


def _terminate(signum: int, _frame: object) -> None:
    raise SystemExit(128 + signum)


def main(require_suite: bool = False) -> int:
    """Preview by default. Deployment scripts opt in to checks or execution."""
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser, require_suite)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--dry-run", action="store_true")
    actions.add_argument("--check", action="store_true")
    actions.add_argument("--execute", action="store_true")
    parser.add_argument("--signature", help="Reject a changed plan after queueing")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        run = Run(args)
        if args.signature and args.signature != run.signature:
            parser.error("Experiment or deployment changed after submission")
        if not (args.execute or args.check):
            print(json.dumps(run.preview(), indent=2))
            return 0
        if "CUDA_COMPAT" not in os.environ:
            parser.error("Use deploy/runtime/check.sh or deploy/baige/entrypoint.sh")
        versions = check_local(run.inference, run.experiment.roles)
        if args.check:
            print(
                json.dumps(
                    {
                        "roles": run.experiment.roles,
                        "weights": versions,
                        "cases": run.preview()["count"],
                    }
                )
            )
            return 0
        signal.signal(signal.SIGTERM, _terminate)
        return run.execute(versions)
    except (
        ValueError,
        OSError,
        KeyError,
        yaml.YAMLError,
        subprocess.CalledProcessError,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
