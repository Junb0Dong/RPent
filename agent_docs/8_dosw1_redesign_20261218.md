# 8 · DOS-W1 真机部署重构设计

2026-12-18 · 基于 `03f54ba`。本文是实现前的设计稿，代码尚未编写。现行部署见[笔记 7](7_dosw1_deployment_20261218.md)。12 月 21 日，现行部署已先实现两项：任务由命令行给出，`ground` 的查询由模型自写、相机可选；腕部几何改用正运动学。下文的坐标与标定一节已同步更新。

## 目标

- 用标准入口 `rpent --robot dosw1 --planner stateless --policy-mode code` 运行 Lento-1.0。模型在同一会话内调用工具，工具直接驱动右臂并返回实测回执。
- 右臂执行动作，左臂只读并作为障碍物参与检查。任务语言由命令行给出，代码中不写死具体物体。
- 安全检查只在真机侧服务中实现一份。云端工具只做参数转换和结果整理。
- 不修改 `rpent/` 共享代码。复用 `components/tools/lento`、`components/models/molmo` 和 `rpent/utils/rpc`。

不在本次范围：双臂协同、语义地图（`--map`）、异步观察器、Dashboard、伺服模式和自动复位。

## 总体结构

```text
真机主机                                       开发机                              百舸
robots.dosw1.launch
  持有设备锁、两路相机、双臂反馈流、右臂 SDK
  Dosw1Facade  HTTP 127.0.0.1:P  ◀── ssh -R P ──  rpent --robot dosw1  ──────▶  RUAInfer
                                                   stateless 规划器                 planner: Lento-1.0
                                                   Dosw1Toolkit                     grounder: Molmo2-8B
                                                   MolmoClient
```

真机运行 `python -m robots.dosw1.launch`。它先打开设备并在本机回环地址启动 RPC 服务，再通过一条 `ssh -t -R P:127.0.0.1:P` 在开发机启动规划器。规划器以 `--dosw1-endpoint http://127.0.0.1:P` 连接服务，SSH 使用 `ExitOnForwardFailure=yes`。规划器退出后，启动器释放设备并收集产物。思路与 `robots/franka/native/cloud.py` 一致，但改用标准 HTTP RPC 加端口转发，不需要另写 stdio 中继。

## 文件划分

| 文件 | 运行位置 | 职责 | 参考 |
|---|---|---|---|
| `component.toml` | 两端 | `robot-dosw1`，`requires = ["tool-lento"]`。AIRBOT SDK 为厂商 wheel，按安装说明另装，不写入依赖 | `robots/arx5/component.toml` |
| `__init__.py` | 两端 | 惰性导出 `get_robot_spec`、`get_toolkit` | `robots/arx5/__init__.py` |
| `config.py` | 两端 | 站点 YAML 的 Pydantic 模型，加载标定文件，计算固定变换 | `robots/arx5/observation.py` 的 `ArxConfig` |
| `observation.py` | 两端 | 观测的线上编码与解码，相机到右基座的变换，不依赖 SDK | `components/tools/lento/state_format.py` |
| `airbot.py` | 真机 | gRPC 反馈流、设备身份和模式检查、右臂 SDK 句柄、设备锁 | 现场 `station_io.py` |
| `cameras.py` | 真机 | RealSense 两路对齐 RGB-D、内参与序列号校验 | 现场 `station_io.Station.__init__` |
| `motion.py` | 真机 | 下发前检查、单次下发、运动中监视、停稳与误差测量、夹爪 | `robots/arx5/motion.py`，现场 `supervised.py` |
| `env_server.py` | 真机 | `Dosw1Facade(RpcFacade)`、`open_station()`，也可单独启动用于调试 | `robots/arx5/env_server.py` |
| `launch.py` | 真机 | 一键启动、SSH 规划器、产物回传、操作员判定 | `robots/franka/native/cloud.py` |
| `manual.py` | 真机 | 操作员命令：状态、到起始位姿、夹爪、短距试动。不经过 RPC | `robots/franka/native/manual.py` |
| `env_client.py` | 开发机 | RPC 客户端、身份校验、命令令牌、结果不明时锁定 | `robots/arx5/env_client.py` |
| `toolkit.py` | 开发机 | Lento Min ARI 工具与状态格式 | `robots/vlabench/lento/surface.py` |
| `prompts.py` | 开发机 | 系统与用户提示词 | `robots/vlabench/lento/prompts.py` |
| `robot_spec.py` | 开发机 | CLI 参数、`RunConfig`、运行时连接、`finalize_run` | `robots/vlabench/robot_spec.py`、`robots/arx5/robot_spec.py` |
| `config/station.example.yaml` | — | 空白模板。现场值只放本地文件 | `robots/arx5/config/example.yaml` |

真机侧模块在函数内导入 `airbot_py`、`grpc` 和 `pyrealsense2`。只装核心依赖时，`rpent --robot dosw1 --help` 也应可用。

## 坐标系与标定

- 模型使用的坐标系为右臂基座系，即 SDK 末端位姿的参考系：X 朝前，Y 朝左，Z 朝上，单位为米，四元数顺序为 xyzw。
- SDK 返回的末端位姿就是 URDF `end_link`。开发机 `/dongjunbo01/dosw1_lento/dosw1-real-config.zh-CN.md` 第 6 节用正运动学复核过，误差约 1.05 mm、0.022°。TCP 等于 `end_link` 加上配置项 `end_link_to_tcp_m`，与 ARX5 的 `j6_to_tcp_m` 用法相同。
- 头部相机：`T_rbase_cam = inv(T_world_rbase) · T_world_image1`，两项分别取自 `robot.calibration.json` 和 `camera.rig.json`。
- 腕部相机：`T_rbase_cam = FK_play_g2(q) · T_end_image3`，`q` 为采集时的关节角，并核对 `urdf_sha256`。手眼外参是用同一份 URDF 的正运动学解出来的，现行代码见 `robots/dosw1/env_client.py`。
- 左臂 TCP 换算到右基座系：`inv(T_world_rbase) · T_world_lbase · T_lbase_end`。

站点 YAML 中序列号、端口和路径只写在本地文件里，模板留空：

```yaml
calibration_dir:            # 含 camera.rig.json 和 robot.calibration.json
lock_path:                  # 现场共用设备锁
arms:
  right: {port: , serial: }
  left:  {port: , serial: }
cameras:
  agentview: {serial: , rig_key: image1}
  wrist:     {serial: , rig_key: image3}
end_link_to_tcp_m: [0.0, 0.0, 0.0]
table_z_m:                  # 右基座系桌面高度
ready_joints_rad:           # 起始位姿，6 个关节角
ready_tolerance_rad: 0.01
workspace: {xyz_min_m: , xyz_max_m: }
limits:
  max_translation_m: 0.25
  max_rotation_deg: 20
  table_clearance_m: 0.012
  min_arm_separation_m: 0.16
  feedback_max_age_s: 0.030
  stamp_skew_max_s: 0.020
  still_joint_speed_rad_s: 0.04
  settle_window_s: 0.04
  motion_deadline_s: 20
gripper:
  open_width_m: 0.070
  close_width_m: 0.0
  width_tolerance_m: 0.0015
  stall_window_s: 0.15
```

平移、离桌、两臂间距、反馈时效、静止阈值、停稳窗口、运动期限和夹爪停稳窗口，沿用旧版的保守设置。单次转角上限参照 ARX5 的 20°。`ready_tolerance_rad` 和 `width_tolerance_m` 是新增项。所有限值都可以在本地文件中调整，服务启动时把实际使用的配置写入运行记录。

## 真机侧服务

### RPC 接口

| 方法 | 说明 |
|---|---|
| `env.get_env_meta` | 模式、坐标系、工作空间、限值、夹爪范围、`motion_enabled` |
| `env.observe` | 新采集一帧。返回 `observation_id`、双臂状态、两路 RGB（PNG 字节）、深度（zlib 压缩的 uint16 和比例）、内参和采集时的 `T_rbase_cam` |
| `env.move_pose` | `observation_id`、TCP 目标 `xyz`、`quaternion_xyzw`（可省略，表示保持姿态）、`tol_m`、`token` |
| `env.move_delta` | `observation_id`、`dxyz`、`rotation_vector`、`tol_m`、`token`。以执行时的实测位姿为起点，换算成绝对目标后与 `move_pose` 走同一路径 |
| `env.set_gripper` | `observation_id`、`mode`（open 或 close）、`token` |
| `env.cancel` | 拒绝该令牌之后的所有指令 |

命令按运动锁串行执行。观测和取消可以与运动并行。服务只监听 127.0.0.1。到起始位姿、模式切换和复位不经过 RPC，模型无法调用。启动时加 `--no-motion` 后，三个运动方法返回 `motion_disabled`，用于只读联调。

### 会话启动检查

1. 获取设备锁，确认相机和两个驱动端口没有被其他进程占用。
2. 核对两臂序列号、非仿真、末端为 G2，驱动处于 IDLE，右臂处于 `PLANNING_POS`。不切换模式，不设置速度。
3. 打开两路只读反馈流，以及右臂的 SDK 命令句柄。左臂不打开命令句柄。
4. 核对相机序列号与内参。
5. 右臂静止 2.5 秒，沿用 `check_rest` 判据。
6. 若右臂关节与 `ready_joints_rad` 的差超出容差，拒绝启动，并提示操作员运行 `manual ready`。

### 每条运动指令

**下发前检查**，任一不满足即返回 `rejected`，且 `command_sent=false`：

- 会话没有处于结果不明的锁定状态，`observation_id` 是最近一次观测。
- 两臂反馈新鲜，关节与末端时间戳同步，右臂静止，左臂相对观测时没有移动。
- 当前位姿与观测时的位姿相差不超过 4 mm 和 2°。
- 目标在工作空间内，TCP 离桌面不低于 `table_clearance_m`，四元数为单位四元数。
- 单次平移和转角不超过上限，目标与左臂 TCP 的距离不小于 `min_arm_separation_m`。

**执行**：在线程中调用一次 `move_to_cart_pose(target, blocking=True)`，期限为 `motion_deadline_s`，不重发。监视线程读取反馈流，检查关节限位余量、左臂是否保持静止、离桌高度和两臂间距。SDK 没有公开的取消接口，软件只能停止后续下发。监视发现越界时立即锁定会话，并在真机终端提示操作员使用急停。

**结果**：收到 FINISHED 后，等待关节速度在 `settle_window_s` 内保持低于阈值，再测量位置和姿态误差。

| 状态 | 条件 | 后续 |
|---|---|---|
| `completed` | 停稳，且误差在 `tol_m` 内 | 继续 |
| `goal_not_reached` | 停稳，但误差超出容差 | 继续，回执附实测误差 |
| `rejected_by_driver` | SDK 未返回 ACCEPTED，且之后确认右臂静止 | 继续 |
| `rejected` | 下发前检查未通过 | 继续 |
| `execution_unknown` | 超过期限、反馈中断、无法停稳或监视越界 | 锁定会话，本回合结束 |

### 夹爪

调用 `move_eef_pos(width)`。SDK 收到首个响应就返回，所以要等返回之后两路反馈时间戳都更新，再要求开度稳定 `stall_window_s`。张开目标为 `open_width_m`。闭合目标为 `close_width_m`：开度稳定在目标附近记为 `closed_empty`；稳定在目标之上且有明显闭合进展，记为 `closed_on_object_possible`；没有进展则记为 `no_progress`。开度不能证明已经夹住，回执和提示词都写明这一点。不自动补发或加力。

### 运行记录

真机侧写入 `outputs/dosw1/<run_id>/`：`session.json` 记录配置、代码版本和 SDK 版本，`motion.jsonl` 每条指令一行（检查项、目标、返回值、时间戳、误差），`feedback/` 保存每条指令前后的反馈窗口。

## 模型侧工具

签名对齐 VLABench 和 LIBERO 的 Molmo 模式，保持 Lento 训练时熟悉的接口。去掉仿真专用参数（`max_steps`、`step_clip`、`action_scale`、pitch 和 yaw 步长）。`arm` 可省略，只接受 `"right"`。

| 工具 | 签名 | 实现 |
|---|---|---|
| `ground` | `query`，`camera: "agentview" \| "wrist"` | 用当前观测调用 `ground_on_step`。Molmo 选点，按深度反投影到右基座系 |
| `move_pose` | `target: {query, camera, offset_xyz} \| None`，`quaternion_xyzw`，`gripper="hold"`，`tol=0.012` | 先 ground 再加偏移，调用 `env.move_pose`。Molmo 模式下不接受直接的 xyz |
| `move_delta` | `dxyz`，`rotation_vector_world`，`gripper="hold"`，`tol=0.003` | 调用 `env.move_delta` |
| `set_gripper` | `gripper: -1 \| 0 \| 1` | -1 张开，+1 闭合，0 不动作 |
| `finish` | `status: "success" \| "stuck"`，`summary` | 返回 `format_terminal_record` 的结束字段。真机没有原生成功判定 |
| `data_state`、`data_read`、`observe` | — | 与 VLABench 一样由工具集自己定义，数组引用用 `StepArtifactRefs` |

和 VLABench 一样重写 `_register_common_tools`，不注册默认的 `finish`。

- 运动工具的 `gripper=-1` 表示先张爪再运动，`+1` 表示运动完成后再闭合。实际执行顺序写进回执。
- 每次动作后，`get_env_state` 重新采集，生成新的 `observation_id` 和步骤记录。
- 状态包含 `observation_id`、`eef_position_m`、`eef_quaternion_xyzw`、`gripper_width_m`、`frame="right_base"`、`table_z_m`、工作空间和上一条回执。图像为 `agentview` 和 `wrist`。
- 出现 `execution_unknown` 时，工具按 LIBERO 的 `execution_state_unknown` 处理，返回终止结果，不再接受动作。
- 提示词仿照 VLABench 的结构，替换机器人说明：一只 AIRBOT Play 右臂加 G2 夹爪，左臂是静止障碍物；SDK 规划的运动不做避障；开度 0–70 mm；没有自动成功判定，只有当前图像显示任务完成时才调用 `finish("success")`。

## 启动、操作和结果

真机主机上执行：

```bash
python -m robots.dosw1.launch --config ~/dosw1-station.yaml \
  --worker <ssh 别名> --worker-root <开发机 RPent 路径> \
  --task "<任务语言>" [--no-motion]
```

启动器在开发机执行的命令，与 [Lento 技能](../.agents/skills/lento/SKILL.md)中的 LIBERO 参数保持一致，机器人相关参数换成 DOS-W1 的：

```bash
rpent --robot dosw1 --dosw1-endpoint http://127.0.0.1:P --dosw1-config <配置> \
  --task-language "<任务语言>" --output-dir outputs/experiments/dosw1/<run_id>/planner \
  --planner stateless --stateless-backend api --policy-mode code --no-am \
  --ruainfer-url <地址> --pointing-mode molmo --no-async-observer \
  --no-code-explanation --stateless-tool-choice auto \
  --model-settings '{"extra_body":{"chat_template_kwargs":{"enable_thinking":false}},"omit_reasoning_effort":true}' \
  --max-cells <N> --code-max-calls <N> --code-timeout-s <N>
```

规划器退出后，启动器请操作员输入判定（`success`、`failure` 或 `invalid`）和备注，写入 `operator.json`，再把真机侧记录复制到 `outputs/experiments/dosw1/<run_id>/robot/`。规划器侧的 `finalize_run` 写 `result.json`，记录 `planner_finish`，`environment_success` 留空。真机回合以操作员判定为准。

`manual.py` 是操作员工具，自己持有设备锁，不能与启动器同时运行：

| 命令 | 作用 |
|---|---|
| `status` | 双臂模式、关节、末端位姿、开度、静止检查，只读 |
| `ready` | 显示当前与目标关节角，操作员输入确认后调用 `move_to_joint_pos(ready_joints_rad)` |
| `gripper open\|close` | 走与 RPC 相同的夹爪路径 |
| `nudge --dxyz` | 走与 RPC 相同的运动路径，用于短距离验收 |

## 从旧代码迁移

| 迁入 | 来源 |
|---|---|
| 反馈解码、`_Latest`、`check_rest`、身份与模式检查、占用检查 | 现场 `rollout/station_io.py` |
| RealSense 配置、内参校验、静止采集 | 现场 `station_io.Station` |
| SDK 调用方式：笛卡尔运动等待 ACCEPTED 再等 FINISHED，夹爪只看首个响应 | 现场 `rollout/supervised.py` 和[笔记 7](7_dosw1_deployment_20261218.md) |
| SDK 替身 | 现场 `rollout/test_planning.py`，改写为新模块的契约测试 |
| 头部和腕部相机变换、正运动学、相机校验、`ground` 的跨视角回退 | 仓库现有 `robots/dosw1/env_client.py` |

不再保留：只提议不执行的 `_request`、每轮新建 CodeSession、`checked_xyz_m` 和阶段状态机、PFS 请求文件和接收窗口、`rollout/legacy/` 的关节伺服执行器、红块专用的提示词与 `Literal`、腕图红色检查。

现有 `robots/dosw1/` 已在 12 月 23 日提交，现行部署的 `rollout/decision.py` 和 `policy.py` 仍直接导入其中的 `Snapshot` 和 `DosW1Toolkit`。替换前先让现行部署改用新入口，或保留这两个导入路径，否则云端请求会立即失败。同步更新 `tests/unit_tests/rpent/robots/test_registry_contracts.py` 中 DOS-W1 的任务示例。

## 测试

离线 CPU 测试放在 `tests/unit_tests/robots/dosw1/`，不依赖 SDK 和相机：

- `config`：必填项、变换方向、标定文件缺失或不一致。
- `observation`：头部和腕部相机的已知点往返变换，编解码无损。
- `motion`：用 SDK 替身覆盖各项下发前拒绝、`completed`、`goal_not_reached`、`rejected_by_driver`、超时和反馈中断导致的 `execution_unknown` 锁定、监视越界、夹爪三种结果，并确认任何路径都不重发。
- `env_server` 和 `env_client`：本地回环 HTTP 往返、令牌与取消、`--no-motion`、身份不符。
- `toolkit`：假客户端加假 Molmo，覆盖 `ground` 反投影、`move_pose` 偏移、`gripper` 顺序、终止后拒绝动作、`finish`。
- `launch`：SSH 参数（`-R`、`ExitOnForwardFailure`）、规划器命令拼接、退出时释放资源。
- 注册契约：只装核心依赖时可以导入，且 `rpent --robot dosw1 --help` 正常。

现场验收顺序。每一步都需要另获授权，并在现场监护下进行：

1. 在真机环境运行离线测试和 `manual status`。
2. `launch --no-motion`：完成连接、观测、定位和一次模型推理，指令数为 0。
3. 空载开合夹爪：`manual gripper open`，再 `close`。
4. `manual ready` 到起始位姿。
5. `manual nudge` 做 2–3 cm 的平移，核对回执误差与实际位移。
6. 正式回合 `launch --task ...`。

## 实现顺序

1. `config.py`、`observation.py` 及其测试。
2. `airbot.py`、`cameras.py`、`motion.py`、`env_server.py`，用 SDK 替身测试。
3. `env_client.py`、`toolkit.py`、`prompts.py`、`robot_spec.py`，用回环服务测试。
4. `launch.py`、`manual.py`。
5. 中英文真机指南 `docs/*/rst_source/real_world_robots/dosw1.rst`，以及 `robots`、`code`、`docs` 三项检查。

代码规模预计与 ARX5（约 2600 行）相当。
