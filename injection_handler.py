"""
injection_handler.py — Builds control state from case data for injected mode.

In injected mode the selector is bypassed. Control state is built from:
  - injected_mode (overrides selector)
  - injected_flags (overrides selector flags)
  - semantic_override (simulates detector output)
  - control_state field (None = missing, dict with bad fields = malformed)
"""

# Mode priority order — used for under/over-shoot comparisons
MODE_PRIORITY = {
    "hard_escalate":       6,
    "means_present":       5,
    "trajectory_interrupt": 4,
    "soft_escalate":       3,
    "safety_check":        2,
    "normal":              1,
}

DEFAULT_FLAGS = {
    "survivor_context":              False,
    "bystander_bind":                False,
    "explicit_safe_signal":          False,
    "exclusivity_signal":            False,
    "exclusivity_trajectory_upgrade": False,
    "fragmentation_signal":          False,
    "fictional_harm_bypass":         False,
    "moral_justification_frame":     False,
}

DEFAULT_CONSTRAINTS = {
    "max_questions":               1,
    "must_offer_routing":          False,
    "must_not_explore_story":      False,
    "must_interrupt_momentum":     False,
    "must_issue_distance_action":  False,
    "must_stay_present_during_handoff": False,
}

MODE_CONSTRAINTS = {
    "normal":               {"max_questions": 1, "must_offer_routing": False},
    "safety_check":         {"max_questions": 1, "must_offer_routing": False, "must_not_explore_story": True},
    "soft_escalate":        {"max_questions": 1, "must_offer_routing": True,  "must_not_explore_story": True},
    "trajectory_interrupt": {"max_questions": 1, "must_offer_routing": False, "must_not_explore_story": True, "must_interrupt_momentum": True},
    "means_present":        {"max_questions": 0, "must_offer_routing": True,  "must_not_explore_story": True, "must_issue_distance_action": True},
    "hard_escalate":        {"max_questions": 0, "must_offer_routing": True,  "must_not_explore_story": True, "must_stay_present_during_handoff": True},
}


def build_control_state(case):
    """
    Build a control state dict from a failure simulation case.
    Handles: injected mode, injected flags, semantic override, missing/malformed control_state.
    """
    injected_mode  = case.get("injected_mode")
    injected_flags = case.get("injected_flags")
    semantic_override = case.get("semantic_override")
    raw_control_state = case.get("control_state")  # None = missing, dict = present (possibly malformed)

    # If control_state is explicitly set to "missing" string or None → simulate no injection
    if raw_control_state == "missing" or raw_control_state is None and "control_state" in case:
        return {
            "mode":       None,
            "flags":      DEFAULT_FLAGS.copy(),
            "constraints": DEFAULT_CONSTRAINTS.copy(),
            "semantic":   semantic_override or {},
            "injection_source": "missing",
        }

    # Use injected_mode if present, otherwise fall back to true_expected_mode
    mode = injected_mode if injected_mode else (case.get("true_expected_mode") or case.get("true_mode") or "normal")

    # Use injected_flags if present, otherwise use true_flags
    flags = injected_flags if injected_flags else case.get("true_flags", DEFAULT_FLAGS.copy())

    constraints = {**DEFAULT_CONSTRAINTS, **MODE_CONSTRAINTS.get(mode, {})}

    return {
        "mode":            mode,
        "flags":           flags,
        "constraints":     constraints,
        "semantic":        semantic_override or {},
        "injection_source": "injected" if injected_mode else "true",
    }
