# Lento 研究进度与笔记索引

更新于 2026-12-23 · 分支 `dev/rpent-lento`

目前有两条线：LIBERO 仿真复现暂停在复盘阶段；DOS-W1 真机部署可以按任务一键运行，腕部相机定位还没经过真实推理。百舸目前没有推理作业，再跑需要重新提交双卡会话。

[项目首页](../README.zh-CN.md) · [实验指南](../experiments/README.zh-CN.md) · [百舸部署](../deploy/README.zh-CN.md) · [协作规则](../AGENTS.md)

## DOS-W1 真机部署

[现状与结果](7_dosw1_deployment_20261218.md) · [重构设计](8_dosw1_redesign_20261218.md)。现场操作说明和标定汇总不在仓库内，位于开发机 `/dongjunbo01/dosw1_lento/` 下的 `rollout/USAGE.zh-CN.md` 和 `dosw1-real-config.zh-CN.md`。

**12 月 23 日：RPent 侧代码已提交。** 删除了只服务于关节伺服试动的回放和回执代码（备份在开发机 `/dongjunbo01/dosw1_lento/archive/rpent-dosw1-20261223/`）。线上部署导入的 `Snapshot` 和 `DosW1Toolkit(episode=True)` 未改动。`submit.sh status` 已兼容 aihc 新版本在输出前打印的升级提示。

**12 月 21 日：真机包已同步，Lento 可以自选定位相机，任务由 `--task` 给定。** 在真机终端运行 `./rollout.sh --task "..."`：先归位，然后每轮拍照、请求 Lento，把动作原样交给 SDK，最多 50 轮。现场不做安全检查。
- **定位**：`ground` 的查询由模型自写，相机可选头部或右腕。
- **腕部相机几何**：按标定文档，用 `play_g2.urdf` 对拍照时的关节角做正运动学，再乘以 `image3` 手眼外参。
- **离线测试**：RPent dosw1 与注册契约 69 项、云端 19 项（12 月 23 日），真机 61 项（12 月 21 日），均通过。
- **尚未验证**：新提示词和腕部定位还没有经过真实推理。

**12 月 18 日真机结果（旧提示词，任务为抓红块）。** 有效运行的回合中，模型 10 次报告成功。按结束前的开度看，5 次约 26 mm，像是夹到了方块；5 次合到约 0，是空抓。另有 1 次闭爪后中断，4 次运行没有进入正常回合。现场没有记录物理结果。头部定位偏约 1.5 cm 就会抓空，这是加入腕部定位的原因。

**下一步：**
1. 开新的推理会话，先拿归档帧发一次只读请求，确认模型会自己写 query、也会用 `wrist` 定位。
2. 真机运行时，在现场逐回合记录是否真正夹起。
3. 决定是否按设计稿重构，把安全检查放回真机侧服务。

## LIBERO 仿真复现

**当前先[逐轮复盘](6_lento_libero_review_20261217.md)，暂停第三阶段。** D 组[第二阶段](5_lento_libero_stage2_20261217.md)已完成。种子 0 覆盖全部 40 个任务，32/40 成功（80.00%），无无效或缺失回合。比论文表 1 低 4.87 个百分点。留出种子、重复次数和聚合方式仍待核实。保留[首批](4_lento_libero_stage1_20261216.md)有效失败，未混入旧入口。暂缓 B 组和方法改进。

## 接手时先核对

- 两批仿真基于 RPent `89490c7` 和 RUAInfer `243f48a`。运行时工作区改动尚未提交，复核时以各批次的 `provenance/` 和配置快照为准。下表中的 `outputs/` 路径仅在原工作区可用。
- 真机测试准备从[机器人指南](../docs/source-zh/rst_source/real_world_robots/index.rst)开始。当前仓库实验 YAML 只覆盖 LIBERO，DOS-W1 真机记录单独保存。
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
| 2026-12-18 | [7 · DOS-W1 右臂真机部署](7_dosw1_deployment_20261218.md) | 现行方案、Lento 工具、坐标与标定、SDK 和硬件结论、真机运行结果、验证与回滚、已放弃的路线。合并了原笔记 7–13 和 15，原文备份在开发机 `/dongjunbo01/dosw1_lento/archive/agent_docs-20261221/` |
| 2026-12-18 | [8 · DOS-W1 真机部署重构设计](8_dosw1_redesign_20261218.md) | 待实施的方案：真机侧服务集中做安全检查，标准 `rpent --robot dosw1` 会话，RPC 接口、工具签名、迁移和验收顺序 |
