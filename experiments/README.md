# Compare Lento on Standard LIBERO

[中文](README.zh-CN.md) · [Baige deployment](../deploy/README.md)

Compare Lento-1.0 with the semantic map enabled (D) and disabled (B) on standard LIBERO. Run these commands from the RPent root after linking the two Python 3.11 environments and local weights. The preview commands run offline and start no services.

## Preview an Experiment

```bash
.venv-sim/bin/python experiments/lento/run.py --config experiments/lento/configs/baseline.yaml --dry-run
.venv-sim/bin/python experiments/lento/run.py --config experiments/lento/configs/no_map.yaml --dry-run
```

Both variants use Lento-1.0, Molmo2, the Lento reset protocol and synchronous observations. B skips the FastSAM and SigLIP2 service. Compare the role list and command in the JSON output. The default case is `libero_object`, task 0, seed 0.

## Split and Resume a Batch

```bash
.venv-sim/bin/python experiments/lento/batch.py --config experiments/lento/configs/baseline.yaml \
  --suite experiments/lento/configs/suites/libero.yaml --shard 1/12 --dry-run
```

The 120 cases cover four suites, ten tasks per suite and three seeds per task (0, 1 and 2). These seed IDs are unverified against the paper's held-out split. Use `smoke.yaml` for one case. Shard `1/12` selects cases 1, 13, 25, …, 109. Use identical partitions for D and B. Size each partition to fit the job timeout, including service startup. Each job runs its cases sequentially on one shared stack.

Pass the same selection to the [Baige launcher](../deploy/README.md). To resume, add `--resume` with the original directory under `outputs/experiments/lento/`. Keep the same configuration, partition and revisions. Preview first. Completed valid episodes, including failures, stay intact. Missing and invalid attempts get new retry directories.

## Read the Results

Each run saves the effective YAML, code and model revisions, `manifest.json`, `job.log` and `services/`. Look under `episodes/<suite>/task_*/seed_*/` for `result.json`, `episode.mp4` and simulator logs. Summarize new runs or historical runs separately.

```bash
.venv-sim/bin/python experiments/lento/summarize.py --input outputs/experiments/lento
.venv-sim/bin/python experiments/lento/summarize.py --input outputs/legacy/runs
```

Each summary saves `episodes.csv` and `summary.json` in a fresh directory under `outputs/summaries/`. Only `valid=true` and `environment_success=true` count as success. The denominator is valid episodes. Invalid and missing records appear separately. Planner `finish` and process exit codes cannot establish native success.

For D − B, the script matches the suite, task, seed and experiment settings apart from the map. It requires exactly one valid result per variant. Check the deployment settings and code and model revisions separately. B also skips the segmentation service, which affects GPU memory use and latency.

## Add an Ablation

For another ablation, copy a variant in `experiments/lento/configs/`, give it a distinct name and variant, and override the fields you want to change. The loader merges each section with one base YAML relative to the child. Unknown fields fail validation. Keep GPU placement, queues and credentials out of experiment files.
