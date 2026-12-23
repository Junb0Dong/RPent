# RPent 研究工作区协作指南

本仓库基于 [RPent](https://github.com/RLinf/RPent) 复现 Lento，开展消融实验和方法改进。日常开发和实验都从仓库根目录开始。默认用中文与用户沟通，保留代码标识符和命令的原文。

## 默认工作方式

- **以复现 Lento 的自主决策和执行过程为目标。** 让 Lento 根据观测规划动作，通过项目接口执行并接收反馈。除非用户明确要求手动调试，不代替模型选动作、逐步遥控机械臂或改写模型的动作序列。
- **用户明确交代的任务直接做完。** 在指定范围内连续执行、排障、验证并汇报结果，不逐步请示，不把已要求执行的任务停在预览阶段。
- 默认按仿真或离线复现理解“执行动作”“抓取”“回放”等指令。仅在用户明确指定真机时使用现场设备。已明确要求的真机回合按既定流程连续运行，无需逐动作确认。

## 接手任务

1. 先看[项目首页](README.zh-CN.md)和[研究进度](agent_docs/CURRENT.md)，按需查阅其中的历史笔记。用 `git status --short --branch` 核对分支和已有改动，保留用户的未提交工作。
2. 实验相关任务先读[实验说明](experiments/README.zh-CN.md)和[部署说明](deploy/README.zh-CN.md)。回答 Lento 问题、推荐模型或命令、部署或评测前，先读 [Lento 技能](.agents/skills/lento/SKILL.md)。
3. 修改文件前读取下方对应的技能。用当前代码、配置和运行产物核实文档中的说法。若本文与实现不符，在同一改动中修正过时的说明。
4. 只讨论方案时不改文件。先用上下文、代码和配置消除歧义。仍有影响实验结论、资源预算或数据安全的关键问题时，一次问清，并继续推进不受影响的工作。

## 环境与资源

- 优先复用 `.venv-sim/`、`.venv-infer/`、`checkpoints/`、`datasets/` 和 `.cache/`。调用对应环境的可执行文件，避免混用仿真与推理依赖。离线检查从 `bash deploy/runtime/check.sh` 开始。
- 修改或清理资源前检查软链接、实际目标和使用方。缺少资源时先核对挂载和路径。未经明确授权，不重装环境、重复下载权重或数据、移动或删除共享资源。变更已验证环境前说明影响和恢复办法。
- 沿用 [运行环境脚本](deploy/runtime/env.sh) 的可写配置副本和 [GPU 启动脚本](deploy/runtime/gpu.sh) 的进程级兼容设置。避免把推理专用库导出到仿真进程或全局 shell。
- 队列 ID、镜像和 PFS 数据源参数只放本地 `deploy/baige/job.env`。账号凭据由平台客户端管理。权重、数据、环境、缓存、作业回执、录像和日志留在 Git 之外。分享输出前检查密钥和私有资源标识。

## 操作权限

| 操作 | 执行方式 |
|---|---|
| 读代码、常规开发、离线测试、CPU 仿真、实验预览 | 按任务需要自主执行。`--dry-run` 和 `bash deploy/baige/submit.sh check` 可在本地核对配置。 |
| 查询百舸状态 | 按任务需要用 `bash deploy/baige/submit.sh status` 查询。查询会访问平台。 |
| 启动 GPU 服务、运行 GPU 测试或提交作业 | 用户明确要求执行即为授权。批量实验从指令和指定方案中核对变体、回合或分片范围、卡数和时限。范围明确后自行预览并执行，无需再次确认。 |
| 监控、诊断、汇总和记录 | 在已授权实验范围内连续完成，无需逐步重复确认。超出预算、扩大范围或额外重提作业前先确认。 |
| 停止平台作业 | 需要明确的停止授权和目标作业。正常退出或启动失败时，仍要清理本次启动的自有进程。 |

以用户明确授权的范围为准。笔记中的计划、示例命令和历史回执都不代表用户已授权新作业。不要绕过提交锁、重复任务检查或覆盖已有回执。

## 实验设计与结果

- `experiments/lento/` 管理实验 YAML、任务矩阵、运行和统计。`deploy/` 管理平台资源和推理服务。将方法差异写入独立变体，保留可复现的基线。尽量一次只改一个变量，说明联动变化。
- `--code-api lento` 选择机器人接口。复现 Lento 1.0 还需核对发布权重、服务角色、精度、重置协议、测试种子和执行预算。配对比较使用相同的任务集、任务、种子和预算。
- 将每次实验的产物写入 `outputs/experiments/` 下的独立目录。保留实际配置、模型与代码版本、未提交差异说明、硬件、运行清单、日志、录像和结果。续跑前核对原配置和版本，保留所有有效回合，包括失败回合。
- 标准 LIBERO 按 `result.json` 判定。只有 `valid=true` 且 `environment_success=true` 才算成功。规划器 `finish`、服务就绪和进程正常退出均不能代替环境的 `terminated`。
- 报告计划数、有效数、成功数、无效数和缺失数。成功率以有效回合为分母，配对差异注明配对数和排除条件。区分论文数据、历史结果、本地检查和新方法的实测结果。单回合验证不能推出基准成绩。

## 框架与代码

RPent 通过 `rpent/robots/base.py` 发现 `RobotSpec` 和 `Toolkit`，由 `rpent/robots/runtime.py` 启动或连接服务。规划器会话和 Dashboard 使用这些接口，运行结束后保存记录和评测结果。

| 修改目标 | 优先使用的接口 |
|---|---|
| 机器人或仿真环境 | `robots/<name>/` 中的 `get_robot_spec()` 和 `get_toolkit()`，见[接入机器人](docs/source-zh/rst_source/development/add_robot.rst) |
| 规划器 | `rpent/planner/` 中的 `Planner`，见[接入规划器](docs/source-zh/rst_source/development/add_planner.rst) |
| 动作模型 | `BaseVLAClient` 和 `BaseVLAFacade`，见[接入动作模型](docs/source-zh/rst_source/development/add_action_model.rst) |
| 原语和感知工具 | `Toolkit.add_tool` 和 `components/tools/rgbd/`，见[添加原语](docs/source-zh/rst_source/development/add_primitive.rst)与 [RGB-D 工具](docs/source-zh/rst_source/toolkits/rgbd.rst) |

- 保持依赖方向 `rpent` ← `components/sim` ← `components/models` ← `robots`。核心动态发现组件，不静态导入具体实现。同类组件之间不互相导入，工具只依赖核心与模型客户端。边界检查见 [layout.py](tests/tooling/layout.py)。
- 机器人策略放在 `robots/<name>/`。优先复用 RPent、RLinf 和已有扩展接口，避免在共享 CLI、会话或规划器中按机器人名称分支。简化前追踪 CLI、Dashboard、规划器、机器人和测试的完整调用关系。
- 组件依赖写入对应 `component.toml`。在使用处延迟导入仿真器、模型和硬件 SDK，保证仅安装核心时 `import rpent`、`enumerate_robots()` 和 `rpent --help` 可用。
- 在 CLI、`RobotSpec.validate_args` 或 RPC 边界校验外部输入。内部按约定直接访问成员。让每项资源只有一个管理方，复用 `try_spawn_server`、`try_wait_server` 和 `stop_owned_daemons`。启动失败时回收已启动的自有服务，保留外部服务。
- Python 文件使用 `# Copyright <year> The RPent Authors.` 和 Apache-2.0 文件头。`rpent/`、`robots/`、`components/` 下含 Python 文件的目录要有 `__init__.py`。公共 API 使用类型标注和 Google 风格文档字符串。
- 注释简述契约、约束和非显然的原因。运行时代码使用 `rpent.utils.logging.get_logger()`。错误信息写明预期值和实际值，转换异常时用 `raise ... from exc` 保留原因。
- 提示词和工具说明聚焦模型任务。大体积观测留在产物中。改动工具后检查各规划器可见的工具、参数和行为。

## 测试与交付

- 测试按源码结构放在 `tests/unit_tests/` 对应目录。优先离线 CPU 测试，使用本地回环传输或在外部系统边界使用替身。补齐测试替身的契约，不得为了通过测试而削弱生产代码或断言，也不得借此删除失败用例。
- 工作区已有 `nono`，测试代码沙箱时把 `.cache/runtime/bin` 加入测试进程的 `PATH`。实验与部署工具的定向回归可用以下命令。

```bash
PATH="$PWD/.cache/runtime/bin:$PATH" .venv-sim/bin/python -m pytest tests/unit_tests/tooling/lento -q
```

- 完整 CPU 套件用 `infra-unit_cpu` 环境运行 `pytest tests/unit_tests -v`。开发环境使用 Python 3.10–3.12，无其他约束时优先 3.12。确需创建环境时，用 `./rpent-install.sh` 只安装所需组件。GPU 端到端测试见[测试与 CI](docs/source-zh/rst_source/development/testing.rst)，遵守上面的资源授权范围。
- 交付前运行 `python3 .agents/skills/route.py check`。若默认基线没有共同祖先，先确认变更范围。仅检查尚未提交的工作区改动时可用 `python3 .agents/skills/route.py check --base HEAD`，并说明本次基线。修复严重和主要问题，无法解决时说明原因。
- 提交 PR 前按[贡献指南](CONTRIBUTING_zh.md)检查 Ruff、格式和测试。修改 `docs/` 时用 `python3 .agents/skills/docs/check.py` 验证中英文文档均无构建警告。说明实际运行的命令、环境、硬件、失败或跳过的检查及原因。
- 研究进度发生变化时，同步更新 [CURRENT.md](agent_docs/CURRENT.md) 的日期、结论、证据位置和下一步。需要保留实验过程或设计决策时，按现有编号在 `agent_docs/` 写中文笔记并补上索引。保持历史记录的时间和适用范围。

## Git 与上游协作

- 开始修复或开发功能前，用 `gh pr list --repo RLinf/RPent --search "<关键词>"` 和 `gh issue list --repo RLinf/RPent --search "<关键词>"` 查重，向用户说明重叠工作。同步上游前核对分支、共同祖先和本地改动。
- 由人类提交者负责对外沟通。只有用户看过内容并要求相应操作后，才推送、创建或编辑 PR 和 Issue、发布评审意见。PR 说明中披露 AI 辅助和已知限制，代码中不留 `TODO(agent)`。
- 提交标题遵循 Conventional Commits。PR 标题的描述部分使用 ASCII 英文、小写动词开头、祈使语气、最多 72 个字符，末尾不加句点。用 `create-pr` 填写模板并运行其标题与正文检查。

## 技能与维护

编辑前读取所有适用的[仓库技能](.agents/skills/README.md)，包括跨目录任务涉及的技能。

| 文件或任务 | 技能 |
|---|---|
| 任意 Python 文件，`rpent/`、`robots/`、`components/`、`tests/`、`.github/`、`pyproject.toml`、`setup.py` | [code](.agents/skills/code/SKILL.md) |
| `docs/`、中英文 README 和贡献指南 | [docs](.agents/skills/docs/SKILL.md) |
| `robots/`、`components/`、`rpent/robots/`、`rpent/components/`、`pyproject.toml`、`tests/e2e_tests/`、`tests/tooling/ci_targets.py`、`.github/workflows/embodied-gpu-e2e*.yml` | [robots](.agents/skills/robots/SKILL.md) |
| Lento 解释、部署和评测 | [lento](.agents/skills/lento/SKILL.md) |
| 创建 PR 或修改其标题、正文 | [create-pr](.agents/skills/create-pr/SKILL.md) |
| 评审 PR、本地差异或发布评审意见 | [review-pr](.agents/skills/review-pr/SKILL.md) |

公开文档中英文同步维护，按[中文](.agents/skills/docs/rules/chinese.md)和[英文](.agents/skills/docs/rules/english.md)的阅读习惯分别撰写。`CLAUDE.md` 软链接到本文，Gemini CLI 也读取本文。本文控制在 200 行以内，只保留跨仓库且容易误判的规则。具体流程维护在 `.agents/skills/` 的规范文件中，区域技能需声明 `paths:` 并提供 `check.py`。新增的路径、命令和 API 应逐一核实。
