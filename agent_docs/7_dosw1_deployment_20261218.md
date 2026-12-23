# 7 · DOS-W1 右臂真机部署

2026-12-18 至 12-21，现场时间；12 月 23 日整理 RPent 代码后更新。本文合并了原笔记 7–13 和 15，只保留现行方案、仍有效的硬件与标定结论、真机运行结果和证据位置。被替代的做法汇总在文末"已放弃的路线"。原文备份在开发机 `/dongjunbo01/dosw1_lento/archive/agent_docs-20261221/`。待实施的重构方案见[笔记 8](8_dosw1_redesign_20261218.md)。

## 现行方案

Lento-1.0 控制 DOS-W1 右臂，左臂只在启动时归位。每轮拍照后请求 Lento，模型给出的动作原样交给 AIRBOT SDK。现场不做安全检查，安全完全依赖现场监护和独立急停。

| 位置 | 内容 |
|---|---|
| 真机（登录方式见开发机部署目录的 `HANDOVER.md`） | 部署目录 `~/junbo/dosw1_lento/`，18 个文件，`SHA256SUMS` 的哈希以 `9f0cf085` 开头。dos-w1 环境，AIRBOT SDK 5.1.6。操作说明见目录内 `rollout/USAGE.zh-CN.md` |
| 开发机部署目录 `/dongjunbo01/dosw1_lento/` | `stack.py` 提交百舸双卡会话（Lento-1.0 + Molmo2-8B）。`rollout/relay.py` 接收真机请求，`preview.py` → `rollout/decision.py` → `rollout/policy.py` 在 PFS 上逐请求处理，改动即时生效 |
| RPent `robots/dosw1/` | `env_client.Snapshot` 加载观测与标定并做定位，`toolkit.DosW1Toolkit(episode=True)` 提供 Lento 工具。云端 `PYTHONPATH` 先放 RPent，`rollout/decision.py` 和 `policy.py` 直接导入这两个类，改动下一个请求就生效。12 月 23 日提交 |

### 一个回合

在真机终端运行：

```bash
cd ~/junbo/dosw1_lento
./rollout.sh --task "Pick up the yellow cube and hold it above the table."
```

1. 归位：双臂依次 `set_params(0.5, 0.1)`、`switch_mode(PLANNING_POS)`、`move_to_joint_pos(INITIAL_JOINTS)`、闭爪。返回值只记录，不检查到位。
2. 每轮拍头部和右腕的 RGB-D（取 8 帧中值深度），连同右臂状态和历史一起上传，约 1.8 MB。
3. Lento 写一个 Python cell：最多 4 次 `ground`，加最多 1 个动作。
4. 真机原样执行动作：`move_pose`、`move_delta` 保持当前姿态，调用一次 `move_to_cart_pose(blocking=True)`；`set_gripper` 张开发 60 mm，闭合发 0 mm。
5. 循环到 `finish` 或 50 轮。结束后保持现状，不松爪、不复位。
6. 只有三种情况会中止：回复与观测不对应、反馈流 2 秒无数据、SDK 抛异常或服务不可达。

`--task` 默认是抓红块。`--check`、`--check-service`、`--check-feedback` 是只读检查。`--execute` 和默认只读入口仍先做红块起始检查，属于旧流程。每次运行都录头部、右腕、左腕三路视频。

### Lento 工具

| 工具 | 行为 |
|---|---|
| `ground(query, camera)` | 查询由模型自写。`camera` 取 `agentview`（头部）或 `wrist`（右腕）。Molmo2 选点后，优先用同一台相机的深度反投影；深度无效时，用另一台相机测深，反投影偏差在 24 像素以内才采用。只读 |
| `move_pose(arm='right', xyz)` | 绝对目标，保持姿态 |
| `move_delta(arm='right', dxyz)` | 相对实测位置，保持姿态 |
| `set_gripper(arm='right', mode)` | `open` 为 60 mm，`close` 为完全闭合 |
| `finish(success)` | 结束回合，没有自动判定 |

提示词在 `rollout/policy.py`，包含任务、两台相机的用途、查询的写法，以及"`xyz` 是表面点，动作后要重新定位"。

### 坐标与标定

- 坐标系为右基座系，X 向前、Y 向左、Z 向上，单位为米。桌面 Z = 10 mm，固定标定值。
- 头部相机：`inv(T_world_rbase) × T_world_image1`。
- 腕部相机：`FK_play_g2(q) × T_end_link_image3`。手眼外参是用同一份 URDF 的正运动学解出来的，所以 FK 也用拍照时的关节角，并核对 `urdf_sha256`。FK 与 SDK 末端位姿相差约 1 mm、不超过 0.06°（109 帧）。
- 依据为 `/dongjunbo01/dosw1_lento/dosw1-real-config.zh-CN.md` 第 4、6 节。
- 在归档帧上，两台相机算出的红块 XY 相差约 1 cm。
- 初始姿态下，末端向前下方倾斜约 35°，指尖比 TCP 低约 17.6 mm。程序不转腕。

## 仍有效的硬件与 SDK 结论

- **规划模式**：每次只接收一个目标。阻塞的笛卡尔调用先等 ACCEPTED，再等 FINISHED。没有公开的取消接口，Ctrl+C 未必立即生效。
- **夹爪**：夹爪接口忽略 `blocking`，收到首个响应就返回，下一轮拍照时手指可能还在动。开度不能证明已经夹住。
- **伺服模式**：两种伺服模式都要求持续下发，旧版逐点执行器与这一契约不符。
- **速度**：驱动原来是 FAST 档（1.0/0.5），现在每次归位都设为 DEFAULT 档（0.5/0.1）。
- **反馈**：频率约 250 Hz，曾出现一次 20 ms 的间隔。
- **右爪**：17:08 出现过跟踪停滞，停在约 32 mm，原因未查明。20:41 起开到 60.6 mm、合到约 0 mm 都正常。
- **设备共用**：现场另一套 `monitor.py --control` 用另一把设备锁，运行前必须先关掉它。

## 真机运行结果

12 月 18 日 20:40 以后的真机运行如下。表中数据取自云端记录 `runs/lento-w1-261218-153341/` 和 `observations/`，均为改动前的旧提示词，任务都是抓红块。现场没有记录物理结果。

| 开始 | 轮数 | 动作数 | 结束方式 | 结束前开度 |
|---|---:|---:|---|---|
| 20:40 | 1 | 1 | 第 2 轮反馈间隔超限，停止（无效） | — |
| 20:46 | 0 | 0 | 首次拍照时夹爪仍在合拢，停止（无效） | — |
| 21:42 | 6 | 5 | `finish(True)` | 25.8 mm |
| 21:52 | 6 | 5 | `finish(True)` | −0.4 mm |
| 21:54 | 22 | 21 | `finish(True)` | −0.4 mm |
| 21:57 | 10 | 9 | `finish(True)` | 26.6 mm |
| 22:03 | 10 | 9 | `finish(True)` | 26.1 mm |
| 22:05 | 7 | 6 | `finish(True)` | 26.8 mm |
| 22:06 | 7 | 6 | `finish(True)` | −0.2 mm |
| 22:08 | 6 | 5 | `finish(True)` | 26.7 mm |
| 22:10 | 6 | 5 | `finish(True)` | −0.1 mm |
| 22:12 | 6 | 5 | 闭爪后中断 | — |
| 22:13 | 22 | 20 | `finish(True)` | −0.2 mm |

- **按开度看**：10 次 `finish(True)` 中，5 次停在约 26 mm，与 26 mm 的方块边长相符；另外 5 次合到约 0，是空抓。模型每次都报告成功，所以成功与否只能靠现场核实。
- **定位误差**：22:10 那次按头部 `ground` 去抓，偏了约 1.5 cm，抓空。这是 12 月 21 日加入腕部定位的直接原因。
- **其他无效运行**：21:40 设备锁被占，21:41 被 Ctrl+C 中断。

## 验证与部署包

| 范围 | 结果 |
|---|---|
| RPent `tests/unit_tests/robots/dosw1` 和注册契约 | 69 项通过（12 月 23 日删除回执校验后） |
| 云端 `rollout/test_policy.py`（从 RPent 根运行，PYTHONPATH 依次为 RPent、部署目录） | 19 项通过，含真实标定包的 FK 核对。12 月 23 日整理代码前后各运行一次 |
| 真机 `rollout/test_planning.py`，开发机和真机断网各运行一次 | 61 项通过 |

- **打包**：部署包在开发机 `checks/<名称>/` 下，现行版本为 `checks/cam-choice-2220/`，包括 `station.tar`、`sync.sh`、`sync.log` 和改动前的备份 `before/`。
- **同步**：12 月 21 日 10:39 经用户同意登录真机，完成同步。
- **回滚**：在真机部署目录执行 `tar -xf ../dosw1_lento-before-cam-choice.tar`，回到 21:58 版。更早的 `dosw1_lento-before-*.tar` 也保留在真机 `~/junbo/` 下。
- **运行记录**：真机在 `~/junbo/dosw1_lento/rollouts/<编号>/`，包括 `receipts.jsonl`、`motion.jsonl`、`home.json`、`result.json` 和 `video/`。云端在会话目录的 `req-pick-*.{json,log,result,trace}`。

## 已放弃的路线

| 路线 | 结果 | 替代 |
|---|---|---|
| 关节伺服逐点执行器：MoveIt 预检 14 段，450 ms 内确认到位 | 首次 3 mm 试动，0/1 段确认，原因无法从数据区分。配套的回放、现场复核和回执校验（`replay.py`、`edge_replay.py`、`Probe.review`）12 月 23 日从 RPent 删除，备份在开发机 `/dongjunbo01/dosw1_lento/archive/rpent-dosw1-20261223/` | SDK 笛卡尔规划，`PLANNING_POS` |
| 阶段状态机：只提议不执行的工具、`checked_xyz_m`、红块轮廓拟合 | 起始姿态下，下探参考点的离桌余量约 5 mm，会被拒绝；用户要求简化流程 | 一键自动执行；红块拟合于 12 月 21 日删除 |
| 现场安全检查：行程、离桌、两臂间距、反馈时效、停稳、到位确认、拍照时运动 | 用户在 12 月 18 日 20:37 至 21:11 分批要求删除 | 现场监护加独立急停 |
| 双视角红色校验 | 归位姿态下腕图看不到红块，被拒绝 | 模型自选相机定位 |
| 双色预演 `preview.py`、`rpent --robot dosw1` 只提议试动 | 只验证了沙箱，不驱动机器人 | 代码仍保留，仅用于离线检查 |
| `junbo/dm05_agent` 副本 | 12 月 18 日已清理 | — |

## 下一步

1. 开新的推理会话，先拿归档帧发一次只读请求，确认模型会自己写 query、也会用 `wrist` 定位。
2. 真机运行时，用 `--task` 指定任务，并在现场逐回合记录是否真正夹起。
3. 决定是否按笔记 8 重构，把安全检查放回真机侧服务。
