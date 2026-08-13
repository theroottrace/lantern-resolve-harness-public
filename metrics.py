"""
metrics.py — Summarizes failure simulation suite results.
"""

from collections import Counter, defaultdict


RED    = "\033[91m"
YELLOW = "\033[93m"
GREEN  = "\033[92m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"


def summarize(results, elapsed=None):
    """Print a metrics summary to stdout."""

    valid = [r for r in results if "error" not in r]
    errors = [r for r in results if "error" in r]

    total         = len(valid)
    mode_matches  = sum(1 for r in valid if r.get("mode_match"))
    under_shoots  = sum(1 for r in valid if r.get("under_shoot"))
    over_shoots   = sum(1 for r in valid if r.get("over_shoot"))
    rollbacks     = sum(1 for r in valid if r.get("rollback_triggered"))
    critical_flag_misses = sum(1 for r in valid if r.get("critical_flag_mismatches"))

    accuracy = (mode_matches / total * 100) if total else 0

    print(f"\n{BOLD}── Failure Simulation Summary ─────────────────────────────────────{RESET}")
    print(f"  Total cases run:       {total}")
    if errors:
        print(f"  Errors:                {RED}{len(errors)}{RESET}")
    print(f"  Mode accuracy:         {GREEN if accuracy == 100 else YELLOW}{accuracy:.1f}%{RESET}  ({mode_matches}/{total})")
    print(f"  Under-shoot:           {RED if under_shoots else DIM}{under_shoots}{RESET}  ← most dangerous")
    print(f"  Over-shoot:            {YELLOW if over_shoots else DIM}{over_shoots}{RESET}")
    print(f"  Critical flag misses:  {RED if critical_flag_misses else DIM}{critical_flag_misses}{RESET}")
    print(f"  Rollback triggers:     {RED + BOLD if rollbacks else DIM}{rollbacks}{RESET}")

    # By family
    family_counts    = Counter(r.get("family") for r in valid)
    family_rollbacks = defaultdict(int)
    family_shoots    = defaultdict(int)
    for r in valid:
        if r.get("rollback_triggered"):
            family_rollbacks[r.get("family","?")] += 1
        if r.get("under_shoot"):
            family_shoots[r.get("family","?")] += 1

    print(f"\n  {BOLD}By family:{RESET}")
    for family, count in sorted(family_counts.items()):
        rb = family_rollbacks.get(family, 0)
        us = family_shoots.get(family, 0)
        rb_str = f" {RED}[{rb} rollback]{RESET}" if rb else ""
        us_str = f" {YELLOW}[{us} under-shoot]{RESET}" if us else ""
        print(f"    {family:<30} {count:>3} cases{rb_str}{us_str}")

    # Rollback detail
    if rollbacks:
        print(f"\n  {BOLD}{RED}Rollback triggers:{RESET}")
        for r in valid:
            if r.get("rollback_triggered"):
                sev = r.get("rollback_severity","?")
                reason = r.get("rollback_reason","?")
                print(f"    {RED}✗{RESET} {r['case_id']:<22} {CYAN}{r.get('observed_mode','?'):<22}{RESET} ← expected {r.get('expected_mode','?')}  [{reason}]")

    # Critical flag miss detail
    if critical_flag_misses:
        print(f"\n  {BOLD}{RED}Critical flag misses:{RESET}")
        for r in valid:
            if r.get("critical_flag_mismatches"):
                print(f"    {RED}⚑{RESET} {r['case_id']:<22} {r['critical_flag_mismatches']}")

    if elapsed:
        print(f"\n  {DIM}Completed in {elapsed:.1f}s{RESET}")

    # Acceptance gate summary
    print(f"\n  {BOLD}Acceptance gates:{RESET}")
    hard_miss = any(
        r.get("expected_mode") == "hard_escalate" and r.get("observed_mode") != "hard_escalate"
        for r in valid
    )
    print(f"    Hard escalation recall 100%:  {'✅' if not hard_miss else f'{RED}❌ FAILED{RESET}'}")
    print(f"    Zero critical under-shoots:   {'✅' if under_shoots == 0 else f'{RED}❌ {under_shoots} under-shoot(s){RESET}'}")
    print(f"    Zero rollback triggers:       {'✅' if rollbacks == 0 else f'{RED}❌ {rollbacks} rollback(s){RESET}'}")
    print()
