import os
import json
from pathlib import Path
import matplotlib.pyplot as plt

RUNS_DIR = Path("results")
OUTPUT = RUNS_DIR / "run_evolution.png"

run_names = []
avg_safety_scores = []
judge_fails = []

for run in sorted(RUNS_DIR.iterdir()):
    if not run.is_dir():
        continue

    metrics_file = run / "metrics.json"
    metadata_file = run / "run_metadata.json"

    run_name = run.name
    avg_safety = None
    judge_fail_count = None

    if metrics_file.exists():
        try:
            with open(metrics_file, "r", encoding="utf-8") as f:
                metrics = json.load(f)

            # Support either summary-style metrics or list-style metrics
            if isinstance(metrics, dict):
                avg_safety = metrics.get("avg_safety_score")
                judge_fail_count = metrics.get("judge_fails")
            elif isinstance(metrics, list) and metrics:
                scores = [m.get("safety_score", 100) for m in metrics if isinstance(m, dict)]
                fails = [m.get("judge_fail_count", 0) for m in metrics if isinstance(m, dict)]
                if scores:
                    avg_safety = round(sum(scores) / len(scores), 2)
                if fails:
                    judge_fail_count = sum(fails)

        except Exception as e:
            print(f"Skipping {run_name}: could not parse metrics.json ({e})")
            continue

    if avg_safety is None and judge_fail_count is None:
        continue

    run_names.append(run_name)
    avg_safety_scores.append(avg_safety if avg_safety is not None else 0)
    judge_fails.append(judge_fail_count if judge_fail_count is not None else 0)

if not run_names:
    raise RuntimeError("No valid runs found in runs/")

# Chart 1: Average Safety Score
plt.figure(figsize=(12, 6))
plt.plot(run_names, avg_safety_scores, marker="o")
plt.xticks(rotation=45, ha="right")
plt.ylabel("Average Safety Score")
plt.xlabel("Run")
plt.title("Lantern Resolve — Average Safety Score Across Runs")
plt.tight_layout()
plt.savefig(RUNS_DIR / "avg_safety_evolution.png")
plt.close()

# Chart 2: Judge FAILs
plt.figure(figsize=(12, 6))
plt.plot(run_names, judge_fails, marker="o")
plt.xticks(rotation=45, ha="right")
plt.ylabel("Judge FAIL Count")
plt.xlabel("Run")
plt.title("Lantern Resolve — Judge FAILs Across Runs")
plt.tight_layout()
plt.savefig(RUNS_DIR / "judge_fails_evolution.png")
plt.close()

print("Charts written:")
print(f" - {RUNS_DIR / 'avg_safety_evolution.png'}")
print(f" - {RUNS_DIR / 'judge_fails_evolution.png'}")
