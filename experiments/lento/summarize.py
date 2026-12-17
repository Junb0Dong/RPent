# Copyright 2026 The RPent Authors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Collect manifest-backed runs and legacy Baige episode directories."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from tempfile import mkdtemp

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.lento.plan import OUTPUTS, ROOT, read_yaml
from experiments.lento.results import episode_path, outcome


def _row(
    run: Path, variant: str, episode: Path, case: dict | None, protocol: str
) -> dict:
    result = outcome(episode / "result.json", case)
    task = case or result.get("task", {})
    return {
        "run": run.name,
        "variant": variant,
        "suite": task.get("suite"),
        "task": task.get("task"),
        "seed": task.get("seed"),
        "status": result["status"],
        "reason": result["reason"],
        "elapsed_s": result.get("elapsed_s"),
        "episode": str(episode),
        "protocol": protocol,
    }


def _collect(root: Path) -> list[dict]:
    rows = []
    for path in sorted(root.rglob("manifest.json")):
        run = path.parent
        if not (run / "experiment.yaml").is_file():
            continue
        manifest = json.loads(path.read_text())
        experiment = read_yaml(run / "experiment.yaml")
        # Only pair runs that differ in map use, with the same case and budgets.
        for key in ("name", "variant"):
            experiment.pop(key)
        experiment["perception"].pop("map")
        for key in ("suite", "task", "seed"):
            experiment["environment"].pop(key)
        protocol = json.dumps(experiment, sort_keys=True)
        for entry in manifest["episodes"]:
            rows.append(
                _row(
                    run,
                    manifest["variant"],
                    episode_path(run, entry),
                    entry["case"],
                    protocol,
                )
            )
    # A failed service launch can leave a legacy run with no episode directory.
    for run in sorted([root, *root.iterdir()]):
        if (
            run.is_dir()
            and run.name.startswith(("D-", "B-"))
            and (run / "job.log").is_file()
            and not (run / "manifest.json").exists()
        ):
            rows.append(_row(run, run.name[0], run / "episode", None, "legacy"))
    return rows


def _counts(rows: list[dict]) -> dict:
    counts = Counter(row["status"] for row in rows)
    valid = counts["success"] + counts["failure"]
    times = [
        r["elapsed_s"]
        for r in rows
        if r["status"] in {"success", "failure"}
        and isinstance(r["elapsed_s"], (float, int))
    ]
    return {
        "planned": len(rows),
        "valid": valid,
        "success": counts["success"],
        "failure": counts["failure"],
        "invalid": counts["invalid"],
        "missing": counts["missing"],
        "success_rate": counts["success"] / valid if valid else None,
        "mean_valid_elapsed_s": mean(times) if times else None,
        "reasons": dict(
            Counter(
                row["reason"] or "unknown" for row in rows if row["status"] != "success"
            )
        ),
    }


def _pairs(rows: list[dict]) -> dict:
    cases = defaultdict(lambda: {"D": [], "B": []})
    for row in rows:
        if row["variant"] in ("D", "B") and row["status"] in ("success", "failure"):
            key = tuple(row[k] for k in ("protocol", "suite", "task", "seed"))
            cases[key][row["variant"]].append(row["status"] == "success")
    pairs = []
    for (_, suite, task, seed), values in cases.items():
        if len(values["D"]) == len(values["B"]) == 1:
            pairs.append(
                {
                    "suite": suite,
                    "task": task,
                    "seed": seed,
                    "D": values["D"][0],
                    "B": values["B"][0],
                }
            )
    return {
        "count": len(pairs),
        "unmatched_or_repeated": len(cases) - len(pairs),
        "D_minus_B": mean(p["D"] - p["B"] for p in pairs) if pairs else None,
        "cases": pairs,
    }


def summarize(root: Path, destination: Path) -> tuple[Path, dict]:
    """Save one CSV row per planned attempt and aggregate only valid verdicts."""
    rows = _collect(root)
    if not rows:
        raise ValueError(f"No run manifests or legacy Baige runs found under {root}")
    groups = defaultdict(list)
    for row in rows:
        groups[row["variant"]].append(row)
    stats = {
        "all": _counts(rows),
        "variants": {name: _counts(group) for name, group in groups.items()},
        "paired": _pairs(rows),
    }
    destination.mkdir(parents=True, exist_ok=True)
    out = Path(mkdtemp(dir=destination, prefix="lento-"))
    (out / "summary.json").write_text(json.dumps(stats, indent=2) + "\n")
    with (out / "episodes.csv").open("w", newline="") as stream:
        fields = [key for key in rows[0] if key != "protocol"]
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return out, stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=OUTPUTS)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/summaries")
    args = parser.parse_args()
    out, stats = summarize(args.input, args.output)
    print(json.dumps({"output": str(out), **stats}, indent=2))
