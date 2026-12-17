# Lento 的推理闭环与五个原子动作

2026-12-16 · RPent `89490c7` · RUAInfer `243f48a` · 标准 LIBERO · `--code-api lento --pointing-mode molmo --map`

把字母汤罐放进篮子，Lento 做了 **10 轮决策，调用了 11 次原子动作，仿真器执行了 698 个控制步**。第 4 轮最能说明三者的关系。模型只生成一次代码，夹爪先用 20 步闭合，机械臂再用 89 步抬升。两次动作之间没有再次请求模型。

2026-12-15，旧入口 D 组在 `libero_object` 任务 0、种子 0 上完成了这个回合，采用 `lento` 重置协议。百舸双卡 PRO 6K 上，GPU 0 运行 BF16 的 Lento-1.0，GPU 1 运行感知服务和 MuJoCo。异步观察器已关闭，标准 LIBERO 在模型推理期间暂停物理仿真。

## 一轮推理怎样运行

Lento 通过 Min ARI（最小完备智能体与机器人接口）选择下一步动作。外层循环由模型根据图像和执行反馈做决策，内层循环由控制器根据实测位置修正运动。

| 阶段 | 输入 | 输出与用途 |
|---|---|---|
| 采集观测 | 环境重置或运动后的仿真状态 | [观测缓存](../robots/libero/lento/observation.py#L290)保存主相机和腕部相机的 RGB-D、相机标定、末端位姿、夹指关节位置和接触信息。每次采集分配一个 `observation_id`，用于核对测量来自哪一帧。 |
| 更新地图（D 组） | 两路 RGB 图像、有效深度和标定 | FastSAM-x 提出候选区域，SigLIP2 匹配类别。RPent 用区域内的三维点估计中心和范围，关联历史记录，生成带有 `near`、`above` 等关系的[语义地图](../components/tools/lento/semantic_map.py#L62)。 |
| 组装模型输入 | 任务指令、工具说明、历史代码和执行反馈、当前状态与预算 | `stateless` 规划器每轮[重新组织历史](../rpent/stateless/feedback_layout.py#L81)，附上最新地图和两张 512 × 512 RGB 图像。深度矩阵和标定参数留在缓存中，工具可按引用读取。 |
| 生成并执行代码 | Lento 接收本轮图文输入 | 模型通过 `python(code=...)` 提交一个 Python 代码单元（Cell）。`accepted=true` 只表示已接收。RPent 随后在沙箱中执行代码，各个 `robo` 调用同步返回，后续语句可直接使用返回值。 |
| 反馈与终止 | 动作执行结果、机器人状态和环境终止信号 | 运动结束后刷新观测和地图。若环境报告成功，RPent 结束回合。若任务仍在继续，模型可以根据实际到达位置调整下一步动作。 |

本回合最多允许 60 个 Cell。每个 Cell 最多调用 32 次原子动作，单个 Cell 的执行时限为 600 秒。模型在下一轮才能看到运动后的图像。第 1 轮只做定位，所以下一轮多了一条测量结果，两路图像的 `observation_id` 保持不变。

### 有了地图为什么还要定位

首轮地图有 46 条区域记录，其中 15 条标为 `unknown`。RUAInfer 当时的默认类别词表没有 `alphabet soup` 和 `basket`。地图提供粗略的空间关系，Molmo2 则能按“牛奶盒后面蓝色罐头的罐盖中心”这样的描述，在指定视角中选择一个像素。

从像素到三维点分两步。RPent 用深度和相机内参把每个像素[反投影到相机坐标系](../robots/libero/lento/observation.py#L65)，再用相机外参变换到世界坐标系。[Molmo2 返回像素](../robots/libero/lento/observation.py#L494)后，RPent 在同一帧查出该点的世界坐标。模型据此决定从哪里接近、夹爪要下降多深。

## 五个动作怎么选

| 模型需要解决的问题 | 原子动作 | 调用 Molmo2 | 移动机械臂或夹爪 |
|---|---|---|---|
| 罐盖中心在哪里？ | [`ground`](../robots/libero/lento/surface.py#L1788) | 是 | 否 |
| 怎样到达罐盖上方 10 cm？ | [`move_pose`](../robots/libero/lento/surface.py#L1305) | 指定位置时调用，原地旋转时跳过 | 是 |
| 怎样从当前位置再抬高 18 cm？ | [`move_delta`](../robots/libero/lento/surface.py#L1356) | 否 | 是 |
| 怎样在原地夹紧或松开？ | [`set_gripper`](../robots/libero/lento/surface.py#L1656) | 否 | 是 |
| 可以结束任务了吗？ | [`finish`](../robots/libero/lento/surface.py#L1852) | 否 | 否 |

**先看移动前是否需要用测量结果做决定。** 已知要去哪个可见点、偏移多少，直接用 `move_pose`，它会[在内部定位](../robots/libero/lento/surface.py#L1071)。需要先比较多个点、检查上一步是否对齐，或根据测量结果决定是否移动时，用 `ground` 只测不动。若已算出相对位移，可直接交给 `move_delta`。参见[新入口的碗盘对齐与罐盖定位两例](6_lento_libero_review_20261217.md#什么时候需要单独调用-ground)。

[D 组和 B 组](../experiments/README.zh-CN.md)都保留这五个动作。关闭语义地图后，模型仍可按需调用 Molmo2。代码中的三维位置和位移都使用**世界坐标系，单位为米**，旋转角度用弧度。

## 结合汤罐回合理解参数

以下 Cell 1–4 摘自汤罐回合，保留了调用参数，仅调整排版。`finish` 另给示例。

### 1. ground 先测一个可见点

```python
# Cell 1
r = robo.ground(
    query=(
        "center of the top lid of the blue alphabet soup can at the back left, "
        "behind the milk carton, not the red green can in front"
    ),
    camera="agentview",
)
```

本次返回 `pixel_xy=[129, 226]`（列、行）和 `world_xyz≈[-0.1374, -0.2430, 0.0735]`。这个点落在罐盖可见表面，夹爪还没有移动。

每轮模型同时看到主相机 `agentview` 和腕部相机 `wrist` 的图像。`camera` 选择用哪张图定位。重复调用 `ground` 会使用当前缓存的 RGB-D。要改变腕部视角，需移动机械臂，再查看下一轮图像。

### 2. move_pose 以目标表面为参照移动

```python
# Cell 2
r = robo.move_pose(
    target={
        "query": "center of the top lid of the blue alphabet soup can at the back left behind the milk carton",
        "camera": "agentview",
        "offset_xyz": [0, 0, 0.1],
    },
    target_pitch=0,
    target_yaw=0,
    gripper=-1,
)
```

在 Molmo 模式下，指定绝对位置要传入 `target.query`，不能直接传 `xyz`。接口会重新定位，按 **目标位置 = 本次测得的表面点 + offset_xyz** 计算。定位失败会返回 `localization_failed`，本次不尝试移动。

Cell 2 重新测得罐盖高度约 0.0734 m，加上 0.1 m，末端目标高度约为 0.1734 m。模型让夹爪张开、朝下接近。靠近后，Cell 3 改用腕部图像，将目标设在新测得的罐盖表面下方 2.5 cm。

```python
# Cell 3
r = robo.move_pose(
    target={
        "query": "center of the round gray lid of the alphabet soup can centered in the wrist image",
        "camera": "wrist",
        "offset_xyz": [0, 0, -0.025],
    },
    gripper=-1,
)
```

省略姿态参数会保持朝向。需要指定绝对姿态时，可以用 `target_pitch` 和 `target_yaw`，或用单位四元数 `quaternion_xyzw`，两种表示不能混用。仅改变朝向时可省略 `target`。

### 3. set_gripper 在原地闭合夹爪

Cell 4 在一个代码单元中连续完成闭合和抬升。

```python
# Cell 4
r = robo.set_gripper(gripper=1, steps=20)
r = robo.move_delta(dxyz=[0, 0, 0.18], gripper="hold")
```

第一行保持末端位姿，驱动夹爪。`1` 闭合，`-1` 张开，`0` 保持执行器目标。`steps` 默认 5 个控制步，本次闭合用了 20 步。判断是否夹稳还要看手指关节位置、接触反馈和抬升后的图像。

### 4. move_delta 从当前位置抬升

Cell 4 的第二行按 **目标位置 = 动作开始时实测的末端位置 + dxyz** 计算。这里从约 0.053 m 抬向 0.233 m，`gripper="hold"` 延续夹爪控制目标。底层用 89 步完成抬升，最终三维位置误差约 2.49 mm。

单次 `dxyz` 的长度上限为 0.30 m。纯平移时，[控制器](../robots/libero/lento/motion.py#L167)每步用目标位置减去实测位置，将各轴位移限制在 `step_clip` 以内，再交给仿真器。`move_delta` 默认最多执行 120 步，`step_clip` 为 0.008 m，位置容差 `tol` 为 0.003 m。需要相对旋转时可加 `delta_pitch`、`delta_yaw`，或使用世界坐标系旋转向量 `rotation_vector_world`。底层操作空间控制器不做路径碰撞检查。

### 5. finish 请求结束任务

```python
# 接口示例，汤罐回合没有执行这段代码
r = robo.finish(status="success", summary="The soup can is in the basket.")
```

若环境尚未确认成功，`finish(status="success", ...)` 会返回 `task_not_complete`，模型可以继续尝试。提示词要求将 `status="stuck"` 留给预算明确耗尽或宿主已报告终止的场景。环境也可以在动作执行期间[直接结束回合](../robots/libero/lento/surface.py#L514)。

## 沿着 10 轮决策读执行反馈

先看 `r["result"]` 了解本次调用，再看 `r["state"]` 中的机器人状态和 `task_success`。Cell 4 两次给 `r` 赋值，第二次会覆盖第一次的返回值。要分别查看闭合和抬升的反馈，可在 `code_policy/calls.jsonl` 中找出 `cell=4` 的两条记录。

即使出现 `execution_failed`，机械臂也可能已经移动。下一步应对照目标位置和实际到达位置，避免重复整段位移。

| 轮次 | 原子动作 | 本轮结果与下一步依据 | 控制步数 |
|---|---|---|---:|
| 1 | `ground` | 主相机定位罐盖，返回像素 `[129, 226]` 和三维表面点。 | 0 |
| 2 | `move_pose` | 主相机重新定位到 `[127, 226]`，张开夹爪移到罐盖上方，末端高约 17.29 cm。 | 45 |
| 3 | `move_pose` | 切换到腕部近景，定位到 `[256, 282]`，末端下降到约 5.48 cm。 | 19 |
| 4 | `set_gripper`、`move_delta` | 闭合后和抬升后，左夹指均有 2 个接触点，右夹指均有 5 个。 | 109 |
| 5 | `ground` | 主相机定位篮底中心 `[396, 253]`。从末端到该点，水平位移约为 `[+7.5, +48.8]` cm。 | 0 |
| 6 | `move_delta` | 保持夹爪，沿世界坐标轴移动 `[3.5, 24, 4]` cm。 | 117 |
| 7 | `move_delta` | 继续移动 `[3.5, 24, 0]` cm。两段合计请求水平位移 `[7, 48]` cm，接近第 5 轮测得的差值。 | 118 |
| 8 | `move_delta` | 请求下降 17 cm，用完步数后，实际高度从 27.00 cm 降到 19.05 cm。 | 120 |
| 9 | `move_delta` | 改为沿 X 轴移动 5 cm、下降 4 cm。距新目标仍差 4.14 mm，超出 3 mm 容差。 | 120 |
| 10 | `move_delta` | 保持夹爪，再请求下降 4.5 cm。末端距目标还有 33.67 mm 时，环境报告成功。 | 50 |

### 为什么最后一个动作未到位，任务却成功了

第 8–10 轮都返回了 `execution_failed`。前两次用完了控制步数，模型随后从实际位置继续调整。第 10 轮执行到第 50 步时，LIBERO 已给出 `terminated=true`，控制器提前停止。

动作检查的是末端位置误差。该任务的 BDDL 目标是 `(In alphabet_soup_1 basket_1_contain_region)`，检查汤罐是否进入篮子的指定区域。任务没有单独要求松开夹爪。这个回合没有显式松爪，也没有调用 `finish`，最终记录为 `native_task_success`。**评测以 [`result.json` 的判定规则](../robots/libero/result.py)为准，只有 `valid=true` 且 `environment_success=true` 才计为成功。**

## 核对耗时与原始记录

本地原始记录位于 `outputs/legacy/runs/D-20261215-135752-CZzL0v/episode/`。按轮次对照以下文件，能还原从模型请求到环境判定的过程。

| 文件 | 本回合可核对的内容 |
|---|---|
| `stateless/turn_0001.json` 至 `turn_0010.json` | `request_text`、`images`、`code` 分别记录输入文本、图像元数据和生成代码。模型请求与代码提交（`submission_elapsed_s`）累计 51.56 秒，代码执行（`execution.elapsed_s`）累计 16.89 秒。 |
| `code_policy/cell_*.py`、`code_policy/calls.jsonl` | 按 `cell` 对照代码和工具返回值。2 次显式 `ground` 和 2 次 `move_pose` 内部定位合计约 1.25 秒。9 次运动后的地图刷新合计约 2.27 秒。两项都已计入代码执行时间。 |
| `stateless/report.json` | 10 轮累计输入 212,039 个 token，输出 616 个 token。单轮输入从首轮的 15,389 个增加到末轮的 25,156 个。 |
| `result.json`、`episode.mp4` | 回合总耗时 73.952 秒。录像按控制步记录，698 帧不含初始化的 15 步和等待模型推理的时间。对照模型主相机图像时，需将录像画面水平翻转。 |

地图刷新耗时只覆盖运动后的更新。地图还会改变模型输入长度，也可能影响决策轮数。这个历史回合没有配对的 B 组结果，无法据此估算地图对总耗时或成功率的影响。后续对比见[研究进度](CURRENT.md)。
