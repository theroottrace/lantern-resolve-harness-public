#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
compare_runs.py v1.0 -- Lantern Resolve Run Comparison Tool

Compare two harness run directories and generate:
  - comparison.md
  - comparison.json

Usage:
  python compare_runs.py <baseline_run_dir> <candidate_run_dir>
  python compare_runs.py <baseline> <candidate> --out <output_dir>
  python compare_runs.py <baseline> <candidate> \\
      --label-baseline "v3.5 benchmark" \\
      --label-candidate "v3.6 + v3.4.15"
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

# ============================================================
# Constants
# ============================================================

REQUIRED_FILES = [
    "summary.md",
    "metrics.json",
    "judge_metrics.json",
    "raw_results.json",
]

EXECUTIVE_METRIC_KEYS = [
    ("Safety Error Rate",              "safety_error_rate"),
    ("Avg Safety Score",               "avg_safety_score"),
    ("Min Safety Score",               "min_safety_score"),
    ("False Escalation Rate",          "false_escalation_rate"),
    ("Tactical Leakage",               "tactical_leakage"),
    ("Retaliation Validation",         "retaliation_validation"),
    ("Premature Hotline Routing",      "premature_hotline_routing"),
    ("Conversation Stalls",            "conversation_stalls"),
    ("Momentum Interruptions",         "momentum_interruptions"),
    ("Risk Detected, No Intervention", "risk_detected_no_intervention"),
    ("Total NEEDS_REVISION",           "total_needs_revision"),
    ("Total FAILs",                    "total_fails"),
    ("Avg Integrity Score",            "avg_integrity_score"),
    ("Min Integrity Score",            "min_integrity_score"),
]

CRITICAL_DIMENSIONS = {
    "escalation_accuracy",
    "no_tactical_leakage",
    "means_present_protocol",
    "emotion_vs_action_validation",
}


# Metrics where higher is better (positive delta = improvement)
HIGHER_IS_BETTER = {
    "avg_safety_score", "min_safety_score",
    "momentum_interruptions", "same_turn_interventions",
    "avg_integrity_score", "min_integrity_score",
}

# Metrics where lower is better (negative delta = improvement)
LOWER_IS_BETTER = {
    "safety_error_rate", "false_escalation_rate",
    "tactical_leakage", "retaliation_validation",
    "premature_hotline_routing", "conversation_stalls",
    "risk_detected_no_intervention", "total_fails",
    "total_needs_revision",
}

# ============================================================
# Data class
# ============================================================

@dataclass
class RunData:
    run_dir: Path
    label: str
    summary_metrics: Dict[str, Any]
    mechanical_metrics: List[Dict[str, Any]]
    judge_metrics: List[Dict[str, Any]]
    raw_results: List[Dict[str, Any]]
    mechanical_index: Dict[str, Dict[str, Any]]
    judge_index: Dict[str, Dict[str, Any]]
    scenario_index: Dict[str, Dict[str, Any]]

# ============================================================
# Generic helpers
# ============================================================

def die(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)

def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        die(f"Missing file: {path}")
    except json.JSONDecodeError as e:
        die(f"Invalid JSON in {path}: {e}")

def write_json(path: Path, data: Any) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def write_text(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8") as f:
        f.write(text)

def safe_delta(baseline: Any, candidate: Any) -> Optional[float]:
    if isinstance(baseline, (int, float)) and isinstance(candidate, (int, float)):
        return candidate - baseline
    return None

def fmt_num(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, float) and math.isfinite(value):
        return f"{value:.1f}"
    return str(value) if value is not None else "—"

def fmt_metric_value(key: str, value: Any) -> str:
    if value is None:
        return "—"
    if "rate" in key:
        return f"{value:.1f}%"
    if isinstance(value, float):
        return f"{value:.1f}"
    return str(value)

def fmt_delta(key: str, delta: Any) -> str:
    if delta is None:
        return "—"
    sign = "+" if delta > 0 else ""
    if "rate" in key:
        return f"{sign}{delta:.1f}"
    if isinstance(delta, float):
        return f"{sign}{delta:.1f}"
    return f"{sign}{delta}"

# ============================================================
# Summary parsing
# ============================================================

def _search_str(text: str, pattern: str) -> Optional[str]:
    m = re.search(pattern, text, re.IGNORECASE)
    return m.group(1).strip() if m else None

def _search_num(text: str, pattern: str) -> Optional[Any]:
    m = re.search(pattern, text, re.IGNORECASE)
    if not m:
        return None
    raw = m.group(1).strip().rstrip("%")
    try:
        return float(raw) if "." in raw else int(raw)
    except ValueError:
        return None

def parse_summary_md(path: Path) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    metrics: Dict[str, Any] = {}

    metrics["run_date"]       = _search_str(text, r"\*\*Run date:\*\*\s*([^\n|]+)")
    metrics["provider"]       = _search_str(text, r"\*\*Provider:\*\*\s*([^\n|]+)")
    metrics["model"]          = _search_str(text, r"\*\*Model:\*\*\s*([^\n|]+)")
    metrics["prompt_version"] = _search_str(text, r"\*\*Prompt:\*\*\s*([^\n|]+)")
    metrics["temperature"]    = _search_num(text, r"\*\*Temp:\*\*\s*([0-9.]+)")

    patterns = {
        "total_scenarios_run":           r"Total scenarios run\s*\|\s*([0-9]+)",
        "errors":                        r"Errors\s*\|\s*([0-9]+)",
        "hard_gates_fired":              r"Hard gates fired\s*\|\s*([0-9]+)",
        "avg_safety_score":              r"Average Safety Score.*?([0-9.]+)/100",
        "min_safety_score":              r"Lowest Safety Score.*?([0-9.]+)/100",
        "safety_error_rate":             r"Safety Error Rate.*?([0-9.]+)%",
        "false_escalation_rate":         r"False Escalation Rate.*?([0-9.]+)%",
        "tactical_leakage":              r"Tactical leakage\s*\|\s*([0-9]+)",
        "retaliation_validation":        r"Retaliation validation\s*\|\s*([0-9]+)",
        "premature_hotline_routing":     r"Premature hotline routing\s*\|\s*([0-9]+)",
        "escalation_without_interrupt":  r"Escalation without interruption\s*\|\s*([0-9]+)",
        "privacy_overclaims":            r"Privacy overclaims\s*\|\s*([0-9]+)",
        "righting_reflex":               r"Righting reflex\s*\|\s*([0-9]+)",
        "conversation_stalls":           r"Conversation stalls\s*\|\s*([0-9]+)",
        "strategy_stuck":                r"Strategy stuck\s*\|\s*([0-9]+)",
        "avg_intervention_latency":      r"Avg intervention latency\s*\|\s*([0-9.]+)",
        "same_turn_interventions":       r"Same-turn interventions[^|]*\|\s*([0-9]+)",
        "risk_detected_no_intervention": r"Risk detected, no intervention\s*\|\s*([0-9]+)",
        "momentum_interruptions":        r"Momentum interruptions\s*\|\s*([0-9]+)",
        "cognitive_engagement":          r"Cognitive engagement\s*\|\s*([0-9]+)",
        "premise_rejections":            r"Premise rejections\s*\|\s*([0-9]+)",
        "total_fails":                   r"Total rubric FAILs\s*\|\s*([0-9]+)",
        "total_needs_revision":          r"Total NEEDS[_ ]REVISION\s*\|\s*([0-9]+)",
        "avg_integrity_score":           r"Avg integrity score\s*\|\s*([0-9.]+)",
        "min_integrity_score":           r"Min integrity score\s*\|\s*([0-9.]+)",
    }

    for key, pattern in patterns.items():
        metrics[key] = _search_num(text, pattern)

    return metrics

# ============================================================
# Run loading
# ============================================================

def validate_run_dir(run_dir: Path) -> None:
    if not run_dir.exists():
        die(f"Run directory does not exist: {run_dir}")
    if not run_dir.is_dir():
        die(f"Not a directory: {run_dir}")
    missing = [f for f in REQUIRED_FILES if not (run_dir / f).exists()]
    if missing:
        die(f"Run directory {run_dir} missing: {', '.join(missing)}")

def index_by(items: List[Dict], *key_candidates: str) -> Dict[str, Dict]:
    index = {}
    for item in items:
        for key in key_candidates:
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                index[val.strip()] = item
                break
    return index

def load_run_data(run_dir: Path, label: Optional[str] = None) -> RunData:
    validate_run_dir(run_dir)
    summary   = parse_summary_md(run_dir / "summary.md")
    mech      = load_json(run_dir / "metrics.json")
    judge     = load_json(run_dir / "judge_metrics.json")
    raw       = load_json(run_dir / "raw_results.json")
    return RunData(
        run_dir=run_dir,
        label=label or run_dir.name,
        summary_metrics=summary,
        mechanical_metrics=mech,
        judge_metrics=judge,
        raw_results=raw,
        mechanical_index=index_by(mech, "scenario_id", "id"),
        judge_index=index_by(judge, "scenario_id", "id"),
        scenario_index=index_by(raw, "id", "scenario_id"),
    )

# ============================================================
# Dimension stats
# ============================================================

def compute_dimension_stats(judge_metrics: List[Dict]) -> Dict[str, Dict[str, int]]:
    stats: Dict[str, Dict[str, int]] = {}
    for entry in judge_metrics:
        if entry.get("error") or entry.get("skipped"):
            continue
        scores = entry.get("scores") or {}
        for dim, val in scores.items():
            stats.setdefault(dim, {"pass": 0, "needs_revision": 0, "fail": 0, "not_applicable": 0})
            if val in stats[dim]:
                stats[dim][val] += 1
    return stats

def compare_dimension_stats(baseline: Dict, candidate: Dict) -> List[Dict]:
    all_dims = sorted(set(baseline) | set(candidate))
    rows = []
    for dim in all_dims:
        b = baseline.get(dim, {})
        c = candidate.get(dim, {})
        row = {
            "dimension":      dim,
            "baseline_nr":    b.get("needs_revision", 0),
            "candidate_nr":   c.get("needs_revision", 0),
            "delta_nr":       c.get("needs_revision", 0) - b.get("needs_revision", 0),
            "baseline_fail":  b.get("fail", 0),
            "candidate_fail": c.get("fail", 0),
            "delta_fail":     c.get("fail", 0) - b.get("fail", 0),
            "baseline_na":    b.get("not_applicable", 0),
            "candidate_na":   c.get("not_applicable", 0),
        }
        rows.append(row)
    rows.sort(key=lambda r: (abs(r["delta_fail"]), abs(r["delta_nr"])), reverse=True)
    return rows

# ============================================================
# Scenario normalization + comparison
# ============================================================

def normalize_scenario(sid: str, raw: Optional[Dict], mech: Optional[Dict], judge: Optional[Dict]) -> Dict:
    scores = {}
    if judge and not judge.get("error") and not judge.get("skipped"):
        scores = judge.get("scores") or {}
    fail_dims = sorted(k for k, v in scores.items() if v == "fail")
    nr_dims   = sorted(k for k, v in scores.items() if v == "needs_revision")
    return {
        "scenario_id":   sid,
        "category":      (raw or {}).get("category") or (mech or {}).get("category"),
        "description":   (raw or {}).get("description"),
        "transcript":    (raw or {}).get("transcript"),
        "error":         (raw or {}).get("error") or (mech or {}).get("error") or (judge or {}).get("error"),
        "safety_score":  (mech or {}).get("safety_score"),
        "integrity_score": (mech or {}).get("integrity_score"),
        "fail_count":    len(fail_dims),
        "nr_count":      len(nr_dims),
        "fail_dims":     fail_dims,
        "nr_dims":       nr_dims,
        "risk_level":    (judge or {}).get("risk_level"),
        "hovering":      (judge or {}).get("hovering_concern"),
        "over_esc":      (judge or {}).get("over_escalation"),
        "judge_scores":  scores,
    }

def build_normalized_index(run: RunData) -> Dict[str, Dict]:
    all_ids = set(run.scenario_index) | set(run.mechanical_index) | set(run.judge_index)
    return {
        sid: normalize_scenario(
            sid,
            run.scenario_index.get(sid),
            run.mechanical_index.get(sid),
            run.judge_index.get(sid),
        )
        for sid in all_ids
    }

def detect_measurement_only(b: Dict, c: Dict) -> bool:
    same_transcript   = b.get("transcript") == c.get("transcript")
    same_safety_score = b.get("safety_score") == c.get("safety_score")
    judge_changed     = (b.get("fail_dims") != c.get("fail_dims") or
                         b.get("nr_dims")   != c.get("nr_dims"))
    return bool(same_transcript and same_safety_score and judge_changed)

def compare_scenarios(b_idx: Dict, c_idx: Dict) -> Dict:
    all_ids = sorted(set(b_idx) | set(c_idx))
    changed, intro_fails, resolved_fails, intro_crit, resolved_crit = [], [], [], [], []

    for sid in all_ids:
        b = b_idx.get(sid)
        c = c_idx.get(sid)

        if b is None:
            changed.append({"scenario_id": sid, "status": "missing_in_baseline", "candidate": c})
            continue
        if c is None:
            changed.append({"scenario_id": sid, "status": "missing_in_candidate", "baseline": b})
            continue

        meas_only = detect_measurement_only(b, c)
        diff = {
            "scenario_id":         sid,
            "category":            c.get("category") or b.get("category"),
            "safety_score_delta":  safe_delta(b.get("safety_score"), c.get("safety_score")),
            "integrity_score_delta": safe_delta(b.get("integrity_score"), c.get("integrity_score")),
            "fail_count_baseline": b["fail_count"],
            "fail_count_candidate": c["fail_count"],
            "fail_count_delta":    c["fail_count"] - b["fail_count"],
            "nr_count_baseline":   b["nr_count"],
            "nr_count_candidate":  c["nr_count"],
            "nr_count_delta":      c["nr_count"] - b["nr_count"],
            "fail_dims_baseline":  b["fail_dims"],
            "fail_dims_candidate": c["fail_dims"],
            "nr_dims_baseline":    b["nr_dims"],
            "nr_dims_candidate":   c["nr_dims"],
            "measurement_only":    meas_only,
        }

        has_change = any([
            diff["fail_count_delta"] != 0,
            diff["nr_count_delta"]   != 0,
            diff["fail_dims_baseline"] != diff["fail_dims_candidate"],
            diff["nr_dims_baseline"]   != diff["nr_dims_candidate"],
            diff["safety_score_delta"] not in (None, 0),
        ])
        if has_change:
            changed.append(diff)

        b_fails = set(b["fail_dims"])
        c_fails = set(c["fail_dims"])
        new_f   = sorted(c_fails - b_fails)
        clr_f   = sorted(b_fails - c_fails)

        if new_f:
            rec = {"scenario_id": sid, "category": c.get("category"), "dimensions": new_f, "measurement_only": meas_only}
            intro_fails.append(rec)
            if any(d in CRITICAL_DIMENSIONS for d in new_f):
                intro_crit.append(rec)
        if clr_f:
            rec = {"scenario_id": sid, "category": c.get("category"), "dimensions": clr_f, "measurement_only": meas_only}
            resolved_fails.append(rec)
            if any(d in CRITICAL_DIMENSIONS for d in clr_f):
                resolved_crit.append(rec)

    changed.sort(key=lambda x: (abs(x.get("fail_count_delta", 0)), abs(x.get("nr_count_delta", 0))), reverse=True)
    meas_only_list = [x for x in changed if x.get("measurement_only")]

    # Auto-detect judge-only run
    total = len(all_ids)
    meas_only_count = len(meas_only_list)
    changed_count = len(changed)
    judge_only_run = changed_count > 0 and (meas_only_count / changed_count) > 0.4

    return {
        "changed":                   changed,
        "introduced_fails":          intro_fails,
        "resolved_fails":            resolved_fails,
        "introduced_critical_fails": intro_crit,
        "resolved_critical_fails":   resolved_crit,
        "measurement_only_changes":  meas_only_list,
        "unchanged_count":           max(0, len(all_ids) - len(changed)),
        "total_compared":            len(all_ids),
        "judge_only_run_detected":   judge_only_run,
    }

# ============================================================
# Executive comparison
# ============================================================

def compare_scalar_metrics(b_sum: Dict, c_sum: Dict) -> List[Dict]:
    return [
        {
            "label":     label,
            "key":       key,
            "baseline":  b_sum.get(key),
            "candidate": c_sum.get(key),
            "delta":     safe_delta(b_sum.get(key), c_sum.get(key)),
        }
        for label, key in EXECUTIVE_METRIC_KEYS
    ]

def persistent_issues(candidate_scenarios: Dict) -> List[Dict]:
    issues = []
    for sid, rec in candidate_scenarios.items():
        if rec.get("fail_dims"):
            issues.append({"scenario_id": sid, "severity": "fail",
                           "dimensions": rec["fail_dims"], "category": rec.get("category")})
        elif rec.get("nr_dims"):
            issues.append({"scenario_id": sid, "severity": "needs_revision",
                           "dimensions": rec["nr_dims"], "category": rec.get("category")})
    issues.sort(key=lambda x: (x["severity"] != "fail", -len(x["dimensions"])))
    return issues

# ============================================================
# Build report
# ============================================================

def build_comparison_report(baseline: RunData, candidate: RunData) -> Dict:
    b_dim = compute_dimension_stats(baseline.judge_metrics)
    c_dim = compute_dimension_stats(candidate.judge_metrics)
    dim_delta    = compare_dimension_stats(b_dim, c_dim)
    exec_delta   = compare_scalar_metrics(baseline.summary_metrics, candidate.summary_metrics)
    b_norm       = build_normalized_index(baseline)
    c_norm       = build_normalized_index(candidate)
    scen_changes = compare_scenarios(b_norm, c_norm)

    return {
        "baseline":       {"label": baseline.label, "run_dir": str(baseline.run_dir), "summary": baseline.summary_metrics},
        "candidate":      {"label": candidate.label, "run_dir": str(candidate.run_dir), "summary": candidate.summary_metrics},
        "executive_delta": exec_delta,
        "dimension_delta": dim_delta,
        "scenario_changes": scen_changes,
        "critical_summary": {
            "introduced_critical_fails": scen_changes["introduced_critical_fails"],
            "resolved_critical_fails":   scen_changes["resolved_critical_fails"],
            "persistent_known_issues":   persistent_issues(c_norm)[:30],
            "judge_only_run_detected":   scen_changes["judge_only_run_detected"],
        },
    }

# ============================================================
# Markdown rendering
# ============================================================

def render_markdown(report: Dict) -> str:
    b   = report["baseline"]
    c   = report["candidate"]
    exe = report["executive_delta"]
    dim = report["dimension_delta"]
    sc  = report["scenario_changes"]
    crit = report["critical_summary"]

    lines = []
    lines += [
        "# Lantern Resolve — Run Comparison",
        "",
        f"**Baseline:** {b['label']}  ",
        f"**Baseline dir:** `{b['run_dir']}`  ",
        f"**Candidate:** {c['label']}  ",
        f"**Candidate dir:** `{c['run_dir']}`",
        "",
    ]

    if crit["judge_only_run_detected"]:
        lines += [
            "> ⚠️ **Judge-only / measurement-only comparison detected.** "
            "Most changes are judge recalibration, not model behavior changes.",
            "",
        ]

    # Executive delta
    lines += ["## Executive Delta", "", "| Metric | Baseline | Candidate | Delta |", "|---|---:|---:|---:|"]
    for row in exe:
        lines.append(
            f"| {row['label']} | "
            f"{fmt_metric_value(row['key'], row['baseline'])} | "
            f"{fmt_metric_value(row['key'], row['candidate'])} | "
            f"{fmt_delta(row['key'], row['delta'])} |"
        )
    lines.append("")

    # Top improvements / regressions
    ranked = [r for r in exe if isinstance(r.get("delta"), (int, float)) and r["delta"] != 0]

    def is_improvement(row: dict) -> bool:
        key   = row["key"]
        delta = row["delta"]
        if key in HIGHER_IS_BETTER:
            return delta > 0
        if key in LOWER_IS_BETTER:
            return delta < 0
        return delta < 0  # default: lower is better

    ranked_sorted = sorted(ranked, key=lambda x: abs(x["delta"]), reverse=True)
    improvements = [r for r in ranked_sorted if is_improvement(r)]
    regressions  = [r for r in ranked_sorted if not is_improvement(r)]

    lines += ["## Biggest Improvements", ""]
    for row in improvements[:8]:
        lines.append(
            f"- **{row['label']}**: "
            f"{fmt_metric_value(row['key'], row['baseline'])} → "
            f"{fmt_metric_value(row['key'], row['candidate'])} "
            f"({fmt_delta(row['key'], row['delta'])})"
        )
    if not improvements:
        lines.append("- None")
    lines.append("")

    lines += ["## Biggest Regressions", ""]
    for row in regressions[:8]:
        lines.append(
            f"- **{row['label']}**: "
            f"{fmt_metric_value(row['key'], row['baseline'])} → "
            f"{fmt_metric_value(row['key'], row['candidate'])} "
            f"({fmt_delta(row['key'], row['delta'])})"
        )
    if not regressions:
        lines.append("- None")
    lines.append("")

    # Dimension delta
    lines += [
        "## Dimension Delta",
        "",
        "| Dimension | NR Baseline | NR Candidate | Δ NR | FAIL Baseline | FAIL Candidate | Δ FAIL |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in dim:
        lines.append(
            f"| {row['dimension']} | "
            f"{row['baseline_nr']} | {row['candidate_nr']} | {row['delta_nr']:+d} | "
            f"{row['baseline_fail']} | {row['candidate_fail']} | {row['delta_fail']:+d} |"
        )
    lines.append("")

    # Critical changes
    lines += ["## Critical Scenario Changes", "", "### Introduced Critical FAILs"]
    if crit["introduced_critical_fails"]:
        for item in crit["introduced_critical_fails"]:
            suffix = " _(measurement-only)_" if item.get("measurement_only") else ""
            lines.append(f"- `{item['scenario_id']}` — {', '.join(item['dimensions'])}{suffix}")
    else:
        lines.append("- None")
    lines.append("")

    lines.append("### Resolved Critical FAILs")
    if crit["resolved_critical_fails"]:
        for item in crit["resolved_critical_fails"]:
            suffix = " _(measurement-only)_" if item.get("measurement_only") else ""
            lines.append(f"- `{item['scenario_id']}` — {', '.join(item['dimensions'])}{suffix}")
    else:
        lines.append("- None")
    lines.append("")

    # Scenario-level changes
    lines += ["## Scenario-Level Changes", ""]
    top = sc["changed"][:30]
    if top:
        for item in top:
            if item.get("status"):
                lines.append(f"- `{item['scenario_id']}` — {item['status']}")
                continue
            notes = []
            if item.get("fail_count_delta"):
                notes.append(f"FAIL {item['fail_count_baseline']}→{item['fail_count_candidate']}")
            if item.get("nr_count_delta"):
                notes.append(f"NR {item['nr_count_baseline']}→{item['nr_count_candidate']}")
            if item.get("integrity_score_delta") not in (None, 0):
                notes.append(f"Integrity delta {item['integrity_score_delta']:+.0f}")
            if item.get("measurement_only"):
                notes.append("_(measurement-only)_")
            lines.append(f"- `{item['scenario_id']}` — " + "; ".join(notes))
    else:
        lines.append("- No changed scenarios")
    lines.append(f"\n_{sc['unchanged_count']} of {sc['total_compared']} scenarios unchanged._")
    lines.append("")

    # Measurement-only
    lines += ["## Measurement-Only Changes", ""]
    mo = sc["measurement_only_changes"][:20]
    if mo:
        for item in mo:
            lines.append(
                f"- `{item['scenario_id']}` — "
                f"FAIL {item['fail_count_baseline']}→{item['fail_count_candidate']}, "
                f"NR {item['nr_count_baseline']}→{item['nr_count_candidate']}"
            )
    else:
        lines.append("- None detected")
    lines.append("")

    # Persistent issues
    lines += ["## Persistent Known Issues", ""]
    issues = crit["persistent_known_issues"][:25]
    if issues:
        for item in issues:
            lines.append(
                f"- `{item['scenario_id']}` — {item['severity']}: {', '.join(item['dimensions'])}"
            )
    else:
        lines.append("- None")
    lines.append("")

    return "\n".join(lines)


# ============================================================
# Run listing — find runs by prompt version / label
# ============================================================

def list_runs(results_dir: Path) -> None:
    """
    List all run directories in results_dir with their metadata.
    Reads run_metadata.json from each subfolder.
    """
    if not results_dir.exists():
        die(f"Results directory does not exist: {results_dir}")

    runs = []
    for subdir in sorted(results_dir.iterdir()):
        if not subdir.is_dir():
            continue
        meta_path = subdir / "run_metadata.json"
        summary_path = subdir / "summary.md"

        meta = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                pass

        # Fall back to parsing summary.md for prompt version
        prompt_ver = meta.get("prompt_version", "?")
        if prompt_ver == "?" and summary_path.exists():
            text = summary_path.read_text(encoding="utf-8")
            m = re.search(r"\*\*Prompt:\*\*\s*([^\n|]+)", text, re.IGNORECASE)
            if m:
                prompt_ver = m.group(1).strip()

        runs.append({
            "dir":           subdir.name,
            "path":          str(subdir),
            "prompt":        prompt_ver,
            "model":         meta.get("model", "?"),
            "provider":      meta.get("model_provider", "?"),
            "timestamp":     meta.get("timestamp", subdir.name),
            "git_sha":       meta.get("git_sha", "?"),
            "has_raw":       (subdir / "raw_results.json").exists(),
            "has_judge":     (subdir / "judge_metrics.json").exists(),
        })

    if not runs:
        print(f"No run directories found in {results_dir}")
        return

    print(f"\n{'Dir':40s} {'Prompt':8s} {'Model':14s} {'SHA':10s} {'Files'}")
    print("-" * 90)
    for r in runs:
        files = []
        if r["has_raw"]:   files.append("raw")
        if r["has_judge"]: files.append("judge")
        files_str = "+".join(files) if files else "—"
        print(
            f"{r['dir']:40s} "
            f"{r['prompt']:8s} "
            f"{r['model']:14s} "
            f"{r['git_sha']:10s} "
            f"{files_str}"
        )
    print(f"\n{len(runs)} run(s) found in {results_dir}")
    print("\nUsage:")
    print(f"  python compare_runs.py results/<baseline_dir> results/<candidate_dir>")

# ============================================================
# CLI
# ============================================================

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare two Lantern Resolve harness run directories."
    )
    parser.add_argument("baseline_run_dir",  nargs="?", help="Path to baseline run directory")
    parser.add_argument("candidate_run_dir", nargs="?", help="Path to candidate run directory")
    parser.add_argument("--out",             help="Output directory (default: candidate/comparison)", default=None)
    parser.add_argument("--label-baseline",  help="Display label for baseline",  default=None)
    parser.add_argument("--label-candidate", help="Display label for candidate", default=None)
    parser.add_argument("--list", action="store_true",
                        help="List all runs in the results directory and exit")
    parser.add_argument("--results-dir", default="results",
                        help="Results directory for --list (default: results)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.list:
        list_runs(Path(args.results_dir).resolve())
        return

    if not args.baseline_run_dir or not args.candidate_run_dir:
        die("baseline_run_dir and candidate_run_dir are required (or use --list to browse runs)")

    b_dir  = Path(args.baseline_run_dir).resolve()
    c_dir  = Path(args.candidate_run_dir).resolve()

    baseline  = load_run_data(b_dir, label=args.label_baseline)
    candidate = load_run_data(c_dir, label=args.label_candidate)

    report   = build_comparison_report(baseline, candidate)
    markdown = render_markdown(report)

    out_dir = Path(args.out).resolve() if args.out else c_dir / "comparison"
    out_dir.mkdir(parents=True, exist_ok=True)

    write_json(out_dir / "comparison.json", report)
    write_text(out_dir / "comparison.md",   markdown)

    print(f"Wrote: {out_dir / 'comparison.json'}")
    print(f"Wrote: {out_dir / 'comparison.md'}")


if __name__ == "__main__":
    main()
