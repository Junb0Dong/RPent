# Lento Simulation Research with RPent

[简体中文](README.zh-CN.md) · [Research notes](agent_docs/CURRENT.md) · [Experiment guide](experiments/README.md) · [Baige deployment](deploy/README.md)

This branch uses [RPent](https://github.com/RLinf/RPent) and the released [Lento-1.0 weights](https://huggingface.co/RLinf/Lento-1.0) to study how a semantic map affects task success on standard LIBERO.

**For hardware tests, start with the [setup and calibration guide for your robot](https://rpent.readthedocs.io/en/latest/rst_source/real_world_robots/index.html).** The commands and results below cover LIBERO simulation only. We have yet to validate this setup on a physical robot.

| Experiment | Semantic map | Models |
|---|---|---|
| [D · Baseline](experiments/lento/configs/baseline.yaml) | Enabled | Lento, Molmo2, FastSAM-x and SigLIP2 |
| [B · Ablation](experiments/lento/configs/no_map.yaml) | Disabled | Lento and Molmo2 |

Both variants inherit the [same base configuration](experiments/lento/configs/base.yaml). They use on-demand Molmo2 grounding, the same reset protocol, synchronous observations and equal execution budgets. B also skips the segmentation service. Account for that difference when comparing GPU memory or latency.

## Research Progress

**The D baseline succeeded on 32 of 40 tasks (80%) with seed 0.** The [first four episodes](agent_docs/4_lento_libero_stage1_20261216.md) and [remaining 36](agent_docs/5_lento_libero_stage2_20261217.md) ran on two Baige PRO 6K GPUs with a BF16 planner. All 40 planned episodes were valid, with zero invalid or missing results. All eight failures reached the 60-turn limit. See the [turn-by-turn analysis](agent_docs/6_lento_libero_review_20261217.md).

| Suite | Spatial | Object | Goal | Long |
|---|---:|---:|---:|---:|
| Successes / valid episodes | 10/10 | 9/10 | 8/10 | 5/10 |

[Table 1 of the paper](https://arxiv.org/html/2612.18627v1) reports **84.87%** success across the same four suites, with ten tasks per suite and three held-out seeds per task. The local seeds 0, 1 and 2 remain unverified against that split. With one baseline seed and no paired B results, we cannot yet estimate the effect of the map.

## How an Episode Runs

```mermaid
flowchart LR
    E["LIBERO · GPU 1"] -->|Camera views and state| P["Lento-1.0 · GPU 0"]
    E -->|D only| M["FastSAM-x + SigLIP2 · GPU 1"]
    M -->|Semantic map| P
    P -->|Python code| R["RPent sandbox and robot tools"]
    R <-->|On-demand grounding| G["Molmo2 · GPU 1"]
    R -->|Actions| E
    R -->|Execution feedback| P
```

[RUAInfer](https://github.com/RLinf/RUAInfer) serves the models. In D, FastSAM-x proposes regions and SigLIP2 matches them to object names. Depth places the regions on the map. Both variants can call `ground`. Molmo2 selects a pixel, then the robot interface uses camera calibration and depth to locate it in 3D. LIBERO evaluates the resulting environment state.

## Quick Start

Run these commands from the repository root on a Linux host with the resources mounted. They reuse the Python 3.11 simulation and inference environments for offline checks and previews. For a fresh checkout, first check the [workspace prerequisites](deploy/README.md).

```bash
bash deploy/runtime/check.sh
.venv-sim/bin/python experiments/lento/run.py --config experiments/lento/configs/baseline.yaml --dry-run
.venv-sim/bin/python experiments/lento/run.py --config experiments/lento/configs/no_map.yaml --dry-run
```

Inspect `roles` and `commands` in the JSON output. The default case is `libero_object`, task 0, seed 0. Both variants need `planner` and `grounder`. Only D needs `segmenter`.

The [batch matrix](experiments/lento/configs/suites/libero.yaml) covers 120 episodes per variant. Preview the ten cases in the first D shard. To preview the paired B cases, switch to `no_map.yaml` and keep the same shard.

```bash
.venv-sim/bin/python experiments/lento/batch.py --dry-run \
  --config experiments/lento/configs/baseline.yaml \
  --suite experiments/lento/configs/suites/libero.yaml --shard 1/12
```

To inspect the image and resource request, follow the [Baige guide](deploy/README.md) to configure the local `job.env` and preview with `submit.sh check`. The `submit.sh submit` action requests GPUs. The one-hour default limit includes service startup. Choose a shard size that fits this budget.

## Read and Compare Results

Once the workspace launcher has saved runs, summarize them with the command below. To review historical runs, change the input to `outputs/legacy/runs`.

```bash
.venv-sim/bin/python experiments/lento/summarize.py --input outputs/experiments/lento
```

- Each run under `outputs/experiments/lento/` records configuration snapshots, revisions, `manifest.json` and service logs. Find `result.json` and `episode.mp4` under `episodes/<suite>/task_*/seed_*/`.
- Count success only if `valid=true` and `environment_success=true`. A planner's `finish` request or a clean process exit cannot establish native success. Report successes over valid episodes and list invalid and missing results separately.
- Under `outputs/summaries/`, `episodes.csv` lists individual episodes and `summary.json` gives aggregate results. D − B uses cases with exactly one valid result per variant for the same suite, task, seed and experiment settings apart from the map. Verify configurations and model and code revisions before interpreting differences. See [how to split and resume a batch](experiments/README.md).

## Workspace Guide

| Location | Purpose |
|---|---|
| [experiments/lento/](experiments/lento/) | Define variants and task matrices, preview runs, execute batches and summarize results |
| [deploy/](deploy/) | Configure queues, images, inference services and runtime environments |
| [rpent/](rpent/), [robots/libero/](robots/libero/), [components/](components/) | Planning and execution, LIBERO integration, simulation and perception |
| `checkpoints/`, `datasets/`, `.cache/`, `.venv-sim/`, `.venv-infer/` | Local weights, simulation assets, caches and environments excluded from Git |
| [Research notes](agent_docs/CURRENT.md), [AGENTS.md](AGENTS.md) | Research status, evidence and collaboration rules in Chinese |
| [Framework docs](docs/source-en/), [testing](docs/source-en/rst_source/development/testing.rst), [contributing](CONTRIBUTING.md) | Develop and verify RPent extensions |

## Upstream Projects, License and Citations

This workspace builds on the RPent authors' framework under the [Apache-2.0 license](LICENSE). The publishers of model weights and datasets set their own terms. See [upstream RPent](https://github.com/RLinf/RPent), the [official documentation](https://rpent.readthedocs.io/en/latest/) and the [upstream leaderboard](docs/source-en/rst_source/leaderboard/index.rst) for the full feature matrix, general installation and results for other methods.

Thanks to the teams behind [RLinf](https://github.com/RLinf/RLinf), RUAInfer, LIBERO, RoboCasa, robosuite, MuJoCo, OpenPI, pydantic-ai, the Claude Agent SDK and the OpenAI Codex SDK. If you use these methods, cite the corresponding papers on [Lento 1.0 and Min ARI](https://arxiv.org/abs/2612.18627), [RPent and Harness VLA](https://arxiv.org/abs/2607.08448) and [PyRUA-Lean](https://arxiv.org/abs/2610.01939).

<details>
<summary>Show BibTeX entries</summary>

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
