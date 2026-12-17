# 标准 LIBERO 的 D 组复现方案

2026-12-16 · RPent `89490c7` 加未提交的实验和部署入口 · RUAInfer `243f48a` · 仅离线核对

目标是用[发布权重](https://huggingface.co/RLinf/Lento-1.0/tree/47e7a4fd104a298165e3ac110b15200707e5e108)评估标准 LIBERO 的成功率与[论文表 1](https://arxiv.org/html/2612.18627v1#S3.T1)相差多少。只做 D 组，暂缓 B 组和方法改进。新入口尚无 GPU 回合，双卡稳定性和成功率均未知。

## 论文中的三个种子和 84.87%

[表 11](https://arxiv.org/html/2612.18627v1#S11.T11)写明在验证集负对数似然最低的检查点上使用三个独立评测种子。[附录 12.1](https://arxiv.org/html/2612.18627v1#S12.SS1)要求采用 BF16、推理期间暂停物理仿真，覆盖 Spatial、Object、Goal、Long 各 10 个任务，测试回合与训练数据分离。未在论文 v1、发布模型卡或当前分支查到标准 LIBERO 的逐回合清单、种子编号、每个组合的重复次数及无效回合处理办法。

- **本地能确认的映射。** 逐任务读取标准 LIBERO 的初始状态文件，40 个任务各有 50 份，任务内前 3 份数据两两不同。[环境入口](../components/sim/libero/env_server.py#L139)取任务内索引 `seed % trials`，再加前面各任务的状态总数。本机每套内的重置编号为 `50 × task + seed % 50`。种子还影响场景重置。[lento](../robots/libero/robot_spec.py#L777) 映射到 [xr3_v3_reset_seed_v1](../components/sim/libero/reset_seed.py#L47)。本地 0、1、2 分别选中索引 0、1、2，无法据此证明与训练集分离。当前命令没有给规划模型单独传采样种子。
- **分母线索。** 若 120 回合全部有效且等权，101 次成功为 84.17%，102 次为 85.00%。[表 15](https://arxiv.org/html/2612.18627v1#S12.T15)又将 84.87% 分解为 10.77% 的无执行失败成功和 74.10% 的恢复成功。假设三项共用整数分母、四舍五入到两位小数，枚举可得最小相容分母为 390，分别对应 331、42、289 次。这个算术关系不能确定实际回合数，也不能据此把评测扩到 LIBERO-130。[附录 9](https://arxiv.org/html/2612.18627v1#S9)中的 LIBERO-130 是训练来源。
- **结论边界。** 先报告本地 40 任务 × 3 个初始状态的结果和距 84.87% 的百分点差。仍需官方评测清单、种子含义、重置及采样设置、重复与聚合规则才能判断协议是否完全一致。若后续确认的协议有变化，单列旧协议数据。

## 现有 D 组与论文的对应关系

| 项目 | 本地配置和证据 |
|---|---|
| 权重与服务 | [部署配置](../deploy/inference/pro6k.yaml)将 BF16 Lento-1.0（`47e7a4fd`）放在 GPU 0。GPU 1 运行 BF16 Molmo2-8B（`e28fa285`）、FastSAM-x（文件 SHA-256 前缀 `752cadc2`）、SigLIP2（`75de2d55`）和 MuJoCo EGL。本地检查核对大模型分片名称与大小，尚未在新入口加载模型。 |
| 解码 | 旧入口 `outputs/legacy/runs/D-20261215-135752-CZzL0v/services/lento.log` 显示 vLLM 从发布权重的 `generation_config.json` 加载默认值 `temperature=1.0`、`top_k=20`、`top_p=0.95`。新入口未显式覆盖这三项，首批需复查实际值。论文未给出标准 LIBERO 的具体解码参数。 |
| 观测和执行 | [基础配置](../experiments/lento/configs/base.yaml)使用同步观测、Molmo 语义定位、地图和五个原语，关闭思考、代码解释和异步 Observer。两路 512 × 512 图像。与[附录 10](https://arxiv.org/html/2612.18627v1#S10)相符的预算是每回合 60 个代码单元，每单元最多 32 次调用、600 秒。[本地仿真步数上限](../robots/libero/robot_spec.py#L325)为 10,000。 |
| 语义地图 | [附录 13.1.3](https://arxiv.org/html/2612.18627v1#S13.SS1.SSS3)从任务指令提取名词，与通用桌面词表合并，不读取仿真器物体清单。负提示包括机器人连杆、桌面、墙、柜子和印刷标签。 |
| 当前实现 | [RPent](../components/tools/lento/semantic_map.py#L77)传观测编号、图像和有效深度掩码。[RUAInfer](https://github.com/RLinf/RUAInfer/blob/243f48a79ceff3caa6114636d30c708df0eb1ba3/ruainfer/models/fast_perception.py#L83)在加载时编码[固定词表](https://github.com/RLinf/RUAInfer/blob/243f48a79ceff3caa6114636d30c708df0eb1ba3/ruainfer/models/perception_common.py#L25)。默认 12 个正类，另有拒识结果 `unknown`。桌子和柜子属于正类，负提示为机械臂、夹爪和空背景。 |

沿用发布实现的固定词表。首批 Object 和 Long 都要把物品放入篮子，词表缺少 `basket` 和 `alphabet soup`。[旧 Object 回合](2_lento_primitives_20261216.md)首轮地图 46 条区域中有 15 条 `unknown`，最终仍由环境判成功。Molmo2 可以另按自然语言定位。单个回合无法量化词表对成功率的影响。

## 分批计划与离线预览

按累计覆盖规划，首批也计入总样本，前提是实验协议和版本保持一致。每次作业复用一套服务，逐回合启动仿真。所有时限均待授权，关闭自动重试。

| 累计回合 | 新增范围 | 本次新增 | 双卡作业时限建议 | 预览签名前 12 位 |
|---:|---|---:|---|---|
| 4 | [完整矩阵](../experiments/lento/configs/suites/libero.yaml)的 `1/30`，四套任务各自的任务 0、种子 0 | 4 | 1 小时 | `065db2f88027` |
| 40 | 四套任务，任务 1–9，种子 0 | 36 | 3 小时 | `845874bcd36b` |
| 120 | 完整矩阵的 `2/3` 和 `3/3`，任务 0–9，分别用种子 1、2 | 40 + 40 | 两个作业，每个 4 小时 | `201ac6c68625`、`68950b755232` |

首批依次为黑碗放到盘子上、字母汤罐放入篮子、打开柜子中间的抽屉、将字母汤罐和番茄酱一起放入篮子。检查新入口能否连续处理不同场景，尤其是最后的长任务。

从根目录复查首批。百舸 `check` 的完整输出包含本地资源标识，分享时仅保留任务范围和资源数量。

```bash
bash deploy/runtime/check.sh
.venv-sim/bin/python experiments/lento/batch.py --dry-run \
  --config experiments/lento/configs/baseline.yaml \
  --suite experiments/lento/configs/suites/libero.yaml --shard 1/30
bash deploy/baige/submit.sh check --config experiments/lento/configs/baseline.yaml \
  --suite experiments/lento/configs/suites/libero.yaml --shard 1/30
```

- **已验证。** 两套 Python 3.11.14 环境的资源检查通过。默认部署下，`1/30`、`1/3` 和不分片的批次预览与百舸本地检查分别为 4、40、120 回合，角色均为 `planner`、`grounder`、`segmenter`，均为双卡、1 小时。未提交或查询作业。
- **增量预览。** 后两阶段仅通过内存管道将建议的矩阵和时限传给 `batch.py --dry-run`，未改 YAML。核对生成的命令后确认四批互不重叠，并集等于完整矩阵。`1/3` 包含首批，不能直接作为新增批次。[续跑](../experiments/lento/run.py#L86)要求原任务清单、配置和签名一致，换分片或时限不能直接续跑。后续须先准备仓库内的独立配置，再按实际时限执行百舸本地检查。
- **时限估算。** 旧入口唯一成功回合耗时 73.952 秒，未覆盖长任务和失败重试。按每作业预留 20 分钟启动、每回合假设 3 分钟、总和另留 25% 估算，4、36、40 回合约需 40、160、175 分钟。最后两个作业额外留出长尾时间。按表中时限全部用满合计 24 GPU·小时，首批上限为 2 GPU·小时。首批后依据实际启动、回合间开销和长任务耗时重算。

以下定向 CPU 回归通过 56 项。pytest 提示无法识别 `timeout` 配置项。测试使用本地替身，未启动 GPU 服务。

```bash
PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' PATH="$PWD/.cache/runtime/bin:$PATH" \
  .venv-sim/bin/python -m pytest -p no:cacheprovider tests/unit_tests/tooling/lento \
  tests/unit_tests/robots/libero/test_lento_reset_seed.py \
  tests/unit_tests/robots/libero/test_lento_semantic_map.py \
  tests/unit_tests/robots/libero/test_lento_wiring.py \
  tests/unit_tests/robots/libero/test_lento_step_horizon.py -q
```

## 首批如何验收

1. 在 `outputs/experiments/lento/` 核对三个配置快照、`metadata.json`、`manifest.json`、硬件和未提交差异。记录启动耗时、服务重启或显存异常、跨回合清理情况。检查 EGL、两张卡的 FlashAttention 2 BF16 和三项服务健康检查。
2. 逐回合核对任务、重置、首帧、地图更新和录像。将实际定位请求与 `services/molmo.log` 对照。关注长任务单次输入和输出是否逼近 65,536 的服务上下文限制，分开记录模型错误和环境任务失败。
3. 以[原生判定](../robots/libero/result.py#L91)为准。仅 `valid=true` 且 `environment_success=true` 计成功。首批目标是 4 份有效结果，保留所有有效失败。若有无效或缺失，先查原因，另获授权后再补跑。不可据首批成功率推断全套表现。
4. [现有汇总](../experiments/lento/summarize.py)按清单计数。仅合并本轮互不重叠的任务，按总体、任务集、种子列计划数、有效数、成功数、有效失败数、无效数、缺失数和成功数／有效数。另列各任务集成功率的等权均值和覆盖情况，避免缺失造成误读。
5. 另从 `stateless/report.json` 提取 `turns`、`cells`、`calls`、`requests` 及 `tokens.input/cached_input/output`。分开汇总规划器耗时、`result.json` 回合耗时和作业总时长。结合 `turn_*.json`、`code_policy/`、`env_server.log` 和录像区分定位、抓取、运动、预算及服务异常。中途出现 `execution_failed` 后仍成功的回合按成功保留。
