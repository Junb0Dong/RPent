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

"""Check the code sandbox and two LIBERO cameras with software rendering."""

from __future__ import annotations

import logging
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

from rpent.utils.logging import get_logger

logger = get_logger("lento.cpu")


def main() -> None:
    """Reset the standard task and save fresh CPU observations under outputs."""
    from rpent.code_policy.runtime import CodeSession

    with TemporaryDirectory() as work:
        sandbox = CodeSession(
            tools=[], dispatch=lambda name, args: {}, workspace=Path(work)
        )
        try:
            result = sandbox.execute(
                "from scipy.spatial.transform import Rotation\nprint(Rotation.identity().as_matrix().trace())",
                timeout_s=60,
            )
            if result["exception"] is not None or result["stdout"].strip() != "3.0":
                raise RuntimeError(f"Expected a sandbox trace of 3.0, got {result}")
        finally:
            sandbox.close()

    import numpy as np
    from libero.libero.utils.download_utils import assets_are_present
    from PIL import Image

    from components.sim.libero.env_server import LiberoEnvFacade, make_env
    from robots.libero.lento.observation import LentoObservationCache

    if not assets_are_present():
        raise RuntimeError("Expected standard LIBERO assets in datasets/libero")
    env = make_env(task_id=0, seed=0, suite_name="libero_object", reset_protocol="xr3")
    facade = LiberoEnvFacade(env, meta={})
    try:
        facade.reset()
        obs = LentoObservationCache(facade).capture(control_steps=0)
        if len(obs.frames) != 2:
            raise RuntimeError(f"Expected two cameras, got {len(obs.frames)}")
        output = Path(mkdtemp(prefix="cpu-", dir="outputs/logs"))
        for frame in obs.frames:
            rgb, depth, xyz = frame.rgb, frame.depth_meters, frame.world_xyz
            if rgb.shape != (512, 512, 3) or rgb.std() <= 1:
                raise RuntimeError(
                    f"Expected a nonblank RGB image, got {rgb.shape} from {frame.camera}"
                )
            if (
                depth.shape != (512, 512)
                or not np.isfinite(depth).all()
                or depth.std() == 0
            ):
                raise RuntimeError(
                    f"Invalid depth map from {frame.camera}: {depth.shape}"
                )
            if xyz.shape != rgb.shape or not np.isfinite(xyz).all():
                raise RuntimeError(
                    f"Invalid 3D projection from {frame.camera}: {xyz.shape}"
                )
            Image.fromarray(rgb).save(output / f"{frame.camera}.png")
            np.save(output / f"{frame.camera}.npy", depth)
        logger.info("Sandbox and RGB-D checks passed. Images and depths in %s", output)
    finally:
        facade.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
