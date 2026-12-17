# 在百舸部署 Lento 的 LIBERO 仿真实验

[English](README.md) · [实验选择和结果统计](../experiments/README.zh-CN.md)

在已准备好的 Linux 环境中，从 RPent 根目录执行以下命令。将 RPent 和 `lento-baige` 放在同一份可读写的 PFS 上，两个目录同级。两套 Python 3.11 环境都依赖绝对路径，开发机和作业容器须使用相同的挂载路径。

## 检查本地资源

```bash
bash deploy/link_resources.sh
bash deploy/runtime/check.sh
```

链接脚本会复用已有的正确链接，遇到冲突就停止。虚拟环境、权重、LIBERO 资源、缓存、工具和历史输出都从原目录链接，不安装依赖或下载文件。LIBERO 和 YOLO 只改写 `.cache/runtime/` 下的配置副本。离线检查会核对本地文件，解析 RUAInfer 启动计划并检查 RPent 命令行。可选的 CPU 检查需要 OSMesa、Landlock 和 seccomp。它会验证沙箱，并把 RGB-D 图像保存到 `outputs/logs/`。

```bash
bash deploy/runtime/check_cpu.sh
```

## 预览任务

如果本地没有 `deploy/baige/job.env`，将[配置模板](baige/job.env.example)复制到该路径，权限设为 `600`。填好队列、镜像和 PFS 数据集 ID，将 `AIHC_SOURCE_PATH` 设为仓库父目录的绝对路径。启动脚本也会把这个目录用作容器挂载点。凭据保存在 `~/.aihc/config`。

```bash
bash deploy/baige/submit.sh check --config experiments/lento/configs/baseline.yaml
```

在本地预览资源申请和启动命令，分享输出前先隐去私有资源标识。批量评测或续跑时，沿用实验预览的 `--suite`、`--shard` 和 `--resume` 参数。提交用的文件都要放在仓库内。提交后若实际配置发生变化，作业将无法启动。

## 提交一个任务

CUDA 13.0 镜像需要 NVIDIA EGL、Bash、timeout、libseccomp2、libGL、libEGL 和 libglib2.0。已验证的驱动版本为 580.159.04。

`status` 查询百舸作业状态。`submit` 申请两张 GPU。每次提交都要使用以 `lento-` 开头的新作业名。

```bash
bash deploy/baige/submit.sh status
bash deploy/baige/submit.sh submit --name lento-object-d-01 --config experiments/lento/configs/baseline.yaml
```

提交前会检查队列中的活动任务，以及 `outputs/jobs/` 和 `outputs/legacy/runs/` 下的历史回执。每个作业只执行一次 `deploy/baige/entrypoint.sh`。`deploy/baige/pro6k.yaml` 默认限时 1 小时，关闭自动重试。仿真使用的 GPU 也在该文件中指定。可用 `--deployment` 选择其他配置。

## 验证双卡运行

按 `deploy/inference/pro6k.yaml` 的配置，GPU 0 用 BF16 运行 Lento，GPU 1 运行 Molmo2、可选的分割服务和 MuJoCo。只有推理进程加载 CUDA 13.2 兼容库和 Blackwell PTXAS。保留双卡 FlashAttention 2 BF16 检查，以及现有的 FlashInfer 和 Triton 缓存。

仅 Molmo2 设置 `VLLM_MAX_STOP_STRINGS=5`。服务就绪后，结合回合记录和 `services/molmo.log` 核对实际的定位请求。健康检查通过只能说明服务可用。
