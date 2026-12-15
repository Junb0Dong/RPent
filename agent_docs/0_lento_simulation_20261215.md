# Lento 1.0 仿真复现笔记

2026-12-15 · RPent `dev/rpent-lento` · `2ffeb84` · 方案讨论，尚未实测

**先用现有的 PRO 6K 跑标准 LIBERO，优先比较完整配置 D 和关闭语义地图的配置 B。** 论文支持用 MolmoPoint 做语义定位，但没有单独报告打开语义地图能提高多少成功率。D 和 B 的配对实验可以回答这个问题，也能测出保留地图的显存和时间成本。

## 为什么一个 Lento 权重还要配三个感知模型

论文主页重点介绍的 [Lento-1.0](https://huggingface.co/RLinf/Lento-1.0) 是策略模型。作者用 6,584 条仿真闭环轨迹、108,251 个 Python 代码单元微调 Qwen3.8-27B。策略学习选择动作、检查执行反馈和纠错。RPent 负责执行代码，并把相机图像、机器人状态和执行结果交给模型。

以“把红杯子放进白盘子”为例，各组件的分工如下。

| 组件 | 在任务中做什么 |
|---|---|
| Lento-1.0 | 决定先抓杯身，再移到盘子上方。根据夹爪和执行反馈判断是否需要重抓 |
| MolmoPoint（Molmo2-8B） | 按需把“红杯子杯身中心”定位到图像像素。LIBERO 再用深度和相机标定参数计算三维坐标 |
| FastSAM-x | 提出杯子、盘子等物体的候选区域 |
| SigLIP2 | 将候选区域和物体名称匹配。结合深度后，语义地图记录物体类别、三维中心和范围等信息 |
| LIBERO 控制器和仿真器 | 执行位姿、位移和夹爪动作，由环境判断任务是否成功 |

MolmoPoint 解决“这一步要指向哪里”，语义地图提供“场景里有哪些物体、分布在哪里”。策略通过 `ground`、`move_pose`、`move_delta`、`set_gripper`、`finish` 五个操作与环境交互。这条路线无需 Pi0.5 和 SAM3。

## 论文能回答哪些问题

下表来自[论文 v1](https://arxiv.org/html/2612.18627v1)。各行是论文报告的成功率，本地尚无测试结果。

| 实验 | LIBERO | LIBERO-Pro | 能说明什么 |
|---|---:|---:|---|
| 表 1，Base Qwen | 5.38% | 6.41% | 相同 Min ARI 接口下的基础模型表现 |
| 表 1，完整 Lento 1.0 | **84.87%** | **76.67%** | 多环境数据微调后的主实验参考值 |
| 表 4，仅用 LIBERO 数据训练，直接监督像素坐标 | 37.69% | 37.50% | 直接预测像素的训练方案 |
| 表 4，仅用 LIBERO 数据训练，语义查询配合 MolmoPoint | **76.80%** | **76.20%** | 语义定位的训练方案 |

- **表 4 比较了两种训练方法。** 在标准 LIBERO 上，语义定位提高了 39.11 个百分点。四个基准的平均成绩从 29.46% 提高到 51.00%。给发布权重切换 `--pointing-mode pixel` 只能测量改变推理接口的影响，无法复现表 4 的像素监督模型。
- **表 17 比较了上下文管理方案。** 在 8 张 H100 上开启 Observer 后，LIBERO-10 的平均单轮延迟从 1.705 秒降到 1.444 秒。实验同时调整了历史图像和缓存管理，无法单独归因于语义地图，也没有给出 B 和 D 的成功率排名。

## 用同一批任务比较五种配置

当前分支的 [LIBERO 参数](../robots/libero/robot_spec.py) 支持独立切换定位方式和语义地图。[推理服务配置](../rpent/cli/inference.py) 支持指定模型及服务地址。模型权重和推理服务需要另行准备，`--code-api lento` 只选择操作接口。

| 编号 | 策略权重 | 定位和地图参数 | 目的 |
|---|---|---|---|
| D | Lento-1.0 | `--pointing-mode molmo --map` | 建立最接近论文主实验的基线 |
| B | Lento-1.0 | `--pointing-mode molmo --no-map` | 与 D 比较，测量语义地图的收益和开销 |
| C | Lento-1.0 | `--pointing-mode pixel --map` | 与 D 比较，测量改用直接像素定位的影响 |
| A | Lento-1.0 | `--pointing-mode pixel --no-map` | 测量同时移除两个感知功能后的表现 |
| E | 原始 Qwen3.8-27B | `--pointing-mode molmo --map` | 与 D 比较，评估微调带来的变化 |

先跑 D 和 B，再补 C、A、E。每组使用相同的任务、初始场景、解码设置和执行预算。换成 E 时要确认服务端实际加载了基础模型。测显存时记录哪些服务仍常驻 GPU，关闭调用后常驻进程仍可能占用显存。

## 选择硬件

暂按 PRO 6K 为 RTX PRO 6000 Blackwell 96 GB 估算，卡数和可用显存待确认。标准 LIBERO 在模型推理期间暂停物理仿真，适合先验证策略能力。

| 可用资源 | 部署建议 |
|---|---|
| 1 张 PRO 6K | 先试 BF16、单并发、关闭异步 Observer。分阶段加载策略、感知和 EGL 仿真，记录峰值显存 |
| 2 张 PRO 6K | 一张运行 Lento，另一张运行 MolmoPoint、语义地图和仿真，便于分别管理显存 |
| 1 张 H200，141 GB，需要排队 | 单张 PRO 6K 放不下完整服务，或批量评测吞吐不足时再考虑 |

按 BF16 每个参数约 2 字节粗算，27B 和 8B 两组权重合计约 70 GB。还要给分割模型、视觉编码、KV 缓存、推理框架和渲染留空间。单卡能否完整运行要实测。[RUAInfer 的 RTX 内核](https://github.com/RLinf/RUAInfer/tree/main/ruainfer/engines/kernels/sm120_rtx)包含 PRO 6000 的 NVFP4 支持，完整 BF16 服务仍需单独验证。先建立 BF16 基线，再评估量化。

## 从单任务到批量评测

1. **验证闭环。** 使用 `libero_object` 的任务 0、种子 0，检查 Python 工具调用、目标定位、三维投影、夹爪反馈和环境判定。单次运行仅用于验证链路。
2. **小规模配对。** 从 `libero_spatial`、`libero_object`、`libero_goal`、`libero_10` 各预选两个任务，每个任务跑三个种子。每组 24 回合，D 和 B 共 48 回合。逐对查看哪些任务由成功变失败或由失败变成功，同时记录耗时和显存。
3. **扩大覆盖。** 四套任务各 10 个任务、三个种子，每个组合一次共 120 回合。论文要求测试种子与训练轨迹分离。[环境初始化](../components/sim/libero/env_server.py)按 `seed % trials` 选择任务内的初始状态。正式对比前要核实种子编号、重置协议、重复次数和统计口径。120 次等权二元结果无法直接得到 84.87%。
4. **扩展评测。** LIBERO-Pro 按四套任务的 Position 和 Task 两类扰动分别评测，共八组。LIBERO-Dynamic 在推理期间继续推进物理仿真，论文报告 49.2%，需另外控制硬件、Observer 和延迟口径。

### 配置 D 的单任务命令

在 Linux 上准备 NVIDIA EGL、Python 执行沙箱和 LIBERO 资产。激活 `robot-libero` 环境，将 `RUAINFER_URL` 指向已启动的服务。核对服务端的 Lento 权重版本、BF16 精度、MolmoPoint 和 FastSAM-x + SigLIP2。健康检查只能确认服务可用。

```bash
rpent check-inference --ruainfer-url "${RUAINFER_URL:?请先设置服务地址}" \
  --roles planner grounder segmenter

rpent --robot libero --libero-type standard --suite libero_object --task 0 --seed 0 \
  --planner stateless --stateless-backend api --policy-mode code --code-api lento \
  --ruainfer-url "$RUAINFER_URL" --reset-protocol lento \
  --pointing-mode molmo --map --no-async-observer \
  --no-code-explanation --stateless-tool-choice auto \
  --model-settings '{"extra_body":{"chat_template_kwargs":{"enable_thinking":false}},"omit_reasoning_effort":true}' \
  --max-cells 60 --code-max-calls 32 --code-timeout-s 600
```

当前分支把 `--reset-protocol lento` 映射到 `xr3`。配置 B 将 `--map` 改为 `--no-map`，检查服务时只要求 `planner grounder`。如果使用独立服务，可以分别指定 `--planner-url`、`--planner-model`、`--grounder-url` 和 `--segmenter-perceive-url`。

### 记录结果

以 [LIBERO 结果文件](../robots/libero/result.py)写入的 `result.json` 为准。只有 `valid=true` 且 `environment_success=true` 才计为成功。单独报告无效回合及原因，记录成功数、有效回合数和计划回合数。模型调用 `finish` 只表示请求结束。

每轮保存代码和权重版本、服务配置、任务与种子、重置协议、GPU 型号、峰值显存、耗时和代码单元数。失败时结合 `stateless/report.json`、`code_policy/` 和 `env_server.log` 区分定位错误、抓取失败、预算耗尽和服务异常。

参考资料：[论文与附录](https://arxiv.org/html/2612.18627v1) · [RPent 项目页](https://rpent.readthedocs.io/en/latest/rst_source/resources/lento.html) · [RUAInfer](https://github.com/RLinf/RUAInfer) · [仓库内的 Lento 工作流](../.agents/skills/lento/SKILL.md)
