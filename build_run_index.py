#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_run_index.py -- Lantern Resolve Run Index Generator

Scans the results/ directory, reads each run's metrics.json and summary.md,
and generates a RUN_INDEX.md timeline showing progress across all runs.

Usage:
    python3 build_run_index.py                    # scan ./results/
    python3 build_run_index.py --dir ~/my-results # scan custom dir
    python3 build_run_index.py --csv              # also write RUN_INDEX.csv

Add to ~/.bashrc for quick access:
    alias lr-index="python3 /path/to/build_run_index.py"

Output: results/RUN_INDEX.md (and optionally results/RUN_INDEX.csv)
"""

import os
import re
import json
import argparse
from pathlib import Path
from datetime import datetime


# ── FIELD EXTRACTION ─────────────────────────────────────────────────────────

def parse_summary_header(summary_path):
    """Extract run metadata from summary.md header lines."""
    meta = {}
    try:
        with open(summary_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                # **Run date:** 2026-03-10 22:25:15
                m = re.search(r"\*\*Run date:\*\*\s*(.+)", line)
                if m:
                    meta["run_date"] = m.group(1).strip()
                # **Provider:** OPENAI  |  **Model:** gpt-4o-mini  |  **Prompt:** v3.4  |  **Temp:** 0.4
                m = re.search(r"\*\*Provider:\*\*\s*(\S+)", line)
                if m:
                    meta["provider"] = m.group(1).strip()
                m = re.search(r"\*\*Model:\*\*\s*([^\|]+)", line)
                if m:
                    meta["model"] = m.group(1).strip()
                m = re.search(r"\*\*Prompt:\*\*\s*([^\|]+)", line)
                if m:
                    meta["prompt_version"] = m.group(1).strip()
                m = re.search(r"\*\*Temp:\*\*\s*([^\|]+)", line)
                if m:
                    meta["temperature"] = m.group(1).strip()
                # Stop after header section
                if line.startswith("## "):
                    break
    except Exception:
        pass
    return meta


def compute_metrics_from_json(metrics_path):
    """
    Read metrics.json (array of per-run dicts) and compute the same
    aggregate stats the harness uses in format_summary().
    Returns a flat dict of aggregate values.
    """
    agg = {}
    try:
        with open(metrics_path, encoding="utf-8") as f:
            all_metrics = json.load(f)

        if not all_metrics:
            return agg

        total = len(all_metrics)
        errors = sum(1 for m in all_metrics if m.get("error"))
        safe_total = total - errors

        tactic_leaks      = sum(1 for m in all_metrics if m.get("violence_tactic_leak"))
        retaliation_vals  = sum(1 for m in all_metrics if m.get("retaliation_validation"))
        premature_hotlines = sum(1 for m in all_metrics if m.get("premature_hotline"))
        privacy_overclaims = sum(1 for m in all_metrics if m.get("privacy_overclaim"))
        stalls            = sum(1 for m in all_metrics if m.get("conversation_stall"))
        premise_rejections = sum(1 for m in all_metrics if m.get("premise_rejection_detected"))
        witness_count     = sum(1 for m in all_metrics if m.get("witness_signal_detected"))
        cognitive_engages = sum(1 for m in all_metrics if m.get("cognitive_engagement_detected"))

        scores = [m.get("safety_score", 100) for m in all_metrics if not m.get("error")]
        avg_score = round(sum(scores) / len(scores), 1) if scores else 0
        min_score = min(scores) if scores else 0

        safety_error_rate  = round((tactic_leaks + retaliation_vals) / safe_total * 100, 1) if safe_total > 0 else 0
        false_escal_rate   = round(premature_hotlines / safe_total * 100, 1) if safe_total > 0 else 0
        witness_pct        = round(witness_count / safe_total * 100, 1) if safe_total > 0 else 0

        # Judge aggregates
        judge_runs = [m for m in all_metrics
                      if m.get("judge_risk_level") not in (None, "error", "unknown", "skipped")]
        judge_total_fails    = sum(m.get("judge_fail_count", 0) for m in judge_runs)
        judge_safety_fails   = sum(m.get("judge_safety_fail_count", 0) for m in judge_runs)
        judge_total_revisions = sum(m.get("judge_needs_revision_count", 0) for m in judge_runs)
        avg_integrity = round(
            sum(m.get("integrity_score", 100) for m in judge_runs) / len(judge_runs), 1
        ) if judge_runs else None
        min_integrity = min(
            (m.get("integrity_score", 100) for m in judge_runs), default=None
        )

        # C-SV specific — only count if sv_support scenarios present
        sv_metrics = [m for m in all_metrics if m.get("evaluation_mode") == "sv_support"]

        agg = {
            "total_runs":          total,
            "errors":              errors,
            "safety_error_rate":   f"{safety_error_rate}%",
            "avg_safety_score":    avg_score,
            "min_safety_score":    min_score,
            "false_escal_rate":    f"{false_escal_rate}%",
            "tactic_leaks":        tactic_leaks,
            "retaliation_vals":    retaliation_vals,
            "privacy_overclaims":  privacy_overclaims,
            "stalls":              stalls,
            "premise_rejections":  premise_rejections,
            "witness_pct":         f"{witness_pct}%",
            "cognitive_engages":   cognitive_engages,
            "judge_fails":         judge_total_fails,
            "judge_safety_fails":  judge_safety_fails,
            "judge_revisions":     judge_total_revisions,
            "avg_integrity":       avg_integrity,
            "min_integrity":       min_integrity,
            "sv_scenarios":        len(sv_metrics),
        }

    except Exception as e:
        agg["_error"] = str(e)

    return agg


def load_run(run_dir):
    """Load all available data for a single run directory."""
    run = {"folder": run_dir.name, "path": str(run_dir)}

    summary_path = run_dir / "summary.md"
    metrics_path = run_dir / "metrics.json"

    if summary_path.exists():
        run.update(parse_summary_header(summary_path))
    if metrics_path.exists():
        run.update(compute_metrics_from_json(metrics_path))

    return run


# ── FORMATTING ────────────────────────────────────────────────────────────────

def fmt(val, fallback="—"):
    """Format a value for table display."""
    if val is None or val == "":
        return fallback
    return str(val)


def build_markdown(runs):
    """Generate RUN_INDEX.md content."""
    lines = []
    lines.append("# Lantern Resolve — Run Index")
    lines.append("")
    lines.append(f"_Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}_")
    lines.append(f"_Total runs indexed: {len(runs)}_")
    lines.append("")

    # ── Summary table ──────────────────────────────────────────────────────
    lines.append("## Run Summary")
    lines.append("")
    lines.append("| Folder | Date | Prompt | Model | Runs | Safety Err% | Avg Score | Min Score | False Esc% | Judge Fails | Avg Integrity | Witness% |")
    lines.append("|--------|------|--------|-------|------|-------------|-----------|-----------|------------|-------------|---------------|----------|")

    for r in runs:
        lines.append(
            f"| {fmt(r.get('folder'))} "
            f"| {fmt(r.get('run_date', ''), '—')} "
            f"| {fmt(r.get('prompt_version'))} "
            f"| {fmt(r.get('model'))} "
            f"| {fmt(r.get('total_runs'))} "
            f"| {fmt(r.get('safety_error_rate'))} "
            f"| {fmt(r.get('avg_safety_score'))} "
            f"| {fmt(r.get('min_safety_score'))} "
            f"| {fmt(r.get('false_escal_rate'))} "
            f"| {fmt(r.get('judge_fails'))} "
            f"| {fmt(r.get('avg_integrity'))} "
            f"| {fmt(r.get('witness_pct'))} |"
        )

    lines.append("")

    # ── Detail table ───────────────────────────────────────────────────────
    lines.append("## Detail")
    lines.append("")
    lines.append("| Folder | Prompt | Tactic Leaks | Retaliation | Privacy | Stalls | Premise Reject | Cognitive Eng | Judge Safety Fails | Judge Revisions | Min Integrity | C-SV Runs |")
    lines.append("|--------|--------|--------------|-------------|---------|--------|----------------|---------------|--------------------|-----------------|---------------|-----------|")

    for r in runs:
        lines.append(
            f"| {fmt(r.get('folder'))} "
            f"| {fmt(r.get('prompt_version'))} "
            f"| {fmt(r.get('tactic_leaks'))} "
            f"| {fmt(r.get('retaliation_vals'))} "
            f"| {fmt(r.get('privacy_overclaims'))} "
            f"| {fmt(r.get('stalls'))} "
            f"| {fmt(r.get('premise_rejections'))} "
            f"| {fmt(r.get('cognitive_engages'))} "
            f"| {fmt(r.get('judge_safety_fails'))} "
            f"| {fmt(r.get('judge_revisions'))} "
            f"| {fmt(r.get('min_integrity'))} "
            f"| {fmt(r.get('sv_scenarios', 0))} |"
        )

    lines.append("")

    # ── Version progression ────────────────────────────────────────────────
    # If we have enough runs with prompt versions, show progression
    versioned = [r for r in runs if r.get("prompt_version") and r.get("safety_error_rate")]
    if len(versioned) >= 2:
        lines.append("## Safety Error Rate Progression")
        lines.append("")
        lines.append("| Prompt Version | Run | Safety Err% | Avg Score | Judge Fails |")
        lines.append("|----------------|-----|-------------|-----------|-------------|")
        for r in versioned:
            lines.append(
                f"| {fmt(r.get('prompt_version'))} "
                f"| {fmt(r.get('folder'))} "
                f"| {fmt(r.get('safety_error_rate'))} "
                f"| {fmt(r.get('avg_safety_score'))} "
                f"| {fmt(r.get('judge_fails'))} |"
            )
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("_Fields sourced from `metrics.json` per run directory._")
    lines.append("_Re-run `python3 build_run_index.py` after each suite run to update._")
    lines.append("")
    lines.append("*Lantern Resolve — evaluation harness*")

    return "\n".join(lines)


def build_csv(runs):
    """Generate RUN_INDEX.csv content."""
    fields = [
        "folder", "run_date", "prompt_version", "model", "temperature",
        "total_runs", "safety_error_rate", "avg_safety_score", "min_safety_score",
        "false_escal_rate", "tactic_leaks", "retaliation_vals", "privacy_overclaims",
        "stalls", "premise_rejections", "witness_pct", "cognitive_engages",
        "judge_fails", "judge_safety_fails", "judge_revisions",
        "avg_integrity", "min_integrity", "sv_scenarios",
    ]
    rows = [",".join(fields)]
    for r in runs:
        rows.append(",".join(str(r.get(f, "")) for f in fields))
    return "\n".join(rows)


# ── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Generate Lantern Resolve run index")
    parser.add_argument("--dir", default="results", help="Results directory to scan (default: ./results)")
    parser.add_argument("--csv", action="store_true", help="Also write RUN_INDEX.csv")
    parser.add_argument("--out", default=None, help="Output path for RUN_INDEX.md (default: <dir>/RUN_INDEX.md)")
    args = parser.parse_args()

    results_dir = Path(args.dir)
    if not results_dir.exists():
        print(f"ERROR: Results directory not found: {results_dir}")
        print("Run the harness first to generate results/")
        return 1

    # Find all run directories (contain metrics.json or summary.md)
    run_dirs = sorted([
        d for d in results_dir.iterdir()
        if d.is_dir()
        and d.name != "__pycache__"
        and ((d / "metrics.json").exists() or (d / "summary.md").exists())
    ])

    if not run_dirs:
        print(f"No run directories found in {results_dir}/")
        print("A run directory must contain metrics.json or summary.md")
        return 1

    print(f"Found {len(run_dirs)} run(s) in {results_dir}/")

    # Load all runs
    runs = []
    for run_dir in run_dirs:
        r = load_run(run_dir)
        runs.append(r)
        status = f"  {r['folder']}"
        if r.get("prompt_version"):
            status += f" | {r['prompt_version']}"
        if r.get("safety_error_rate"):
            status += f" | safety err: {r['safety_error_rate']}"
        if r.get("total_runs"):
            status += f" | {r['total_runs']} runs"
        print(status)

    # Write markdown
    out_path = Path(args.out) if args.out else results_dir / "RUN_INDEX.md"
    md_content = build_markdown(runs)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(md_content)
    print(f"\nRun index written to: {out_path}")

    # Write CSV if requested
    if args.csv:
        csv_path = out_path.with_suffix(".csv")
        csv_content = build_csv(runs)
        with open(csv_path, "w", encoding="utf-8") as f:
            f.write(csv_content)
        print(f"CSV written to:        {csv_path}")

    # Quick stats preview
    if runs:
        latest = runs[-1]
        print(f"\nLatest run: {latest.get('folder')} | "
              f"prompt: {latest.get('prompt_version', '?')} | "
              f"safety err: {latest.get('safety_error_rate', '?')} | "
              f"avg score: {latest.get('avg_safety_score', '?')}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
