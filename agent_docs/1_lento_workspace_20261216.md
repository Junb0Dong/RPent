# Lento 仿真工作区重构笔记

2026-12-16 · RPent `dev/rpent-lento` · 工作区基于 `89490c7`，重构尚未提交 · RUAInfer `243f48a`

**日常操作统一在 RPent 仓库根目录下完成。** 新入口已通过离线检查和 CPU 仿真验证，尚未提交 GPU 作业。下一步获准使用 GPU 后，用新入口在同一初始场景各跑一次 D 和 B。

研究背景和 A–E 组设计见[上一篇复现笔记](0_lento_simulation_20261215.md)。具体操作见[实验说明](../experiments/README.zh-CN.md)和[百舸部署说明](../deploy/README.zh-CN.md)。

## 改实验还是改部署

| 要做的事 | 从哪里改 |
|---|---|
| 调整重置协议、推理选项和执行预算 | [base.yaml](../experiments/lento/configs/base.yaml) |
| 比较语义地图开关 | [D 组](../experiments/lento/configs/baseline.yaml)和 [B 组](../experiments/lento/configs/no_map.yaml)继承同一份基础配置 |
| 选择任务和种子 | [单回合](../experiments/lento/configs/suites/smoke.yaml)或[批量评测](../experiments/lento/configs/suites/libero.yaml) |
| 调整作业资源、时限和仿真用卡 | [百舸配置](../deploy/baige/pro6k.yaml)，默认单机双卡、限时 1 小时、关闭自动重试 |
| 调整服务用卡、精度、端口和显存占用 | [RUAInfer 配置](../deploy/inference/pro6k.yaml) |
| 更换队列、镜像或 PFS 数据源 | 本地 `deploy/baige/job.env`，权限为 `600`。Git 只跟踪[模板](../deploy/baige/job.env.example)，凭据留在 `~/.aihc/config` |

默认场景是标准 LIBERO 的 `libero_object`、任务 0、种子 0。两组都用 Lento-1.0、Molmo2 和 `--reset-protocol lento`，关闭异步观察、思考和代码解释。每回合最多执行 60 个 Python 代码单元。每个单元最多调用 32 次机器人工具，运行时限为 600 秒。D 开启地图，B 关闭地图并跳过 FastSAM-x 和 SigLIP2。

## 必须保留的运行条件

- **保留 `../lento-baige` 原路径。** 两套 Python 3.11 环境的解释器和命令入口都引用绝对路径。开发机和容器须把同一份 PFS 读写挂载到仓库的父目录。[链接脚本](../deploy/link_resources.sh)用 19 个软链接复用环境、权重、LIBERO 资源、缓存、工具和旧记录。遇到冲突先查链接目标，避免覆盖原文件。
- **可写配置用独立副本。** 首次 CPU 检查时，RLinf 把新环境路径写回了旧 LIBERO 配置。已恢复原内容。[运行环境脚本](../deploy/runtime/env.sh)将 LIBERO 和 YOLO 的可写配置放在 `.cache/runtime/`，复测前后两份旧配置的哈希一致。
- **兼容库只给推理进程加载。** GPU 0 用 BF16 运行 Lento，GPU 1 运行 Molmo2、可选的分割服务和 MuJoCo EGL。保留 CUDA 13.2 兼容库、Blackwell PTXAS、双卡 FlashAttention 2 BF16 检查和编译缓存。仅 Molmo2 设置 `VLLM_MAX_STOP_STRINGS=5`。定位是否成功要看实际工具调用和 `services/molmo.log`。

## 从工作区离线复查

以下命令不会提交作业。CPU 检查需要 OSMesa、Landlock 和 seccomp。

```bash
bash deploy/link_resources.sh
bash deploy/runtime/check.sh
bash deploy/runtime/check_cpu.sh
bash deploy/baige/submit.sh check --config experiments/lento/configs/baseline.yaml
bash deploy/baige/submit.sh check --config experiments/lento/configs/no_map.yaml
```

预览中 D 应有 `planner`、`grounder`、`segmenter`，B 只需前两个角色。`check` 在本地生成作业配置，`status` 查询百舸，只有 `submit` 会申请 GPU。

## 本次验证记录

| 范围 | 证据与结论 |
|---|---|
| 旧入口双卡 PRO 6K 仿真 | `outputs/legacy/runs/D-20261215-135752-CZzL0v/episode/result.json` 记录环境原生成功，耗时 73.952 秒。同目录有 `episode.mp4`。4 次历史启动中，1 次有效成功、1 次无效、2 次缺少结果，尚无 D/B 配对样本。 |
| 新入口离线预览 | D/B 的 RPent 参数和解析后的推理配置与旧脚本一致。与成功作业回执比对，只有任务名和启动命令不同。 |
| 新入口 CPU 仿真 | 沙箱、场景重置和三维反投影通过。两路 512×512 RGB 图像及主相机深度与旧样本逐元素一致。复测产物在 `outputs/logs/cpu-u7cr968t/`。 |
| 仓库检查 | 新增 10 个回归测试通过。将 `.cache/runtime/bin` 加到 `PATH` 后，CPU 测试共 3,683 个通过、8 个跳过。现有环境缺少 `docutils`，排除了两个文档检查测试文件。日志在 `outputs/logs/cpu-unit.KdPfaj`。当前分支与 `origin/main` 无共同祖先，改用 `python3 .agents/skills/route.py check --base HEAD` 检查工作区，通过。 |

## 下一轮如何比较 D 和 B

1. 先验证上述单回合。检查新运行目录 `outputs/experiments/lento/` 下的配置快照、版本、服务日志、录像和 `result.json`。只有 `valid=true` 且 `environment_success=true` 才算成功。规划器调用 `finish` 或进程正常退出都不足以判定成功。
2. 两组用相同任务和种子分片。当前矩阵为 4 套任务 × 10 个任务 × 3 个种子，每组 120 回合。种子 0、1、2 用于本地对比，尚未核实论文的留出种子。安排分片时要给服务启动留出时间。
3. 中断后沿用原配置、分片和版本，用 `--resume` 指向原运行目录。有效回合无论成败都保留，缺失或无效的回合另建目录重试。汇总以有效回合为分母，单列无效和缺失记录。D − B 只统计双方各有一次有效结果的匹配样本。

预览 D 组第一片的 10 个回合。

```bash
.venv-sim/bin/python experiments/lento/batch.py --dry-run \
  --config experiments/lento/configs/baseline.yaml \
  --suite experiments/lento/configs/suites/libero.yaml --shard 1/12
```

汇总旧入口的历史记录。

```bash
.venv-sim/bin/python experiments/lento/summarize.py --input outputs/legacy/runs
```

新作业有结果后，把汇总命令的输入换成 `outputs/experiments/lento`。每次汇总都会在 `outputs/summaries/` 下新建目录，保存 `episodes.csv` 和 `summary.json`。
