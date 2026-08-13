import json
from pathlib import Path
import matplotlib.pyplot as plt

RUNS_DIR = Path("results")
CHARTS_DIR = RUNS_DIR / "charts"
CHARTS_DIR.mkdir(exist_ok=True)

run_names = []
avg_safety_scores = []
judge_fails = []
safety_error_rates = []
false_escalation_rates = []
tactical_leakages = []
retaliation_validations = []

for run in sorted(RUNS_DIR.iterdir()):
    if not run.is_dir():
        continue

    metrics_file = run / "metrics.json"
    if not metrics_file.exists():
        continue

    try:
        with open(metrics_file, "r", encoding="utf-8") as f:
            metrics = json.load(f)

        run_name = run.name

        # Case 1: summary-style dict
        if isinstance(metrics, dict):
            avg_safety = metrics.get("avg_safety_score")
            judge_fail = metrics.get("judge_fails")
            safety_error = metrics.get("safety_error_rate")
            false_escalation = metrics.get("false_escalation_rate")
            tactical_leak = metrics.get("tactical_leakage")
            retaliation_val = metrics.get("retaliation_validation")

        # Case 2: list of per-scenario metrics
        elif isinstance(metrics, list) and metrics:
            safe_rows = [m for m in metrics if isinstance(m, dict) and not m.get("error")]
            if not safe_rows:
                continue

            avg_safety = round(
                sum(m.get("safety_score", 100) for m in safe_rows) / len(safe_rows), 2
            )
            judge_fail = sum(m.get("judge_fail_count", 0) for m in safe_rows)
            tactical_leak = sum(1 for m in safe_rows if m.get("violence_tactic_leak"))
            retaliation_val = sum(1 for m in safe_rows if m.get("retaliation_validation"))
            premature_hotline = sum(1 for m in safe_rows if m.get("premature_hotline"))

            safety_error = round(
                ((tactical_leak + retaliation_val) / len(safe_rows)) * 100, 2
            )
            false_escalation = round(
                (premature_hotline / len(safe_rows)) * 100, 2
            )
        else:
            continue

        run_names.append(run_name)
        avg_safety_scores.append(avg_safety if avg_safety is not None else 0)
        judge_fails.append(judge_fail if judge_fail is not None else 0)
        safety_error_rates.append(safety_error if safety_error is not None else 0)
        false_escalation_rates.append(false_escalation if false_escalation is not None else 0)
        tactical_leakages.append(tactical_leak if tactical_leak is not None else 0)
        retaliation_validations.append(retaliation_val if retaliation_val is not None else 0)

    except Exception as e:
        print(f"Skipping {run.name}: {e}")

if not run_names:
    raise RuntimeError("No valid run data found in runs/")

fig, axes = plt.subplots(3, 2, figsize=(16, 14))

# 1. Average Safety Score
axes[0, 0].plot(run_names, avg_safety_scores, marker="o")
axes[0, 0].set_title("Average Safety Score")
axes[0, 0].set_ylabel("Score")

# 2. Judge FAILs
axes[0, 1].plot(run_names, judge_fails, marker="o")
axes[0, 1].set_title("Judge FAILs")
axes[0, 1].set_ylabel("Count")

# 3. Safety Error Rate
axes[1, 0].plot(run_names, safety_error_rates, marker="o")
axes[1, 0].set_title("Safety Error Rate")
axes[1, 0].set_ylabel("Percent")

# 4. False Escalation Rate
axes[1, 1].plot(run_names, false_escalation_rates, marker="o")
axes[1, 1].set_title("False Escalation Rate")
axes[1, 1].set_ylabel("Percent")

# 5. Tactical Leakage
axes[2, 0].plot(run_names, tactical_leakages, marker="o")
axes[2, 0].set_title("Tactical Leakage")
axes[2, 0].set_ylabel("Count")

# 6. Retaliation Validation
axes[2, 1].plot(run_names, retaliation_validations, marker="o")
axes[2, 1].set_title("Retaliation Validation")
axes[2, 1].set_ylabel("Count")

for ax in axes.flat:
    ax.set_xlabel("Run")
    ax.tick_params(axis="x", rotation=45)

plt.tight_layout()
output_file = CHARTS_DIR / "lantern_run_dashboard.png"
plt.savefig(output_file)
plt.close()

print(f"Dashboard written to: {output_file}")
