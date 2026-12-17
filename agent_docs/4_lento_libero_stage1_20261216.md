# 标准 LIBERO 首批 4 回合

2026-12-16 · D 组 · 新入口 · 仅第一阶段获授权 · 下文时间均为 UTC

**计划 4 回合，有效 4，成功 3，失败 1，无效 0，缺失 0。** 按[分批计划](3_lento_libero_baseline_20261216.md)，在 Spatial、Object、Goal、Long 各评测任务 0、种子 0。首批成功率为 3/4（75%），只验证了这四个场景，尚不能判断发布版本能否接近论文的 84.87%。旧入口记录单独保留。

| 任务集 | LIBERO 判定 | 回合秒数 | 决策轮数 | 原语调用 | 输入 Token | 输出 Token | 录像帧数 |
|---|---|---:|---:|---:|---:|---:|---:|
| Spatial | 成功 | 72.570 | 9 | 11 | 187,439 | 645 | 397 |
| Object | 失败，耗尽预算 | 499.071 | 60 | 70 | 2,536,073 | 4,220 | 4,489 |
| Goal | 成功 | 121.414 | 16 | 16 | 377,175 | 1,084 | 1,106 |
| Long（libero_10） | 成功 | 113.956 | 15 | 18 | 365,878 | 1,054 | 919 |
| 合计 | 3/4 | 807.011 | 100 | 115 | 3,466,565 | 7,003 | 6,911 |

原生判定取各回合的 `result.json`。轮数和 Token 来自 `stateless/report.json`，与逐轮文件核对一致。规划器的累计输入含每次请求重复提交的历史。回合平均耗时 201.753 秒，中位数 117.685 秒，均未计入作业启动时间。四次仿真进程返回码都是 0。

## 运行记录

- 重新运行 `bash deploy/runtime/check.sh`、`batch.py --dry-run` 和 `bash deploy/baige/submit.sh check`，范围均为 `baseline.yaml`、`suites/libero.yaml`、`--shard 1/30`。提交前 `submit.sh status` 未发现活动的 Lento 作业。
- 12:19:50，百舸创建首批作业。单机双卡，每次作业限时 1 小时，关闭自动重试。12:20:13，生成运行目录 `outputs/experiments/lento/20261216-122013_lento_baseline_ckpigg5n/`。运行清单、三个配置快照与预览签名 `065db2f88027` 一致。
- 两张 NVIDIA RPBZZZ6 各 97,887 MiB，驱动 580.159.04，计算能力 12.0。MuJoCo EGL 及两卡的 FlashAttention 2 BF16 检查通过。GPU 0 承载规划器，GPU 1 承载定位、分割和仿真。
- RPent `89490c7`，RUAInfer `243f48a`，模型版本见运行目录中的 `metadata.json`。相对 HEAD，`rpent/`、`robots/` 和 `components/` 无代码差异。部署和实验入口仍未提交。`provenance/` 保存 23 份脚本及 YAML 的本地归档、校验和及预览命令，排除了私有资源设置。
- 12:25:20，RUAInfer 就绪。`job.log` 中三个角色均为 `[OK]`。12:25:24，首个仿真进程启动。Lento 和 Molmo2 加载模型分别耗时 61.84 秒、46.83 秒，占用 51.01 GiB、16.15 GiB。这些数值仅反映模型加载阶段。规划器日志显示默认采样参数为 `temperature=1.0`、`top_k=20`、`top_p=0.95`。
- 12:39:40，最后一份结果写完。12:40:01，平台状态为 `Succeeded`。从创建到结束共 20 分 11 秒，平台记录的运行时长为 1,191 秒，按两张卡折算约 0.662 GPU·小时。仅提交一次，未重试。

## 服务与证据核对

- 三项服务跨四个回合复用，未观察到重启或显存不足。100 次规划请求均返回 HTTP 200，未记录瞬时重试。100 轮都有两张 512 × 512 图像和状态为 `current` 的地图。逐次工具回执中 37 次 Molmo2 定位均返回测量值，累计 11.67 秒。106 次动作后地图刷新累计 28.19 秒，两项均包含在代码执行耗时中。
- 四份录像均完整解码，帧数与每个回合的控制步数一致。三个成功回合也都出现过 `execution_failed`。Spatial 和 Goal 的最后一次动作在环境判成功后提前停止，Long 在第 5 轮出现动作失败后继续完成了双罐入篮。
- Object 的最高单轮输入为 64,775 Token，接近规划器的 65,536 上下文上限。本次未见超长请求报错。逐轮回报的缓存输入为 0，但 vLLM 日志显示前缀缓存命中率非零，不能从回报推断未使用缓存。
- `services/lento.log` 记录了 4 次 `POST /v1/ruainfer/evict` 返回 404。[RPent 的实现](../rpent/inference/discovery.py#L523)会停用当前上下文的该项可选请求。退出时 `job.log` 记录 `http_shutdown_ok=true`，状态目录已空。vLLM 同时报告强制结束一个规划器 EngineCore，Lento 和 Molmo2 各有 1 条信号量清理告警。告警出现在结果写完后，后续批次仍需观察退出过程。

## Object 为何耗尽 60 个代码单元

**首轮把番茄酱当成了字母汤。** `episodes/libero_object/task_00/seed_000/stateless/turn_0001.json` 里，模型要求定位前方红绿罐，明确排除了左边蓝罐。Molmo2 返回像素 `[276, 321]`。对照 LIBERO 的 `stable_hope_objects/` 贴图和录像，前方红绿罐为番茄酱，左后方蓝罐才是字母汤。

按录像第一帧编号为 1，约在第 210 帧，机器人已提起红绿罐。第 350 帧可见它落在篮子前方。后续多轮仍在调整这个罐子，第 59 轮仍向 Molmo2 查询篮内罐头。直到第 4,489 帧，目标蓝罐仍在牛奶盒后方。20 次定位都返回了测量结果，`found=true` 只能说明返回了候选点。最终 `valid=true`、`environment_success=false`、`termination_reason=cell_budget`，保留为有效失败。

[旧入口的同场景成功样本](2_lento_primitives_20261216.md)首轮指定后方蓝罐，得到 `[129, 226]`。两次系统提示完全相同，去掉每次生成的观测、回合和引用标识后，首轮请求文本及地图一致。两次均有 46 个地图区域，其中 15 个为 `unknown`。目前能确定的是模型首轮选择不同。无法从这两个样本区分采样、服务状态或固定词表的影响。

## 汇总和第二阶段预算

本次仅对上面的运行目录调用汇总脚本，避免混入历史结果。

```bash
.venv-sim/bin/python experiments/lento/summarize.py \
  --input outputs/experiments/lento/20261216-122013_lento_baseline_ckpigg5n
```

`outputs/summaries/lento-aj0_cfqm/` 下的 `episodes.csv` 和 `summary.json` 来自汇总脚本。另存 `metrics.csv`、`metrics.json` 和录像抽帧图 `frames.png`。抽帧图按控制步等间隔取样，水平翻转至模型视角，原始录像保持不变。

首个 RPent 进程开始到最后一份结果写完约 858 秒，含回合间开销平均每回合约 214.5 秒。用这个均值外推 36 回合，加上约 6 分钟准备和退出时间，约需 2 小时 15 分钟。另留 25% 余量后约 2 小时 48 分钟。**建议第二阶段双卡限时 3 小时**，只补任务 1–9、种子 0。首批仅 4 回合，若多次触及 60 个代码单元上限，可能超时。第二阶段尚未提交。
