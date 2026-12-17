# 基于 RPent 的 Lento 仿真研究

[English](README.md) · [研究进度与笔记](agent_docs/CURRENT.md) · [实验指南](experiments/README.zh-CN.md) · [百舸部署](deploy/README.zh-CN.md)

本分支基于 [RPent](https://github.com/RLinf/RPent) 和发布的 [Lento-1.0 权重](https://huggingface.co/RLinf/Lento-1.0)，在标准 LIBERO 中研究语义地图对任务成功率的影响。

**准备真机测试时，请先查阅[对应机器人的安装与标定说明](https://rpent.readthedocs.io/zh-cn/latest/rst_source/real_world_robots/index.html)。** 下方命令和评测结果仅适用于 LIBERO 仿真，尚未在真机上验证。

| 实验 | 语义地图 | 推理服务 |
|---|---|---|
| [D · 基线](experiments/lento/configs/baseline.yaml) | 开启 | Lento、Molmo2、FastSAM-x 和 SigLIP2 |
| [B · 消融](experiments/lento/configs/no_map.yaml) | 关闭 | Lento 和 Molmo2 |

两组继承[同一份基础配置](experiments/lento/configs/base.yaml)，保留 Molmo2 按需定位，使用相同的重置协议、同步观测和执行预算。B 组同时省去了分割服务，比较显存占用和耗时要考虑这一变化。

## 研究进度

**D 组在种子 0 上完成了 40 个任务，成功 32 次（80%）。** [首批 4 回合](agent_docs/4_lento_libero_stage1_20261216.md)和[第二批 36 回合](agent_docs/5_lento_libero_stage2_20261217.md)均使用百舸双卡 PRO 6K 和 BF16 规划器。计划 40 回合，有效 40，无效 0，缺失 0。8 次失败均耗尽 60 轮预算。详见[逐轮复盘](agent_docs/6_lento_libero_review_20261217.md)。

| 任务集 | Spatial | Object | Goal | Long |
|---|---:|---:|---:|---:|
| 成功数 / 有效回合数 | 10/10 | 9/10 | 8/10 | 5/10 |

[论文表 1](https://arxiv.org/html/2612.18627v1) 报告的成功率为 **84.87%**，覆盖同样的 4 个任务集，每集 10 个任务，每个任务使用 3 个留出种子。尚未确认本地种子 0、1、2 是否与论文一致。当前只有单种子基线，缺少 B 组配对结果，暂时无法估计语义地图带来的收益。

## 一次仿真如何运行

```mermaid
flowchart LR
    E["LIBERO · GPU 1"] -->|相机观测和状态| P["Lento-1.0 · GPU 0"]
    E -->|仅 D 组| M["FastSAM-x + SigLIP2 · GPU 1"]
    M -->|语义地图| P
    P -->|Python 代码| R["RPent 沙箱与机器人工具"]
    R <-->|按需定位| G["Molmo2 · GPU 1"]
    R -->|动作| E
    R -->|执行反馈| P
```

[RUAInfer](https://github.com/RLinf/RUAInfer) 提供推理服务。D 组用 FastSAM-x 提出候选区域，SigLIP2 匹配物体名称，再结合深度生成地图。两组都可调用 `ground`，由 Molmo2 选取像素，再用相机标定和深度求出三维位置。LIBERO 根据执行后的环境状态判断任务是否成功。

## 快速开始

在已挂载资源的 Linux 工作区，从仓库根目录执行。以下命令复用已有的 Python 3.11 仿真和推理环境，只做本地检查和预览。首次使用请先核对[环境与资源](deploy/README.zh-CN.md)。

```bash
bash deploy/runtime/check.sh
.venv-sim/bin/python experiments/lento/run.py --config experiments/lento/configs/baseline.yaml --dry-run
.venv-sim/bin/python experiments/lento/run.py --config experiments/lento/configs/no_map.yaml --dry-run
```

在输出的 JSON 中核对 `roles` 和 `commands`。默认场景为 `libero_object`、任务 0、种子 0。两组都需要 `planner` 和 `grounder`，只有 D 组需要 `segmenter`。

[批量配置](experiments/lento/configs/suites/libero.yaml) 每组共 120 回合。下面预览 D 组第 1 个分片的 10 个回合。将配置换成 `no_map.yaml`，保留相同分片，即可预览 B 组对应的任务。

```bash
.venv-sim/bin/python experiments/lento/batch.py --dry-run \
  --config experiments/lento/configs/baseline.yaml \
  --suite experiments/lento/configs/suites/libero.yaml --shard 1/12
```

要核对镜像和资源申请，按[百舸部署说明](deploy/README.zh-CN.md)配置本地 `job.env`，使用 `submit.sh check` 离线预览。`submit.sh submit` 会申请 GPU。默认时限为 1 小时，服务启动也计入时限。请据此安排每个分片的回合数。

## 查看和比较结果

新作业生成运行记录后，执行以下命令。汇总历史记录时，把输入换成 `outputs/legacy/runs`。

```bash
.venv-sim/bin/python experiments/lento/summarize.py --input outputs/experiments/lento
```

- 每次运行在 `outputs/experiments/lento/` 下保存配置快照、版本、`manifest.json` 和服务日志。进入 `episodes/<suite>/task_*/seed_*/` 查看 `result.json` 和 `episode.mp4`。
- 只有 `valid=true` 且 `environment_success=true` 才计为成功。规划器调用 `finish` 或进程正常退出都不足以判定成功。成功率以有效回合为分母，另列无效和缺失记录。
- `outputs/summaries/` 下的 `episodes.csv` 和 `summary.json` 分别记录逐回合结果和汇总。计算 D − B 时，按任务集、任务编号、种子及地图开关以外的实验设置配对，要求双方各有一次有效结果。解读差异前还要核对配置、模型和代码版本。详见[分片与续跑](experiments/README.zh-CN.md)。

## 工作区导航

| 位置 | 用途 |
|---|---|
| [experiments/lento/](experiments/lento/) | 定义实验和任务矩阵，预览、批量运行、统计结果 |
| [deploy/](deploy/) | 管理队列、镜像、推理服务和运行环境 |
| [rpent/](rpent/)、[robots/libero/](robots/libero/)、[components/](components/) | 规划与执行、LIBERO 接口、仿真与感知组件 |
| `checkpoints/`、`datasets/`、`.cache/`、`.venv-sim/`、`.venv-infer/` | 本地权重、仿真资源、缓存和两套运行环境，均由 Git 忽略 |
| [研究记录](agent_docs/CURRENT.md)、[AGENTS.md](AGENTS.md) | 查阅实验进度和依据，了解协作与资源使用规则 |
| [框架文档](docs/source-zh/)、[测试说明](docs/source-zh/rst_source/development/testing.rst)、[贡献指南](CONTRIBUTING_zh.md) | 开发和验证 RPent 扩展 |

## 上游项目、许可与引用

本工作区沿用 RPent 作者的框架与 [Apache-2.0 许可证](LICENSE)。模型和数据集各自的使用条款以发布方为准。完整功能矩阵、通用安装流程及其他方法的评测见 [RPent 上游项目](https://github.com/RLinf/RPent)、[官方文档](https://rpent.readthedocs.io/zh-cn/latest/)和[上游排行榜](docs/source-zh/rst_source/leaderboard/index.rst)。

感谢 [RLinf](https://github.com/RLinf/RLinf)、RUAInfer、LIBERO、RoboCasa、robosuite、MuJoCo、OpenPI、pydantic-ai、Claude Agent SDK 和 OpenAI Codex SDK 的开发者。请按所用方法引用 [Lento 1.0 与 Min ARI](https://arxiv.org/abs/2612.18627)、[RPent 与 Harness VLA](https://arxiv.org/abs/2607.08448) 和 [PyRUA-Lean](https://arxiv.org/abs/2610.01939)。

<details>
<summary>展开 BibTeX 引用</summary>

```bibtex
@article{zhang2026lento,
  title={Lento 1.0: Unlocking Real-time Generalist Robot-Use Agents via Minimal-Complete Interfaces},
  author={Zhang, Yixian and Nie, Yi and Li, Zuojun and Zhang, Huanming and Wei, Jing and Hu, Zhipeng and Li, Wenbo and Zhou, Jiakai and Cheng, Ke and Fu, Xu and Chen, Zhijun and Zhu, Chunyang and Xu, Xin and Rao, Jiaji and Luo, Xi and Ke, Lei and Tang, Wenhao and Gu, Qiuyi and Chen, Xu and Ao, Rui and Li, Kangyu and Huang, Minhang and Chen, Chao and Miao, Yuzhuo and Zhang, Jialin and Wu, Baodong and Zhang, Quanlu and Li, Boxun and Ding, Wenbo and Wang, Yu and Gao, Feng and Yu, Chao},
  journal={arXiv preprint arXiv:2612.18627},
  year={2026},
  url={https://arxiv.org/abs/2612.18627}
}
```

```bibtex
@article{zhang2026harnessvla,
  title={Harness VLA: Steering Frozen VLAs into Reliable Manipulation Primitives via Memory-Guided Agents},
  author={Zhang, Yixian and Zhang, Huanming and Gao, Feng and Li, Xiao and Liu, Zhihao and Zhu, Chunyang and Qiu, Jiaxing and Yan, Yuchen and Liu, Jiyuan and Tang, Wenhao and Fang, Zhengru and Nie, Yi and Wei, Changxu and Wang, Yu and Ding, Wenbo and Yu, Chao},
  journal={arXiv preprint arXiv:2607.08448},
  year={2026},
  url={https://arxiv.org/abs/2607.08448}
}
```

```bibtex
@misc{si2026fewertokensbetteraction,
  title={{Fewer Tokens, Better Action: GPT-6 Astra Robot Agents with 14\% Higher Success Rate but 65\% Fewer Tokens}},
  author={Ruiyang Si and Jianxin Bi and Shunyu Yang and Rui Ni and Wenbo Huang and
          Qiang Wang and Shulong Jiang and Yintianrun Zhang and Feixiang Ruan and
          Kewei Zhang and Duomin Wang and Xiuyu Li and Haiwen Feng and Zhen Dong and
          Daquan Zhou},
  year={2026},
  eprint={2610.01939},
  archivePrefix={arXiv},
  primaryClass={cs.CV},
  url={https://arxiv.org/abs/2610.01939}
}
```

</details>
