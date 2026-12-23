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

"""Offline contracts for the DOS-W1 snapshot, probe and episode tools."""

import argparse
import hashlib
import json
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from robots.dosw1.executor import Probe, check_reply
from rpent.dashboard.events import NullDashboardEventSink
from rpent.robots.base import get_robot_spec, get_toolkit


def candidate():
    probe = Probe("before", [0.25, 0.0, 0.24])
    probe.propose("right", [0.003, 0, 0], [0.35, 0, 0.01])
    return probe


# Six revolute joints at the base origin, then end_link at (-0.1, 0, 0.25).
ARM_URDF = (
    "<robot name='test'>"
    + "".join(
        f"<joint name='joint{i}' type='revolute'><origin xyz='0 0 0' rpy='0 0 0'/>"
        f"<parent link='{'base_link' if i == 1 else f'link{i - 1}'}'/>"
        f"<child link='link{i}'/><axis xyz='0 0 1'/></joint>"
        for i in range(1, 7)
    )
    + "<joint name='end_joint' type='fixed'><origin xyz='-0.1 0 0.25' rpy='0 0 0'/>"
    "<parent link='link6'/><child link='end_link'/></joint></robot>"
).encode()


@pytest.mark.parametrize(
    "arm,d",
    [
        ("left", [0.003, 0, 0]),
        ("right", [0.002, 0, 0]),
        ("right", [-0.003, 0, 0]),
        ("right", [0.003, 0, 0.0001]),
        ("right", [0.003, False, 0]),
        ("right", [float("nan"), 0, 0]),
        ("right", [0.003, 0]),
        ("right", [0, 0, 0]),
    ],
)
def test_reject(arm, d):
    probe = Probe("id", [0.25, 0, 0.25])
    with pytest.raises(ValueError):
        probe.propose(arm, d, [0.35, 0, 0.01])
    assert probe.status == "rejected" and probe.proposal is None


def test_stop_and_one_shot():
    p = candidate()
    with pytest.raises(ValueError):
        p.propose("right", [0.003, 0, 0], [0.35, 0, 0.01])
    p.stop()
    assert p.proposal is None and p.status == "stopped"


def test_no_model_execution_claim():
    with pytest.raises(ValueError):
        check_reply(
            {"id": "id", "model": "Lento-1.0", "phase": "probe", "executed": True},
            "id",
            "probe",
        )


@pytest.fixture
def recording(tmp_path: Path, monkeypatch):
    np = pytest.importorskip("numpy")
    im = pytest.importorskip("PIL.Image")
    pytest.importorskip("scipy")
    from robots.dosw1 import env_client

    monkeypatch.setattr(
        env_client,
        "CAMERAS",
        {
            "head": ("image1", hashlib.sha256(b"head-test").hexdigest()),
            "right_wrist": ("image3", hashlib.sha256(b"wrist-test").hexdigest()),
        },
    )
    oid = "20261218-124333-abcdef"
    folder = tmp_path / oid
    folder.mkdir()
    pose = [0, 0, 0, 1, 0, 0, 0]
    cameras = {}
    views = {}
    for key, role, sn in [
        ("head", "image1", "head-test"),
        ("right_wrist", "image3", "wrist-test"),
    ]:
        im.new("RGB", (640, 480), "red").save(folder / (key + ".jpg"))
        k = [[500, 0, 320], [0, 500, 240], [0, 0, 1]]
        cameras[role] = {"mount_pose_wxyz": pose, "intrinsics": k}
        if role == "image3":
            cameras[role].update(arm="right", parent="end_link")
        views[key] = {"K": k, "serial": sn, "depth_scale_m": 0.001}
    obs = {
        "id": oid,
        "views": views,
        "depth_scale_m": 0.001,
        "right": {
            "joints": [0] * 6,
            "stamps": [1.0, 1.0],
            "grip_m": 0.0,
            "pose_xyzw": [-0.1, 0, 0.25, 0, 0, 0, 1],
        },
    }
    (folder / "obs.json").write_text(json.dumps(obs))
    np.save(folder / "depth.npy", np.full((480, 640), 500, dtype=np.uint16))
    (tmp_path / "camera.rig.json").write_text(json.dumps({"cameras": cameras}))
    (tmp_path / "play_g2.urdf").write_bytes(ARM_URDF)
    (tmp_path / "robot.calibration.json").write_text(
        json.dumps(
            {
                "base_poses_world_wxyz": {"right": pose},
                "urdf_sha256": hashlib.sha256(ARM_URDF).hexdigest(),
            }
        )
    )
    reply = {
        "model": "Lento-1.0",
        "id": oid,
        "phase": "probe",
        "executed": False,
        "decision": "MOVE_DELTA",
        "wrist": [320, 240],
        "head": {
            "color": "red",
            "observation_id": oid,
            "frame": "right_base_m",
            "xyz": [0, 0, 0.5],
            "pixel_xy": [320, 240],
        },
    }
    path = tmp_path / "probe.json"
    path.write_text(json.dumps(reply))
    return folder, path


def test_native_tool_boundary(tmp_path, recording):
    folder, path = recording
    spec = get_robot_spec("dosw1")
    parser = argparse.ArgumentParser()
    spec.add_cli_args(parser, False)
    args = parser.parse_args(
        [
            "--w1-snapshot",
            str(folder),
            "--w1-calibration",
            str(tmp_path),
            "--w1-recorded",
            str(path),
        ]
    )
    args.output_dir = tmp_path / "test"
    args.output_dir.mkdir()
    cfg = spec.parse_config(args)
    sink = NullDashboardEventSink()
    assert spec.init_runtime(args, cfg.output_dir, sink, {"vla"}) == ([], {})
    daemons, kw = spec.init_runtime(args, cfg.output_dir, sink, None)
    assert not daemons and spec.is_real_robot
    with closing(
        get_toolkit("dosw1", runtime_kwargs=kw, dashboard_events=sink, config=cfg)
    ) as tk:
        assert len(tk.execute_tool("observe", {}).images) == 2
        assert tk.execute_tool("set_gripper", {"mode": "close"}).is_error
        assert tk.execute_tool("ground", {"query": "red cube"}).data["xyz"] == [
            0,
            0,
            0.5,
        ]
        action = {"arm": "right", "dxyz": [0.003, 0.0, 0.0]}
        assert tk.execute_tool("move_delta", dict(action, arm="left")).is_error
        result = tk.execute_tool("move_delta", action)
        assert not result.is_error and not result.data["tool_result"]["executed"]
        assert tk.execute_tool("move_delta", action).is_error
        assert tk.execute_tool("stop", {}).data["status"] == "stopped"
        assert tk.execute_tool("get_status", {}).data["status"] == "stopped"


def test_calibration_mismatch(recording):
    from robots.dosw1.env_client import Snapshot

    folder, path = recording
    reply = json.loads(path.read_text())
    reply["head"]["xyz"] = [0, 0, 0.25]
    path.write_text(json.dumps(reply))
    with pytest.raises(ValueError, match="Reprojected"):
        Snapshot(folder, folder.parent, path).locate()


@pytest.mark.parametrize(
    "fault", ["camera", "timestamp", "quaternion", "depth", "wrist_depth"]
)
def test_malformed_observation(recording, fault):
    from robots.dosw1.env_client import Snapshot

    folder, path = recording
    obs = json.loads((folder / "obs.json").read_text())
    if fault == "camera":
        obs["views"]["head"]["serial"] = "wrist-test"
    elif fault == "timestamp":
        obs["right"]["stamps"][1] = None
    elif fault == "quaternion":
        obs["right"]["pose_xyzw"][-1] = 0
    elif fault == "wrist_depth":
        np.save(folder / "right_wrist_depth.npy", np.zeros((240, 320), np.uint16))
    else:
        obs["depth_scale_m"] = 0.1
    (folder / "obs.json").write_text(json.dumps(obs))
    with pytest.raises(ValueError):
        Snapshot(folder, folder.parent, path)


@pytest.mark.parametrize(
    "name,args",
    [
        ("move_pose", {"arm": "right", "xyz": [0.2, 0, 0.25]}),
        ("move_delta", {"arm": "right", "dxyz": [0.002, 0, 0]}),
        ("set_gripper", {"arm": "right", "mode": "open"}),
        ("set_gripper", {"arm": "right", "mode": "close"}),
        ("finish", {"success": False}),
    ],
)
def test_episode_tools(tmp_path, recording, name, args, monkeypatch):
    from robots.dosw1.env_client import Snapshot
    from robots.dosw1.toolkit import DosW1Toolkit
    from rpent.utils import logging

    monkeypatch.setattr(logging, "_output_dir", tmp_path)

    folder, _ = recording
    snapshot = Snapshot(folder, tmp_path, None)
    with pytest.raises(ValueError, match="episode"):
        DosW1Toolkit(snapshot, tmp_path, NullDashboardEventSink(), episode=True)
    snapshot.obs["episode"] = {"turn": 1}
    with closing(
        DosW1Toolkit(snapshot, tmp_path, NullDashboardEventSink(), episode=True)
    ) as tools:
        assert {item.name for item in tools.list_tools()} == {
            "ground",
            "move_pose",
            "move_delta",
            "set_gripper",
            "finish",
        }
        assert tools.execute_tool("reset", {}).is_error
        assert tools.execute_tool(
            "set_gripper", {"arm": "left", "mode": "open"}
        ).is_error
        assert tools.pending is None
        reply = tools.execute_tool(name, args)
        assert not reply.is_error and not reply.data["tool_result"]["executed"]
        assert tools.pending == {"name": name, "args": args}
        assert tools.execute_tool(name, args).is_error
        assert tools.execute_tool("ground", {"query": "red cube"}).is_error


def _molmo(snapshot, pixels, queries=None):
    """Molmo stand-in answering per view. A missing view means not found."""

    def ground_surface(image, query):
        if queries is not None:
            queries.append(query)
        name = next(k for k, v in snapshot.rgb.items() if v is image)
        xy = pixels.get(name)
        return SimpleNamespace(found=xy is not None, point_xy=xy, image_size=(640, 480))

    return SimpleNamespace(ground_surface=ground_surface)


@pytest.mark.parametrize(
    ("camera", "wrist_mm", "pixels", "xyz", "depth_camera"),
    [
        # Head: identity extrinsics and 0.5 m of depth on the optical axis.
        ("agentview", None, {"head": (320, 240)}, [0, 0, 0.5], "agentview"),
        # Wrist: end_link feedback at (-0.1, 0, 0.25), identity mount, 0.3 m depth.
        ("wrist", 300, {"right_wrist": (320, 240)}, [-0.1, 0, 0.55], "wrist"),
        # No wrist depth: the head point reprojects onto wrist pixel (520, 240).
        (
            "wrist",
            None,
            {"right_wrist": (520, 240), "head": (320, 240)},
            [0, 0, 0.5],
            "agentview",
        ),
        # Wrist depth hole: the same cross-view fallback applies.
        (
            "wrist",
            0,
            {"right_wrist": (520, 240), "head": (320, 240)},
            [0, 0, 0.5],
            "agentview",
        ),
    ],
)
def test_ground_measures_in_the_chosen_camera(
    recording, camera, wrist_mm, pixels, xyz, depth_camera
):
    from robots.dosw1.env_client import VIEWS, Snapshot

    folder, _ = recording
    if wrist_mm is not None:
        np.save(
            folder / "right_wrist_depth.npy",
            np.full((480, 640), wrist_mm, dtype=np.uint16),
        )
    snapshot = Snapshot(folder, folder.parent, None)
    queries = []
    snapshot.grounder = _molmo(snapshot, pixels, queries)
    query = "top face of the yellow cube, not the red one"
    point = snapshot.ground(query, camera)
    assert point["camera"] == camera and point["depth_camera"] == depth_camera
    assert point["pixel_xy"] == list(pixels[VIEWS[camera]])
    assert point["xyz"] == pytest.approx(xyz)
    assert point["query"] == query and set(queries) == {query}


@pytest.mark.parametrize(
    ("pixels", "match"),
    [
        ({"head": (320, 240)}, "not found in the wrist image"),
        # The head point lands 200 px away from the wrist pixel.
        ({"right_wrist": (320, 240), "head": (320, 240)}, "no wrist depth"),
    ],
)
def test_ground_rejects_missing_or_inconsistent_points(recording, pixels, match):
    from robots.dosw1.env_client import Snapshot

    folder, _ = recording
    snapshot = Snapshot(folder, folder.parent, None)
    snapshot.grounder = _molmo(snapshot, pixels)
    with pytest.raises(ValueError, match=match):
        snapshot.ground("yellow cube", "wrist")


def test_episode_ground_takes_free_queries_and_either_camera(
    tmp_path, recording, monkeypatch
):
    from robots.dosw1.env_client import Snapshot
    from robots.dosw1.toolkit import MAX_GROUNDS_PER_CELL, DosW1Toolkit
    from rpent.utils import logging

    monkeypatch.setattr(logging, "_output_dir", tmp_path)
    folder, _ = recording
    np.save(folder / "right_wrist_depth.npy", np.full((480, 640), 300, np.uint16))
    snapshot = Snapshot(folder, tmp_path, None)
    snapshot.obs["episode"] = {"turn": 1}
    queries = []
    snapshot.grounder = _molmo(
        snapshot, {"head": (320, 240), "right_wrist": (320, 240)}, queries
    )
    with closing(
        DosW1Toolkit(snapshot, tmp_path, NullDashboardEventSink(), episode=True)
    ) as tools:
        head = tools.execute_tool("ground", {"query": "blue mug handle"})
        wrist = tools.execute_tool(
            "ground", {"query": "blue mug handle", "camera": "wrist"}
        )
        assert head.data["xyz"] == pytest.approx([0, 0, 0.5])
        assert wrist.data["xyz"] == pytest.approx([-0.1, 0, 0.55])
        assert tools.execute_tool("ground", {"query": "mug", "camera": "head"}).is_error
        assert tools.execute_tool("ground", {"query": ""}).is_error
        assert len(tools.grounds) == 2 and queries == ["blue mug handle"] * 2
        for _ in range(MAX_GROUNDS_PER_CELL - 2):
            assert not tools.execute_tool("ground", {"query": "mug"}).is_error
        assert "At most" in tools.execute_tool("ground", {"query": "mug"}).data["error"]
        tools.grounds.clear()
        tools.execute_tool("set_gripper", {"arm": "right", "mode": "open"})
        late = tools.execute_tool("ground", {"query": "mug", "camera": "wrist"})
        assert "already requested" in late.data["error"]


def test_wrist_camera_follows_joint_kinematics_not_sdk_pose(recording):
    from robots.dosw1.env_client import Snapshot

    folder, _ = recording
    np.save(folder / "right_wrist_depth.npy", np.full((480, 640), 300, np.uint16))
    obs = json.loads((folder / "obs.json").read_text())
    # joint1 turns 90 degrees; the stored SDK pose is left unchanged on purpose.
    obs["right"]["joints"][0] = np.pi / 2
    (folder / "obs.json").write_text(json.dumps(obs))
    snapshot = Snapshot(folder, folder.parent, None)
    snapshot.grounder = _molmo(snapshot, {"right_wrist": (320, 240)})
    point = snapshot.ground("cube", "wrist")
    # FK puts end_link at Rz(90) (-0.1, 0, 0.25); the SDK pose would give x = -0.1.
    assert point["xyz"] == pytest.approx([0, -0.1, 0.55])


@pytest.mark.parametrize("fault", ["hash", "chain", "arm"])
def test_wrist_calibration_must_match_the_bundle(recording, fault):
    from robots.dosw1.env_client import Snapshot

    folder, _ = recording
    calibration = folder.parent
    if fault == "hash":
        (calibration / "play_g2.urdf").write_bytes(ARM_URDF.replace(b"0.25", b"0.26"))
    elif fault == "chain":
        rig = json.loads((calibration / "camera.rig.json").read_text())
        rig["cameras"]["image3"]["parent"] = "link3"
        (calibration / "camera.rig.json").write_text(json.dumps(rig))
    else:
        rig = json.loads((calibration / "camera.rig.json").read_text())
        rig["cameras"]["image3"]["arm"] = "left"
        (calibration / "camera.rig.json").write_text(json.dumps(rig))
    with pytest.raises(
        ValueError,
        match={"hash": "sha256", "chain": "joint4", "arm": "right arm"}[fault],
    ):
        Snapshot(folder, calibration, None)
