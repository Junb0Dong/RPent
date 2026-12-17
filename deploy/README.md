# Run Lento on LIBERO with Baige

[中文](README.zh-CN.md) · [Experiment selection and results](../experiments/README.md)

Run these commands from the RPent root in a prepared Linux workspace. Keep RPent and `lento-baige` side by side on the same read-write PFS mount. Both Python 3.11 environments contain absolute paths, so the development host and job container must use the same mount path.

## Check Local Resources

```bash
bash deploy/link_resources.sh
bash deploy/runtime/check.sh
```

The linker reuses matching links and stops on conflicts. It links the environments, weights, LIBERO assets, caches, tools and historical outputs without installing packages or downloading files. LIBERO and YOLO use writable settings under `.cache/runtime/`. The offline check validates local files, the RUAInfer plan and RPent CLI. The optional CPU check needs OSMesa, Landlock and seccomp. It tests the sandbox and saves RGB-D images under `outputs/logs/`.

```bash
bash deploy/runtime/check_cpu.sh
```

## Preview a Job

If `deploy/baige/job.env` is missing, copy [job.env.example](baige/job.env.example) to that path and set permissions to `600`. Fill in the queue, image and PFS dataset ID. Set `AIHC_SOURCE_PATH` to the absolute path of the repository's parent directory, which the launcher also uses as the container mount point. Keep credentials in `~/.aihc/config`.

```bash
bash deploy/baige/submit.sh check --config experiments/lento/configs/baseline.yaml
```

The preview runs offline. Check the resource request and command, and redact private resource IDs before sharing the output. Use the same `--suite`, `--shard` and `--resume` options as in the experiment preview. Keep submitted files under the repository root. Changes to the effective configuration after submission abort startup.

## Submit One Job

The CUDA 13.0 image needs NVIDIA EGL, Bash, timeout, libseccomp2, libGL, libEGL and libglib2.0. The tested driver is 580.159.04.

`status` queries Baige. `submit` requests two GPUs. Choose a unique job name beginning with `lento-`.

```bash
bash deploy/baige/submit.sh status
bash deploy/baige/submit.sh submit --name lento-object-d-01 --config experiments/lento/configs/baseline.yaml
```

Submission checks active Lento jobs and receipts in `outputs/jobs/` and `outputs/legacy/runs/`. Each job runs `deploy/baige/entrypoint.sh` once. The default in `deploy/baige/pro6k.yaml` is one hour with automatic retries disabled. The same file sets the simulation GPU. Use `--deployment` to select another profile.

## Verify the Two GPUs

In `deploy/inference/pro6k.yaml`, GPU 0 serves Lento in BF16. GPU 1 runs Molmo2, the optional segmenter and MuJoCo. Only inference loads CUDA 13.2 compatibility libraries and Blackwell PTXAS. Keep the BF16 FlashAttention 2 check and the existing FlashInfer and Triton caches.

Only Molmo2 sets `VLLM_MAX_STOP_STRINGS=5`. Verify actual grounding calls in the episode records and `services/molmo.log` after startup. A healthy service alone cannot confirm grounding.
