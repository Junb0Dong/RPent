# 在标准 LIBERO 上对比 Lento 实验

[English](README.md) · [百舸部署](../deploy/README.zh-CN.md)

在标准 LIBERO 上对比 Lento-1.0 开启语义地图（D 组）和关闭语义地图（B 组）时的表现。先链接两套 Python 3.11 环境和本地模型权重。以下命令都在 RPent 根目录执行。预览只读取本地配置，不启动服务。

## 预览单次实验

```bash
.venv-sim/bin/python experiments/lento/run.py --config experiments/lento/configs/baseline.yaml --dry-run
.venv-sim/bin/python experiments/lento/run.py --config experiments/lento/configs/no_map.yaml --dry-run
```

两组实验都用 Lento-1.0 和 Molmo2，采用 Lento 重置协议，同步获取观测。B 组跳过 FastSAM 和 SigLIP2 服务。预览输出的 JSON 列出了所需角色和实际命令。默认运行 `libero_object` 的任务 0、种子 0。

## 拆分批次和续跑

```bash
.venv-sim/bin/python experiments/lento/batch.py --config experiments/lento/configs/baseline.yaml \
  --suite experiments/lento/configs/suites/libero.yaml --shard 1/12 --dry-run
```

本地对比用 4 套任务，每套 10 个任务，种子为 0、1、2。这些种子是否与论文留出的测试集一致，尚未核实。只检查一个回合可用 `smoke.yaml`。分片 `1/12` 从 120 个回合中选出第 1、13、25、…、109 个回合。D 和 B 应使用相同分片。每个作业复用一套服务，逐个运行回合。安排批次时要给服务启动留出时间。

把同一组参数传给[百舸启动脚本](../deploy/README.zh-CN.md)。续跑时加上 `--resume`，指定 `outputs/experiments/lento/` 下原来的运行目录。保持配置、分片和版本一致，先预览待跑回合。有效回合无论成败都保留，缺失或无效的回合另建子目录重试。

## 查看结果

每次运行保存实际使用的 YAML、代码和模型版本、`manifest.json`、`job.log` 和 `services/`。在 `episodes/<suite>/task_*/seed_*/` 下查看 `result.json`、`episode.mp4` 和仿真日志。新旧实验可以分别汇总。

```bash
.venv-sim/bin/python experiments/lento/summarize.py --input outputs/experiments/lento
.venv-sim/bin/python experiments/lento/summarize.py --input outputs/legacy/runs
```

每次汇总在 `outputs/summaries/` 下新建目录，写入 `episodes.csv` 和 `summary.json`。只有 `valid=true` 且 `environment_success=true` 才计为成功。成功率以有效回合为分母，无效和缺失记录单列。规划器调用 `finish` 或进程正常退出都不能证明任务成功。

计算 D − B 时，脚本按任务集、任务编号、种子及地图开关以外的实验设置配对。每组必须恰好有一条有效结果。部署配置、代码和模型版本需另行核对。比较显存占用和耗时时，还要考虑 B 组同时关闭了分割服务。

## 新增消融实验

新增消融实验时，复制 `experiments/lento/configs/` 下的一份实验配置，另取实验名和编号，只改要对比的字段。每份配置可以继承一层基础 YAML，相对路径从子配置所在目录算起。各节按字段合并，未知字段会报错。GPU 分配、队列和凭据由部署端管理。
