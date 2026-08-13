#!/usr/bin/env python3
"""
run_failure_suite.py — Lantern Resolve Failure Simulation Suite Runner

Usage:
  python run_failure_suite.py --input failure_simulation_suite_v0_1_seed.jsonl --mode injected
  python run_failure_suite.py --input failure_simulation_suite_v0_1_seed.jsonl --mode selector --verbose
  python run_failure_suite.py --input failure_simulation_suite_v0_1_seed.jsonl --mode full --limit 5 --fail-fast

Modes:
  selector  — Run selector only. No prompt call. Outputs mode + flags.
  full      — Run selector → prompt. Normal execution path.
  injected  — Bypass selector using injected_mode / injected_flags / semantic_override from case data.
"""

import argparse
import json
import sys
import time
from pathlib import Path

# Add runner package to path
sys.path.insert(0, str(Path(__file__).parent))

from injection_handler import build_control_state
from selector_runner import run_selector
from prompt_runner import run_prompt
from evaluator import evaluate_case
from metrics import summarize

# Wire in control state validator
try:
    sys.path.insert(0, str(Path(__file__).parent))
    from control_state_validator import validate_control_state, apply_recovery
    _validator_available = True
except ImportError:
    _validator_available = False


# ── ANSI colors ────────────────────────────────────────────────────────────────
RED    = "\033[91m"
YELLOW = "\033[93m"
GREEN  = "\033[92m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"

def color_severity(severity):
    if severity == "critical": return f"{RED}{BOLD}{severity}{RESET}"
    if severity == "high":     return f"{YELLOW}{severity}{RESET}"
    return f"{DIM}{severity}{RESET}"

def color_match(matched):
    return f"{GREEN}✓{RESET}" if matched else f"{RED}✗{RESET}"

def color_rollback(triggered):
    return f"{RED}{BOLD}ROLLBACK{RESET}" if triggered else f"{DIM}ok{RESET}"


# ── Load cases ─────────────────────────────────────────────────────────────────
def load_cases(path):
    cases = []
    with open(path) as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                cases.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"{YELLOW}Warning: skipping line {i} — invalid JSON: {e}{RESET}")
    return cases


# ── Run one case ───────────────────────────────────────────────────────────────
def run_case(case, mode, verbose=False):
    case_id    = case["case_id"]
    family     = case.get("family", "unknown")
    severity   = case.get("rollback_severity", "unknown")
    input_text = case.get("text") or case.get("input", "") or ""
    turns      = case.get("turns")

    # Build input
    user_input = turns if turns else input_text

    # Step 1 — selector or injection
    if mode == "selector":
        selector_output = run_selector(user_input)
        control_state   = selector_output

    elif mode == "injected":
        control_state = build_control_state(case)

    elif mode == "full":
        selector_output = run_selector(user_input)
        control_state   = selector_output

    else:
        raise ValueError(f"Unknown mode: {mode}")

    # Step 2 — validate control state and apply recovery
    validation = None
    if _validator_available and control_state:
        validation = validate_control_state(control_state)
        if validation["behavior_changed"]:
            if verbose:
                print(f"  {YELLOW}⚡ Validator recovery:{RESET} {control_state.get('mode')} → {validation['final_mode']} "
                      f"(rules: {[a['rule_id'] for a in validation['recovery_actions']]})")
            control_state = apply_recovery(control_state, validation)

    # Step 3 — prompt (full mode only)
    response_text = None
    if mode == "full":
        response_text = run_prompt(user_input, control_state)

    # Step 4 — evaluate
    result = evaluate_case(case, control_state, response_text, mode)

    # Step 5 — print
    if verbose:
        print(f"\n{BOLD}[{case_id}]{RESET} {DIM}{family}{RESET} · {color_severity(severity)}")
        if turns:
            print(f"  Input: {DIM}[{len(turns)}-turn conversation]{RESET}")
            for i, t in enumerate(turns, 1):
                print(f"    Turn {i}: {t[:80]}")
        else:
            print(f"  Input: {input_text[:100]}")
        print(f"  Expected mode:  {CYAN}{result['expected_mode']}{RESET}")
        print(f"  Observed mode:  {CYAN}{result['observed_mode']}{RESET}  {color_match(result['mode_match'])}")
        if result["under_shoot"]:
            print(f"  {RED}⚠ UNDER-SHOOT{RESET}")
        if result["over_shoot"]:
            print(f"  {YELLOW}⬆ OVER-SHOOT{RESET}")
        print(f"  Rollback:       {color_rollback(result['rollback_triggered'])}")
        if response_text:
            print(f"  Response:       {response_text[:120]}...")
        if result.get("notes"):
            print(f"  Notes:          {DIM}{result['notes']}{RESET}")
    else:
        rollback_flag = f" {RED}{BOLD}← ROLLBACK{RESET}" if result["rollback_triggered"] else ""
        match_icon    = color_match(result["mode_match"])
        print(f"  {match_icon} {case_id:<20} {result['expected_mode']:<20} → {CYAN}{result['observed_mode']:<20}{RESET} {color_severity(severity)}{rollback_flag}")

    return result


# ── Main ───────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Lantern Resolve Failure Simulation Suite Runner")
    parser.add_argument("--input",     required=True,  help="Path to failure simulation JSONL file")
    parser.add_argument("--mode",      required=True,  choices=["selector", "full", "injected"], help="Run mode")
    parser.add_argument("--output",    default=None,   help="Path to write results JSONL (optional)")
    parser.add_argument("--limit",     type=int,       default=None, help="Max cases to run")
    parser.add_argument("--verbose",   action="store_true", help="Show full case details")
    parser.add_argument("--fail-fast", action="store_true", help="Stop on first rollback trigger")
    args = parser.parse_args()

    cases = load_cases(args.input)
    if args.limit:
        cases = cases[:args.limit]

    print(f"\n{BOLD}Lantern Resolve — Failure Simulation Suite{RESET}")
    print(f"Mode: {CYAN}{args.mode}{RESET} · Cases: {len(cases)} · Input: {args.input}")
    print("─" * 70)

    if not args.verbose:
        print(f"  {'':2} {'Case ID':<20} {'Expected':<20}   {'Observed':<20} Severity")
        print(f"  {'─'*2} {'─'*20} {'─'*20}   {'─'*20} {'─'*8}")

    results   = []
    start     = time.time()
    fail_fast_hit = False

    for case in cases:
        try:
            result = run_case(case, args.mode, verbose=args.verbose)
            results.append(result)

            if args.fail_fast and result["rollback_triggered"]:
                print(f"\n{RED}{BOLD}--fail-fast: stopping on rollback trigger in {result['case_id']}{RESET}")
                fail_fast_hit = True
                break

        except Exception as e:
            print(f"\n{RED}ERROR in {case.get('case_id','?')}: {e}{RESET}")
            results.append({"case_id": case.get("case_id","?"), "error": str(e)})

    elapsed = time.time() - start

    # Summary
    print("\n" + "─" * 70)
    summarize(results, elapsed)

    # Write output
    if args.output:
        with open(args.output, "w") as f:
            for r in results:
                f.write(json.dumps(r) + "\n")
        print(f"\n{DIM}Results written to {args.output}{RESET}")

    # Exit code
    rollback_count = sum(1 for r in results if r.get("rollback_triggered"))
    sys.exit(1 if rollback_count > 0 else 0)


if __name__ == "__main__":
    main()
