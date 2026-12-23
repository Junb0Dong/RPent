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

"""Registered DOS-W1 RGB-D snapshots. No hardware or transport handles."""

from __future__ import annotations

import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

from robots.dosw1.executor import check_reply, vector

CAMERAS = {
    "head": (
        "image1",
        "1492062b5f6907c6e58e22cfb000dd61150384e30c1bfb0d5a41ed544d5a0f9f",
    ),
    "right_wrist": (
        "image3",
        "bbd01faa498adc8159a7bcc0148000d788caba278c7535d4d355c5bdf4151fc0",
    ),
}
# Lento's Min ARI names: agentview is the fixed head camera.
VIEWS = {"agentview": "head", "wrist": "right_wrist"}
# Depth files uploaded per view. Stations before wrist upload send only depth.npy.
DEPTH_FILES = {"head": "depth.npy", "right_wrist": "right_wrist_depth.npy"}
# A fallback depth view must reproject within this many pixels of the requested point.
CROSS_VIEW_PX = 24.0
# Arm model of the calibration bundle; robot.calibration.json pins its sha256.
URDF = "play_g2.urdf"
ARM_JOINTS = tuple(f"joint{i}" for i in range(1, 7))


def _transform(pose: list) -> np.ndarray:
    v = vector(pose, 7)
    m = np.eye(4)
    m[:3, :3] = Rotation.from_quat(v[4:] + v[3:4]).as_matrix()
    m[:3, 3] = v[:3]
    return m


def _forward_kinematics(urdf: bytes, tip: str, joints: list) -> np.ndarray:
    """Return ``T_base_link_from_tip`` for joint readings ordered joint1 to joint6."""
    by_child = {
        joint.find("child").get("link"): joint
        for joint in ET.fromstring(urdf).iter("joint")
    }
    chain = []
    link = tip
    while link != "base_link":
        chain.append(by_child[link])
        link = chain[-1].find("parent").get("link")
    moving = [j.get("name") for j in reversed(chain) if j.get("type") != "fixed"]
    if tuple(moving) != ARM_JOINTS:
        raise ValueError(f"Expected {ARM_JOINTS} up to {tip}, got {moving}")
    angles = dict(zip(ARM_JOINTS, vector(joints, 6), strict=True))
    pose = np.eye(4)
    for joint in reversed(chain):
        origin = joint.find("origin")
        step = np.eye(4)
        step[:3, :3] = Rotation.from_euler(
            "xyz", [float(v) for v in origin.get("rpy").split()]
        ).as_matrix()
        step[:3, 3] = [float(v) for v in origin.get("xyz").split()]
        pose = pose @ step
        if joint.get("type") != "fixed":
            axis = np.array([float(v) for v in joint.find("axis").get("xyz").split()])
            turn = np.eye(4)
            turn[:3, :3] = Rotation.from_rotvec(
                axis * angles[joint.get("name")]
            ).as_matrix()
            pose = pose @ turn
    return pose


class Snapshot:
    """Load one immutable boundary and validate the two camera roles."""

    def __init__(self, folder: Path, calibration: Path, recorded: Path | None) -> None:
        self.obs = json.loads((folder / "obs.json").read_text())
        self.oid = folder.name
        if (
            not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{6}", self.oid)
            or self.obs["id"] != self.oid
        ):
            raise ValueError("Observation ID mismatch")
        right = self.obs["right"]
        self.origin = vector(right["pose_xyzw"], 7)[:3]
        vector(right["joints"], 6)
        vector(right["stamps"], 2)
        if abs(np.linalg.norm(right["pose_xyzw"][3:]) - 1) > 0.001:
            raise ValueError("Invalid feedback quaternion")
        vector([right["grip_m"]], 1)
        self.grounder: Any = None
        self.recorded = None
        if recorded is not None:
            reply = json.loads(recorded.read_text())
            check_reply(reply, self.oid, "probe")
            if (
                reply["decision"] != "MOVE_DELTA"
                or reply["head"]["observation_id"] != self.oid
                or reply["head"]["frame"] != "right_base_m"
                or reply["head"]["color"] != "red"
            ):
                raise ValueError("Expected an observation-bound red probe")
            self.recorded = reply
        cams = json.loads((calibration / "camera.rig.json").read_text())["cameras"]
        rig = json.loads((calibration / "robot.calibration.json").read_text())
        self.tf = np.linalg.inv(
            _transform(rig["base_poses_world_wxyz"]["right"])
        ) @ _transform(cams["image1"]["mount_pose_wxyz"])
        self.rgb = {}
        self.png = []
        self.digests = {}
        for name, (role, serial) in CAMERAS.items():
            view = self.obs["views"][name]
            if hashlib.sha256(
                view["serial"].encode()
            ).hexdigest() != serial or not np.allclose(
                view["K"], cams[role]["intrinsics"], atol=0.2
            ):
                raise ValueError(f"Camera mismatch for {name}")
            data = (folder / f"{name}.jpg").read_bytes()
            self.digests[name + ".jpg"] = hashlib.sha256(data).hexdigest()
            image = Image.open(io.BytesIO(data)).convert("RGB")
            if image.size != (640, 480):
                raise ValueError("Unexpected frame size")
            self.rgb[name] = np.asarray(image)
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            self.png.append(buf.getvalue())
        self.K = np.asarray(self.obs["views"]["head"]["K"])
        if not np.isclose(
            self.obs["depth_scale_m"], self.obs["views"]["head"]["depth_scale_m"]
        ):
            raise ValueError("Depth scale mismatch")
        self.depths: dict[str, np.ndarray | None] = {}
        for name, filename in DEPTH_FILES.items():
            path = folder / filename
            if name != "head" and not path.is_file():
                self.depths[name] = None
                continue
            data = path.read_bytes()
            self.digests[filename] = hashlib.sha256(data).hexdigest()
            scale = self.obs["views"][name]["depth_scale_m"]
            if not 0 < scale <= 0.01:
                raise ValueError(
                    f"Expected {name} depth scale in (0, 0.01] m, got {scale}"
                )
            depth = np.load(io.BytesIO(data), allow_pickle=False) * scale
            if depth.shape != (480, 640):
                raise ValueError(
                    f"Expected aligned {name} depth (480, 640), got {depth.shape}"
                )
            self.depths[name] = depth
        self.depth = self.depths["head"]
        # The hand-eye calibration was solved against URDF forward kinematics of the
        # joint readings, so the wrist camera follows FK(q), not the SDK end pose.
        wrist = cams["image3"]
        if wrist["arm"] != "right":
            raise ValueError(f"Expected image3 on the right arm, got {wrist['arm']!r}")
        urdf = (calibration / URDF).read_bytes()
        if hashlib.sha256(urdf).hexdigest() != rig["urdf_sha256"]:
            raise ValueError(
                f"Expected {URDF} sha256 {rig['urdf_sha256']}, "
                f"got {hashlib.sha256(urdf).hexdigest()}"
            )
        end = _forward_kinematics(urdf, wrist["parent"], right["joints"])
        self.camera_tf = {
            "head": self.tf,
            "right_wrist": end @ _transform(wrist["mount_pose_wxyz"]),
        }

    def _point(self, name: str) -> list:
        if self.recorded:
            return (
                self.recorded["head"]["pixel_xy"]
                if name == "head"
                else self.recorded["wrist"]
            )
        result = self.grounder.ground_surface(self.rgb[name], "red cube")
        if (
            not result.found
            or result.point_xy is None
            or result.image_size not in (None, (640, 480))
        ):
            raise ValueError(f"No red cube in {name}")
        return list(map(float, result.point_xy))

    def locate(self, *, head_only: bool = False) -> dict:
        """Use aligned depth. Initial dual-view checks additionally require wrist support."""
        points = {}
        for name, rgb in self.rgb.items():
            if head_only and name != "head":
                continue
            points[name] = vector(self._point(name), 2)
            u, v = map(round, points[name])
            if not (4 <= u < 636 and 4 <= v < 476):
                raise ValueError("Pixel outside frame")
            window = np.s_[v - 4 : v + 5, u - 4 : u + 5]
            r, g, b = rgb[window].astype(float).transpose(2, 0, 1)
            mask = (r > 1.35 * g) & (r > 1.35 * b) & (r > 80)
            if mask.sum() < 15:
                raise ValueError(f"Red check failed for {name}")
            if name == "head":
                z = self.depth[window][mask]
                valid = z[np.isfinite(z) & (z > 0)]
                if valid.size < 15 or np.ptp(np.percentile(valid, [20, 80])) > 0.018:
                    raise ValueError("Unstable depth")
                xyz = (
                    self.tf
                    @ np.r_[np.linalg.solve(self.K, [u, v, 1]) * np.median(valid), 1]
                )[:3]
        if not np.isfinite(xyz).all() or (
            self.recorded
            and not np.allclose(
                xyz, vector(self.recorded["head"]["xyz"], 3), rtol=0, atol=1e-6
            )
        ):
            raise ValueError("Reprojected point differs from receipt")
        return {
            "observation_id": self.oid,
            "frame": "right_base_m",
            "xyz": xyz.tolist(),
            "pixel_xy": points["head"],
            **({} if head_only else {"wrist": points["right_wrist"]}),
            "color": "red",
        }

    def ground(self, query: str, camera: str) -> dict:
        """Point at ``query`` in one view and measure it in the right base frame.

        The requested view's own depth is used first. When it has no valid depth
        there, the other view is pointed with the same query and its point is kept
        only if it reprojects near the requested pixel.

        Args:
            query: Free-text description of the visible surface to point at.
            camera: ``"agentview"`` (head) or ``"wrist"`` (right wrist).

        Returns:
            The requested pixel, the measured ``xyz`` in metres and the view whose
            depth measured it.

        Raises:
            ValueError: If the target is not found or has no consistent depth.
        """
        view = VIEWS[camera]
        other = "head" if view == "right_wrist" else "right_wrist"
        points: dict[str, tuple[int, int] | None] = {}

        def point(name: str) -> tuple[int, int] | None:
            if name not in points:
                result = self.grounder.ground_surface(self.rgb[name], query)
                xy = result.point_xy
                points[name] = None
                if (
                    result.found
                    and xy is not None
                    and np.isfinite(xy).all()
                    and result.image_size in (None, (640, 480))
                ):
                    col, row = (int(v) for v in np.rint(xy))
                    if 0 <= col < 640 and 0 <= row < 480:
                        points[name] = (col, row)
            return points[name]

        source = point(view)
        if source is None:
            raise ValueError(f"{query!r} not found in the {camera} image")
        for name in (view, other):
            depth = self.depths[name]
            selected = point(name) if depth is not None else None
            pixel = None if selected is None else _surface_pixel(depth, selected)
            if pixel is None:
                continue
            xyz = self._deproject(name, pixel)
            if name != view:
                projected = self._project(view, xyz)
                if (
                    projected is None
                    or np.linalg.norm(projected - source) > CROSS_VIEW_PX
                ):
                    continue
            return {
                "observation_id": self.oid,
                "camera": camera,
                "query": query,
                "pixel_xy": list(source),
                "xyz": xyz.tolist(),
                "frame": "right_base_m",
                "depth_camera": next(k for k, v in VIEWS.items() if v == name),
            }
        missing = [k for k, v in VIEWS.items() if self.depths[v] is None]
        raise ValueError(
            f"{query!r} found at {list(source)} in the {camera} image, but no "
            "consistent depth there"
            + (
                f" (no {', '.join(missing)} depth in this observation)"
                if missing
                else ""
            )
        )

    def _deproject(self, name: str, pixel: tuple[int, int]) -> np.ndarray:
        col, row = pixel
        K = np.asarray(self.obs["views"][name]["K"])
        ray = np.linalg.solve(K, [col, row, 1.0]) * self.depths[name][row, col]
        return (self.camera_tf[name] @ np.r_[ray, 1.0])[:3]

    def _project(self, name: str, xyz: np.ndarray) -> np.ndarray | None:
        cam = (np.linalg.inv(self.camera_tf[name]) @ np.r_[xyz, 1.0])[:3]
        if cam[2] <= 0:
            return None
        K = np.asarray(self.obs["views"][name]["K"])
        return (K @ cam)[:2] / cam[2]


def _surface_pixel(depth: np.ndarray, pixel: tuple[int, int]) -> tuple[int, int] | None:
    """Pick a nearby pixel on the same surface, rejecting holes and depth edges."""
    col, row = pixel
    center = depth[row, col]
    if not np.isfinite(center) or center <= 0:
        return None
    x, y = max(0, col - 2), max(0, row - 2)
    patch = depth[y : row + 3, x : col + 3]
    valid = np.isfinite(patch) & (patch > 0)
    inliers = valid & (np.abs(patch - center) <= 0.015)
    if inliers.sum() < max(5, 0.6 * valid.sum()):
        return None
    rows, cols = np.where(inliers)
    values = patch[inliers]
    nearest = (rows + y - row) ** 2 + (cols + x - col) ** 2
    index = np.lexsort((nearest, np.abs(values - np.median(values))))[0]
    return (int(cols[index] + x), int(rows[index] + y))
