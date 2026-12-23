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

"""Exercise Baige submission with a fake queue and local files only."""

import json
import shlex
import shutil
import subprocess
import sys

import pytest

from deploy.baige import submit
from experiments.lento.plan import ROOT


def test_linker_reuses_existing_resources_without_replacing_files(tmp_path):
    repo = tmp_path / "project"
    old = tmp_path / "old"
    (repo / "deploy").mkdir(parents=True)
    script = repo / "deploy/link_resources.sh"
    shutil.copyfile(ROOT / "deploy/link_resources.sh", script)
    for name in (
        "sim",
        "infer",
        "assets/libero",
        "hf",
        "uv-cache",
        "gpu-cache",
        "cuda-compat",
        "libero-config",
        "yolo-config",
        "python",
        "bin",
        "RUAInfer",
        "runs",
        "logs",
        "models/Lento-1.0",
        "models/Molmo2-8B",
        "models/siglip2-base-patch16-224",
    ):
        (old / name).mkdir(parents=True)
    (old / "models/FastSAM-x.pt").write_bytes(b"weights")
    (old / "fastsam.sha256").touch()
    for _ in range(2):
        subprocess.run(["bash", script, old], check=True)
    assert (repo / ".venv-sim").samefile(old / "sim")
    assert (repo / "datasets/libero").samefile(old / "assets/libero")
    assert (repo / "outputs/legacy/runs").samefile(old / "runs")
    libero = old / "libero-config/config.yaml"
    yolo = old / "yolo-config/Ultralytics/settings.json"
    yolo.parent.mkdir()
    libero.write_text("assets: original")
    yolo.write_text("{}")
    subprocess.run(
        [
            "bash",
            "-euc",
            'source "$1"; echo changed > "$LIBERO_CONFIG_PATH/config.yaml"; '
            'echo changed > "$YOLO_CONFIG_DIR/Ultralytics/settings.json"',
            "test",
            ROOT / "deploy/runtime/env.sh",
        ],
        cwd=repo,
        check=True,
    )
    assert libero.read_text() == "assets: original"
    assert yolo.read_text() == "{}"
    link = repo / "checkpoints/FastSAM-x.pt"
    link.unlink()
    link.write_bytes(b"local")
    result = subprocess.run(["bash", script, old], capture_output=True)
    assert result.returncode != 0
    assert link.read_bytes() == b"local"
    assert (old / "models/FastSAM-x.pt").read_bytes() == b"weights"


@pytest.fixture
def queue(monkeypatch, tmp_path):
    monkeypatch.setattr(submit, "JOBS", tmp_path / "receipts")
    monkeypatch.setattr(submit, "LEGACY", tmp_path / "legacy")
    submit.LEGACY.mkdir()
    (submit.LEGACY / ".submit.lock").touch()
    monkeypatch.setattr(
        submit,
        "_settings",
        lambda: {
            "AIHC_IMAGE": "offline-test",
            "AIHC_DATASET_ID": "pfs",
            "AIHC_SOURCE_PATH": str(ROOT.parent),
            "AIHC_QUEUE_ID": "test",
        },
    )
    monkeypatch.setattr(submit, "revision", lambda path: "rev")
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0)
    )
    jobs, calls = [], []

    def api(queue, action, payload):
        assert queue == "test"
        calls.append(action)
        if action == "DescribeJobs":
            return {"totalCount": len(jobs), "jobs": jobs}
        assert action == "CreateJob"
        return {"jobId": "fake-job"}

    monkeypatch.setattr(submit, "_api", api)
    return jobs, calls


def test_job_preview_and_duplicate_protection(queue, monkeypatch, capsys):
    jobs, calls = queue
    args = [
        "--config",
        "experiments/lento/configs/no_map.yaml",
        "--suite",
        "experiments/lento/configs/suites/libero.yaml",
        "--shard",
        "2/12",
        "--name",
        "lento-test",
    ]
    monkeypatch.setattr(sys, "argv", ["submit.sh", "check", *args])
    submit.main()
    assert not calls and not submit.JOBS.exists()
    data = json.loads(capsys.readouterr().out)
    assert data["roles"] == ["planner", "grounder"] and data["cases"] == 10
    spec = data["spec"]
    command = shlex.split(spec["command"])
    assert command[:5] == ["timeout", "-k", "30s", "1h", "bash"]
    assert command[5] == str(ROOT / "deploy/baige/entrypoint.sh")
    assert "--signature" in command
    assert command[command.index("--config") + 1] == args[1]
    assert command[command.index("--shard") + 1] == "2/12"
    assert [r["quantity"] for r in spec["jobSpec"]["resources"]] == [2, 16, 128, 32]
    assert spec["datasources"][0]["mountPath"] == str(ROOT.parent)
    assert spec["datasources"][0]["sourcePath"] == str(ROOT.parent)
    assert spec["datasources"][0]["options"]["readOnly"] is False
    assert spec["faultTolerance"] is False

    monkeypatch.setattr(sys, "argv", ["submit.sh", "submit", *args])
    jobs.append({"name": "lento-another", "status": "Running"})
    with pytest.raises(SystemExit):
        submit.main()
    assert calls == ["DescribeJobs"]
    jobs.clear()
    submit.main()
    assert json.loads((submit.JOBS / "lento-test.json").read_text())["spec"] == spec
    with pytest.raises(SystemExit):
        submit.main()
    assert calls.count("CreateJob") == 1


def test_manual_termination_requires_completed_shutdown_and_new_name(queue):
    jobs, calls = queue
    old = {"name": "lento-old", "status": "ManualTermination", "pods": []}
    jobs.append(old)
    spec = {"name": "lento-new"}
    with pytest.raises(ValueError, match="Conflicting job"):
        submit._submit("test", spec)
    old["finishedAt"] = "2026-12-18T06:18:37Z"
    old["pods"] = [{"status": "Running"}]
    with pytest.raises(ValueError, match="Conflicting job"):
        submit._submit("test", spec)
    old["pods"] = []
    with pytest.raises(ValueError, match="Conflicting job"):
        submit._submit("test", {"name": old["name"]})
    assert "CreateJob" not in calls
    assert submit._submit("test", spec) == "fake-job"
    assert calls.count("CreateJob") == 1


@pytest.mark.parametrize(
    ("raw", "error"),
    [
        ('HTTP Status: 200 200 OK\n{"jobs": []}', None),
        ('发现新版本 v1.6.7\nHTTP Status: 200 200 OK\n{"jobs": []}', None),
        ('HTTP Status: 403 Forbidden\n{"code": "Denied", "message": "no"}', "Denied"),
        ('{"jobs": []}', "HTTP status line"),
    ],
)
def test_api_reads_status_after_client_notices(monkeypatch, raw, error):
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: raw)
    if error is None:
        assert submit._api("test", "DescribeJobs", {}) == {"jobs": []}
    else:
        with pytest.raises(ValueError, match=error):
            submit._api("test", "DescribeJobs", {})


def test_wrong_pfs_source_blocks_submission(queue, monkeypatch):
    _, calls = queue
    settings = submit._settings()
    settings["AIHC_SOURCE_PATH"] = str(ROOT)
    monkeypatch.setattr(submit, "_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["submit.sh", "submit", "--name", "lento-test"])
    with pytest.raises(SystemExit):
        submit.main()
    assert not calls and not submit.JOBS.exists()


def test_legacy_receipt_prevents_submission(queue, monkeypatch):
    _, calls = queue
    (submit.LEGACY / "lento-old.json").touch()
    monkeypatch.setattr(sys, "argv", ["submit.sh", "submit", "--name", "lento-old"])
    with pytest.raises(SystemExit):
        submit.main()
    assert not calls
