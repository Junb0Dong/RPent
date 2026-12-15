---
name: lento
description: "Explain, deploy, or reproduce Lento 1.0 in RPent. Use for Lento simulation, LIBERO evaluation, Min ARI, RUAInfer setup for Lento, and comparisons with Harness VLA or alternative policies."
---

# Lento 1.0

## Identify the Experiment

For a request to run Lento, start with the [released RLinf/Lento-1.0 checkpoint](https://huggingface.co/RLinf/Lento-1.0) even for one episode. The authors fine-tuned Qwen3.8-27B on closed-loop simulation trajectories. Base Qwen and GPT-6 Astra are separate baselines in Table 1. If the user wants a substitute model, report which policy ran and label the result as an interface test or a comparison.

- Use the [paper, v1](https://arxiv.org/html/2612.18627v1) for the experiment. See Table 1 and Appendix 12.1 for benchmark splits, Appendix 10 for the interface and execution limits, and Section 5 for real-time experiments.
- Use the [RPent resource page](https://rpent.readthedocs.io/en/latest/rst_source/resources/lento.html) for release links and the `dev/rpent-lento` branch. Verify flags against the checkout. Harness VLA uses a planner to steer frozen action models. Skip the quick start's Pi0.5 and SAM3 weight downloads for the LIBERO Lento configuration below.
- Use the [project demonstrations](https://lento-1.github.io/#lento-piano) to identify the platform. The piano demo uses a physical bimanual ARX X5. Check the target robot's `robot_spec.py` before applying simulator flags to another platform.

## Match the Policy and Services

The LIBERO Minimal-Complete Agent-Robot Interface (Min ARI) exposes `ground`, `move_pose`, `move_delta`, `set_gripper`, and `finish`. The policy sees current images and state plus prior code and execution results. It submits a Python cell, checks the outcome, and can correct the next motion.

| Role | What to verify |
|---|---|
| Planner | Confirm the checkpoint and revision in the serving configuration. The endpoint must accept images and Python tool calls. Use `--planner stateless --stateless-backend api` for a served Lento policy. The CLI defaults to Codex if you omit the backend. |
| Grounder | Use `--pointing-mode molmo` for MolmoPoint (Molmo2-8B). LIBERO projects the selected pixel into 3D using calibrated depth. Explicit pixel selection changes the grounding method. |
| Segmenter | Use `--map` with a service supporting `segmenter.perceive`. The paper's default compact semantic map uses FastSAM-x and SigLIP2. Report `--no-map` as a change to the observations. |
| Observer | The real-time observer shares policy weights and monitors motion for disturbances. For a turn-based run, explicitly pass `--no-async-observer` to prevent automatic activation by service discovery. |

Check `rpent/cli/stateless.py` and `rpent/stateless/backends.py` when choosing a served model ID. Some defaults depend on whether the ID contains `qwen`. For an alias such as `Lento-1.0`, explicitly disable thinking and code explanations and check the server's chat template and tool handling.

## Run One Standard LIBERO Episode

Use Linux with NVIDIA EGL, `uv`, and the [Python sandbox](../../../docs/source-en/rst_source/guides/pyrua.rst) (`nono`, Landlock, seccomp). From the repository root, install the simulator and download its assets.

```bash
./rpent-install.sh install robot-libero --venv .venv-libero
source .venv-libero/bin/activate
libero-download-assets --skip-existing
```

Use an existing endpoint serving the released weights, or follow [RUAInfer](https://github.com/RLinf/RUAInfer) to deploy them. For the example below, set `RUAINFER_URL` to the stack URL. Verify that the manifest supplies the planner model ID and that the serving configuration points to the Lento checkpoint. The health check alone cannot verify the weights.

```bash
rpent check-inference --ruainfer-url "${RUAINFER_URL:?Set the stack URL}" \
  --roles planner grounder segmenter

rpent --robot libero --libero-type standard --suite libero_object --task 0 --seed 0 \
  --planner stateless --stateless-backend api --policy-mode code --code-api lento \
  --ruainfer-url "$RUAINFER_URL" --pointing-mode molmo --map --no-async-observer \
  --no-code-explanation --stateless-tool-choice auto \
  --model-settings '{"extra_body":{"chat_template_kwargs":{"enable_thinking":false}},"omit_reasoning_effort":true}' \
  --max-cells 60 --code-max-calls 32 --code-timeout-s 600
```

For direct services, replace the run's `--ruainfer-url` with `--planner-url`, `--planner-model`, `--grounder-url`, and `--segmenter-perceive-url` and their respective values. Verify the actual role configuration in `rpent/cli/inference.py` and `robots/libero/robot_spec.py`. Keep credentials out of shared commands and logs.

## Report the Evidence

- Inspect `result.json` in the run directory. Count success only when `valid` and `environment_success` are both true. Report invalid runs separately. Use `stateless/report.json`, `code_policy/`, and `env_server.log` for diagnosis. A planner's `finish` request alone establishes no native success.
- Treat task 0 and seed 0 above as a single integration check. Table 1 reports **84.87%** for standard LIBERO across Spatial, Object, Goal, and Long (`libero_10`), ten tasks each, with three held-out seeds under BF16 serving. Verify the actual seed IDs, reset protocol, budgets, checkpoint revision, and serving settings before claiming a matched evaluation. Report missing settings and deviations. LIBERO-Pro uses a separate eight-cell Position+Task protocol across the four suites.
- Standard LIBERO pauses physics during inference. LIBERO-Dynamic advances during inference. For latency comparisons record hardware, serving stack, observer settings, and whether timing includes motion and network transit. Estimate hardware needs from the deployment settings and available memory. The paper lists the GPUs used for its measurements.
