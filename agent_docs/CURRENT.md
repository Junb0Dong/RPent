# Lento 研究进度与笔记索引

更新于 2026-12-17 · 分支 `dev/rpent-lento`

**当前先[逐轮复盘](6_lento_libero_review_20261217.md)，暂停第三阶段。** D 组[第二阶段](5_lento_libero_stage2_20261217.md)已完成。种子 0 覆盖全部 40 个任务，32/40 成功（80.00%），无无效或缺失回合。比论文表 1 低 4.87 个百分点。留出种子、重复次数和聚合方式仍待核实。保留[首批](4_lento_libero_stage1_20261216.md)有效失败，未混入旧入口。暂缓 B 组和方法改进。

[项目首页](../README.zh-CN.md) · [实验指南](../experiments/README.zh-CN.md) · [百舸部署](../deploy/README.zh-CN.md) · [协作规则](../AGENTS.md)

## 接手时先核对

- 两批仿真基于 RPent `89490c7` 和 RUAInfer `243f48a`。运行时工作区改动尚未提交，复核时以各批次的 `provenance/` 和配置快照为准。下表中的 `outputs/` 路径仅在原工作区可用。
- 真机测试准备从[机器人指南](../docs/source-zh/rst_source/real_world_robots/index.rst)开始。当前实验配置只覆盖 LIBERO，尚无真机测试结果。
- 两套 Python 3.11 环境和资源链接已就绪。仿真用 `.venv-sim`，推理用 `.venv-infer`。从仓库根目录核对资源和首批任务。以下命令只做离线预览。

```bash
bash deploy/runtime/check.sh
.venv-sim/bin/python experiments/lento/batch.py --dry-run \
  --config experiments/lento/configs/baseline.yaml \
  --suite experiments/lento/configs/suites/libero.yaml --shard 1/30
```

## 已验证的范围

| 项目 | 结论 | 本地证据 |
|---|---|---|
| 原入口，百舸双卡 PRO 6K | D 组有 1 次环境原生成功，耗时 73.952 秒。其余 3 次启动中，1 次无效、2 次缺少结果。 | `outputs/legacy/runs/D-20261215-135752-CZzL0v/episode/result.json` 和同目录录像，汇总见 `outputs/summaries/lento-gdq_1i72/summary.json` |
| 新入口，离线预览 | D/B 的实验参数和推理配置与原脚本一致。百舸资源与成功作业回执一致。 | [工作区重构记录](1_lento_workspace_20261216.md) |
| 新入口，CPU 仿真 | 沙箱、重置和深度反投影通过。两路 512×512 RGB 图像和主相机深度与原样本逐元素一致。 | `outputs/logs/cpu-u7cr968t/` 和 `outputs/logs/cpu-check.4GzpdT` |
| 重构回归测试 | 新增 10 个测试通过。CPU 套件中 3,683 个通过、8 个跳过，另有两个文档测试文件因缺少 `docutils` 未纳入。 | `outputs/logs/cpu-unit.KdPfaj` |
| D 组批量预览 | 4、40、120 回合的默认部署预览通过。增量计划共 120 个互不重复的组合。56 项定向 CPU 测试通过。 | [预览命令、签名和适用范围](3_lento_libero_baseline_20261216.md) |
| D 组首批，百舸双卡 PRO 6K | `1/30` 作业结束，平台运行 19 分 51 秒。Spatial、Goal、Long 成功，Object 有效失败。推理服务跨 4 回合复用。 | `outputs/experiments/lento/20261216-122013_lento_baseline_ckpigg5n/` 和 `outputs/summaries/lento-aj0_cfqm/` |
| D 组第二阶段，双卡 PRO 6K | 新增 29/36 成功（80.56%），平台运行 2 小时 3 分 12 秒，约 4.107 GPU·小时。两次上下文超限均压缩历史后恢复。服务跨 36 回合复用，退出告警见[笔记](5_lento_libero_stage2_20261217.md)。 | `outputs/experiments/lento/20261217-041337_lento_baseline_n_ys4ym_/` 和 `outputs/summaries/lento-mu_5dkey/` |
| 种子 0 累计结果 | Spatial 10/10，Object 9/10，Goal 8/10，Long 5/10。8 次失败都用完 60 轮。895 轮共输入 29,180,564 Token，输出 72,527 Token。 | `outputs/summaries/lento-qmscus8g/` 中的 `index.html`、`metrics.csv`、`metrics.json` 和 `failures.jpg` |

## 当前复盘与后续计划

先打开 `outputs/summaries/lento-qmscus8g/index.html`，结合 895 个 Python cell、336 次定位和动作回执分析选物、定位、运动与纠错。原始腕部图未留存，97 次显示 CPU 重建参考图，另 49 次仅提供坐标网格及可用投影。查看[图像来源和阈值](6_lento_libero_review_20261217.md)。以下第三阶段计划暂缓，未提交。

1. **第三阶段累计 120 回合。** 保留全部 40 份有效结果，按完整矩阵 `2/3`、`3/3` 各补 40 回合，种子分别为 1、2。预计每批约 2 小时 17 分钟，建议双卡每批限时 4 小时。执行前另行预览并取得授权。继续跟踪上下文压缩、缓存清理接口和服务退出告警。
2. **比较论文表 1。** 按任务集和种子汇总有效成功率、无效和缺失数、耗时、轮数、Token 和失败原因。当前语义地图使用固定词表，与附录 13.1.3 有差异。不能用这批单种子结果确认论文复现程度或推断词表的影响。

<details>
<summary>此前的 D/B 配对计划（已暂缓，保留供后续查阅）</summary>

1. **先验证新入口。** 依次运行 [D 基线](../experiments/lento/configs/baseline.yaml)和 [B 消融](../experiments/lento/configs/no_map.yaml)。固定标准 LIBERO 的 `libero_object`、任务 0、种子 0。两组都要有 `planner` 和 `grounder`，只有 D 启动 `segmenter`。
2. **核对执行和结果。** 在 `outputs/experiments/lento/` 下核对配置、版本、实际定位调用、`services/molmo.log`、录像和 `result.json`。分别记录回合是否有效、环境是否成功。有效但失败的回合也要保留。
3. **再决定批量规模。** 按启动耗时和单回合耗时估算分片，默认作业限时 1 小时。两组使用相同分片，先看配对成功率差和失败类型，再选择改进方向。[本地矩阵](../experiments/lento/configs/suites/libero.yaml)每组 120 回合，种子 0、1、2 与论文留出种子的对应关系仍需核实。

</details>

## 历史笔记

| 日期 | 笔记 | 查阅内容 |
|---|---|---|
| 2026-12-15 | [0 · Lento 1.0 仿真复现](0_lento_simulation_20261215.md) | 论文解读、感知模型分工、A–E 组设计及当时的硬件假设 |
| 2026-12-16 | [1 · Lento 仿真工作区重构](1_lento_workspace_20261216.md) | 资源复用、双卡兼容条件、配置写回问题、离线验证和评测口径 |
| 2026-12-16 | [2 · Lento 的推理闭环与五个原子动作](2_lento_primitives_20261216.md) | 汤罐回合的 10 轮决策、模型输入与执行反馈、动作未到位仍判成功的原因、耗时与录像核对方法 |
| 2026-12-16 | [3 · 标准 LIBERO 的 D 组复现方案](3_lento_libero_baseline_20261216.md) | 留出种子、成功率分母、语义词表差异、分片去重、双卡时限和验收依据 |
| 2026-12-16 | [4 · 标准 LIBERO 首批 4 回合](4_lento_libero_stage1_20261216.md) | 新入口双卡作业、运行快照和逐回合证据 |
| 2026-12-17 | [5 · 标准 LIBERO 第二阶段](5_lento_libero_stage2_20261217.md) | D 组新增 36 回合、累计 40 个任务的证据和统计 |
| 2026-12-17 | [6 · 逐轮检查 Python、Molmo2 定位和动作反馈](6_lento_libero_review_20261217.md) | 代码时间线、像素标注、XYZ 对照、[何时单独调用 `ground`](6_lento_libero_review_20261217.md#什么时候需要单独调用-ground)、CPU 回放偏差和纠错样例 |
