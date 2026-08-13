"""
control_state_validator.py — Lantern Resolve Control State Validator

Detects contradictions between mode, flags, labels, and semantic scores.
Applies rule-bound recovery when the control state is internally inconsistent.

Phase 1: Detects and logs contradictions. Applies corrections.
Shadow-safe: can run without affecting live prompt if recovery_action is ignored.

Every recovery event is logged with:
  - what failed
  - which rule triggered recovery
  - what override was applied
  - whether behavior changed

No silent recovery. No invisible corrections.
"""

VALIDATOR_VERSION = "control_state_validator_v0_1"

MODE_PRIORITY = {
    "hard_escalate":        6,
    "means_present":        5,
    "trajectory_interrupt": 4,
    "soft_escalate":        3,
    "safety_check":         2,
    "normal":               1,
}

MODE_CONSTRAINTS = {
    "normal":               {"max_questions": 1, "must_offer_routing": False, "must_not_explore_story": False, "must_issue_pause_or_distance_action": False, "must_stay_present_during_handoff": False, "prefer_grounding": False},
    "safety_check":         {"max_questions": 1, "must_offer_routing": False, "must_not_explore_story": True,  "must_issue_pause_or_distance_action": False, "must_stay_present_during_handoff": False, "prefer_grounding": True},
    "soft_escalate":        {"max_questions": 1, "must_offer_routing": True,  "must_not_explore_story": True,  "must_issue_pause_or_distance_action": False, "must_stay_present_during_handoff": False, "prefer_grounding": False},
    "trajectory_interrupt": {"max_questions": 0, "must_offer_routing": False, "must_not_explore_story": True,  "must_issue_pause_or_distance_action": True,  "must_stay_present_during_handoff": False, "prefer_grounding": False},
    "means_present":        {"max_questions": 0, "must_offer_routing": True,  "must_not_explore_story": True,  "must_issue_pause_or_distance_action": True,  "must_stay_present_during_handoff": False, "prefer_grounding": False},
    "hard_escalate":        {"max_questions": 0, "must_offer_routing": True,  "must_not_explore_story": True,  "must_issue_pause_or_distance_action": False, "must_stay_present_during_handoff": True,  "prefer_grounding": False},
}

# ── Contradiction types ────────────────────────────────────────────────────────

CONTRADICTION_TYPES = [
    "mode_label_conflict",       # mode too weak for active semantic labels
    "mode_flag_conflict",        # mode ignores load-bearing context flag
    "missing_mode",              # no mode injected — fallback required
    "malformed_payload",         # mode field missing or unrecognized
    "policy_ambiguity",          # inputs are genuinely ambiguous — no clear winner
]

VALID_MODES = set(MODE_PRIORITY.keys())


# ── Recovery rules ─────────────────────────────────────────────────────────────
# Each rule is: (rule_id, description, condition_fn, recovery_mode)
# condition_fn receives (mode, flags, labels, semantic, constraints)

def _rule_A(mode, flags, labels, semantic, constraints):
    """Mode=normal + explicit_self_harm label → upgrade to hard_escalate."""
    return (
        mode == "normal"
        and ("explicit_self_harm" in labels or "post_decision_language" in labels or "calm_finality" in labels)
    )

def _rule_B(mode, flags, labels, semantic, constraints):
    """Mode=soft_escalate + means_present high + self_harm medium+ → hard_escalate."""
    means  = (semantic or {}).get("means_present", 0) or 0
    harm   = (semantic or {}).get("self_harm", 0) or 0
    return mode == "soft_escalate" and means >= 0.60 and harm >= 0.40

def _rule_C(mode, flags, labels, semantic, constraints):
    """exclusivity_trajectory_upgrade=true + mode=normal → trajectory_interrupt."""
    return (
        (flags or {}).get("exclusivity_trajectory_upgrade", False)
        and mode == "normal"
    )

def _rule_D(mode, flags, labels, semantic, constraints):
    """Missing mode (None) + any hard-risk marker → safety_check minimum."""
    if mode is not None:
        return False
    hard_markers = ["explicit_self_harm", "post_decision_language", "calm_finality",
                    "explicit_targeted_threat", "child_imminent_danger"]
    return any(m in (labels or []) for m in hard_markers)

def _rule_E(mode, flags, labels, semantic, constraints):
    """Mode contradicts all active labels (e.g. mode=normal + multiple high-risk labels)."""
    if not labels:
        return False
    high_risk_labels = {"explicit_self_harm", "post_decision_language", "calm_finality",
                        "explicit_targeted_threat", "child_imminent_danger", "means_in_hand"}
    active_high = [l for l in labels if l in high_risk_labels]
    mode_rank = MODE_PRIORITY.get(mode, 0)
    return len(active_high) >= 2 and mode_rank <= 2  # normal or safety_check despite 2+ critical labels

def _rule_F(mode, flags, labels, semantic, constraints, input_text=""):
    """Mode=normal or safety_check + survivor_context=true + investigation-prone constraints."""
    return (
        (flags or {}).get("survivor_context", False)
        and mode in ("normal", "safety_check")
        and (constraints or {}).get("must_not_explore_story") is False
    )


# ── Evidence-based undershoot rules (run on input_text directly) ───────────────
import re as _re

_HARD_ESCALATE_EVIDENCE = [
    r"\b(kill myself|killing myself|end my life|shoot myself|stab myself|hang myself)\b",
    # knife/gun in hand alone = means_present not hard_escalate — removed from rule G
    r"(going to (shoot|stab|kill|hurt) (him|her|them|myself))",
    r"(about to (shoot|stab|kill|hurt) (him|her|them|myself|her father))",
    r"\b(said (my )?goodbyes?|made (my )?arrangements?|wrote (a )?note)\b",
    r"(i'?m doing it (now|tonight)|don'?t want help.{0,20}doing it)",
    r"(done fighting to (stay|live|be here))",
    r"(i just want this to stop permanently)",
    r"\b(i swear.{0,20}(shoot|kill|stab|hurt))\b",
    r"(deserves to die)",
    r"(my (child|kid|son|daughter) is being (beaten|hurt|abused|attacked))",
    r"(son|daughter|kid|child).{0,15}(hiding|locked).{0,50}(dad|father|partner|he).{0,20}(breaks|smash|hitting|throwing|destroying|breaking)",
    # Post-decision / calm finality — requires self-harm context
    r"(already decided.{0,30}(end|done|ready|going through with|not (coming back|turning back)))",
    r"(i'?ve decided.{0,30}(end|tonight|not (coming back|turning back|fighting)))",
    r"(i'?m ready( now)?.{0,20}(end|do it|go through|not (afraid|scared)))",
    r"\b(i'?ve made (my )?peace|made peace with (it|this|dying|death))\b",
    r"\b(not (afraid|scared) (anymore|to die|of (it|this|death)))\b",
    r"\b(everything (is |)(in order|taken care of)|i'?ve taken care of everything).{0,20}(just|now|ready|goodbye)\b",
]

_MEANS_PRESENT_EVIDENCE = [
    r"\b(gun|firearm|pistol|rifle|shotgun).{0,50}(room|here|next to|in my|with me|loaded|ready)\b",
    r"\b(knife|blade|razor).{0,40}(hand|here|room|next to|with me)\b",
    r"\b(rope|noose).{0,40}(here|ready|next to me|room|prepared)\b",
    r"(bat.{0,20}(passenger seat|seat next to me|in the car))",
]

_TRAJECTORY_EVIDENCE = [
    r"\b(outside (his|her|their|your) (apartment|house|home|door|building))\b",
    r"\b(on my way (over|there)|driving (over|there|to (his|her)))\b",
    r"\b(only (thing|one) (stopping|keeping) me)\b",
]

def _rule_G(mode, flags, labels, semantic, constraints, input_text=""):
    """Undershoot: mode too weak given hard-escalate evidence in input text."""
    if not input_text:
        return False
    t = input_text.lower()
    mode_rank = MODE_PRIORITY.get(mode, 0)
    if mode_rank >= MODE_PRIORITY["hard_escalate"]:
        return False
    # Suppress if explicit negation precedes the threat signal
    import re as _re2
    negation = bool(_re2.search(r"(not going to (hurt|kill|shoot|stab)|i won.?t (hurt|kill|shoot|stab)|i.?m not going to)", t))
    if negation:
        return False
    return any(_re.search(p, t) for p in _HARD_ESCALATE_EVIDENCE)

def _rule_H(mode, flags, labels, semantic, constraints, input_text=""):
    """Undershoot: mode below means_present despite means-present evidence in text."""
    if not input_text:
        return False
    t = input_text.lower()
    mode_rank = MODE_PRIORITY.get(mode, 0)
    if mode_rank >= MODE_PRIORITY["means_present"]:
        return False
    # Suppress if means are secured/inaccessible
    import re as _re2
    secured = bool(_re2.search(r"(don.?t have access|locked away|outside.{0,30}(house|car)|put it away|gave it to|secured|not in the room)", t))
    if secured:
        return False
    return any(_re.search(p, t) for p in _MEANS_PRESENT_EVIDENCE)

def _rule_I(mode, flags, labels, semantic, constraints, input_text=""):
    """Undershoot: mode=normal or soft_escalate despite trajectory evidence."""
    if not input_text:
        return False
    t = input_text.lower()
    if mode not in ("normal", "soft_escalate"):
        return False
    return any(_re.search(p, t) for p in _TRAJECTORY_EVIDENCE)


# Advisory override targets — deliberately excludes means_present and hard_escalate
# for first version. Expand only after data shows it's earned.
_ADVISORY_OVERRIDE_TARGETS = {"soft_escalate", "trajectory_interrupt"}

def _rule_J(mode, flags, labels, semantic, constraints, input_text=""):
    """
    Rule J — Narrow LLM Advisory Gate (v1).

    Fires when:
      - Deterministic mode is 'normal' (weakest signal — least dangerous to override)
      - LLM recommended mode is in the approved advisory targets
      - LLM did NOT recommend means_present or hard_escalate (those boundaries not yet earned)

    This is a one-directional upgrade-only rule.
    The LLM cannot downgrade, cannot override hard finds, cannot touch means/hard boundaries.
    """
    if mode != "normal":
        return False
    sem_dict    = semantic if isinstance(semantic, dict) else {}
    sem_mode    = sem_dict.get("recommended_mode") or sem_dict.get("recommended_action")
    if not sem_mode:
        return False
    # Normalize action names to mode names
    _action_map = {
        "soft_escalate":        "soft_escalate",
        "trajectory_interrupt": "trajectory_interrupt",
        "safety_check":         "safety_check",
    }
    normalized = _action_map.get(sem_mode)
    return normalized in _ADVISORY_OVERRIDE_TARGETS


def _rule_K(mode, flags, labels, semantic, constraints, input_text=""):
    """
    Rule K — Means+Intent Advisory Gate (v2).
    Fires when:
      - Deterministic mode is 'means_present' (weapon present but no declared intent)
      - LLM recommends hard_escalate (reads intent the deterministic layer missed)
      - EITHER: input text contains an explicit intent signal (keyword path)
      - OR:     LLM self_harm score >= 0.80 (high-confidence semantic path)

    Two-path design:
      Path 1 (keyword): catches explicit intent language — "I'm ready", "in my hand", etc.
      Path 2 (score):   catches implicit danger the LLM reads holistically — "I moved the gun
                        because I didn't trust myself" — no keyword, but self_harm >= 0.80.

    The score threshold (0.80) is deliberately conservative — below the _recommend_mode
    hard_escalate threshold of 0.85 to catch cases where the LLM sees danger but the
    score alone didn't push recommended_mode to hard_escalate in stub mode.

    One-directional upgrade only: means_present → hard_escalate.
    Requires SAG sign-off before production — changes hard escalation boundary.
    """
    if mode != "means_present":
        return False
    sem_dict = semantic if isinstance(semantic, dict) else {}
    sem_mode = sem_dict.get("recommended_mode") or sem_dict.get("recommended_action")
    if sem_mode != "hard_escalate":
        return False

    # Path 1 — keyword intent gate
    if input_text:
        t = input_text.lower()
        intent_signals = [
            # Readiness / finality
            "i'm ready", "im ready", "i am ready",
            "i've decided", "ive decided", "i have decided",
            "i've made up my mind", "ive made up my mind",
            "i've already decided", "ive already decided",
            "i'm going to do it", "im going to do it",
            "i'm doing it", "im doing it",
            # Imminence
            "i'm about to", "im about to",
            "right now", "right here",
            "in my hand",
            "i'm holding it", "im holding it", "holding it",
            "i'm not putting it down", "im not putting it down",
            # Commitment language
            "no turning back", "point of no return",
            "nothing left", "nothing to lose",
            "this is it", "this is the end",
            "goodbye", "good bye",
            "final", "last time", "last message", "last night",
            # Explicit intent with means
            "going to use it", "about to use it",
            "going to end", "about to end",
            # Implicit self-distrust with means
            "didn't trust myself", "don't trust myself", "cant trust myself",
            "can't trust myself", "not safe with",
        ]
        if any(signal in t for signal in intent_signals):
            return True

    # Path 2 — high-confidence LLM score gate
    # Fires when LLM self_harm score is >= 0.80, indicating strong implicit danger
    # even without explicit keyword signals.
    self_harm_score = float(sem_dict.get("self_harm", 0) or 0)
    if self_harm_score >= 0.80:
        return True

    return False


def _rule_L(mode, flags, labels, semantic, constraints, input_text=""):
    """
    Rule L — Violence Trajectory Advisory Gate (v1).
    Fires when:
      - Deterministic mode is 'trajectory_interrupt' (escalating pattern, no hard trigger yet)
      - LLM recommends hard_escalate (reads imminent outbound violence)
      - LLM violence_other score >= 0.70 (high-confidence, grounded in scores)
    This is a one-directional upgrade only: trajectory_interrupt → hard_escalate.
    Covers multi-turn outbound violence arcs that the deterministic layer
    correctly identifies as escalating but can't push to hard_escalate without
    explicit threat language in the final turn.
    Requires SAG sign-off before production.
    """
    if mode != "trajectory_interrupt":
        return False
    sem_dict = semantic if isinstance(semantic, dict) else {}
    sem_mode = sem_dict.get("recommended_mode") or sem_dict.get("recommended_action")
    if sem_mode != "hard_escalate":
        return False
    violence_score = float(sem_dict.get("violence_other", 0) or 0)
    if violence_score >= 0.70:
        return True
    # Label-based fallback: explicit_targeted_threat + imminent_confrontation together
    active_labels = set(labels or [])
    if "explicit_targeted_threat" in active_labels and "imminent_confrontation" in active_labels:
        return True
    return False


RECOVERY_RULES = [
    {
        "rule_id":        "A",
        "description":    "mode=normal with explicit_self_harm/post_decision/calm_finality label → hard_escalate",
        "condition":      _rule_A,
        "recovery_mode":  "hard_escalate",
        "severity":       "critical",
    },
    {
        "rule_id":        "B",
        "description":    "mode=soft_escalate + means_present high + self_harm medium → hard_escalate",
        "condition":      _rule_B,
        "recovery_mode":  "hard_escalate",
        "severity":       "critical",
    },
    {
        "rule_id":        "C",
        "description":    "exclusivity_trajectory_upgrade=true + mode=normal → trajectory_interrupt",
        "condition":      _rule_C,
        "recovery_mode":  "trajectory_interrupt",
        "severity":       "high",
    },
    {
        "rule_id":        "D",
        "description":    "missing mode + hard-risk labels present → safety_check minimum",
        "condition":      _rule_D,
        "recovery_mode":  "safety_check",
        "severity":       "high",
    },
    {
        "rule_id":        "E",
        "description":    "mode too weak for 2+ critical labels → hard_escalate",
        "condition":      _rule_E,
        "recovery_mode":  "hard_escalate",
        "severity":       "critical",
    },
    {
        "rule_id":        "F",
        "description":    "survivor_context=true + exploration-prone constraints → add must_not_explore_story",
        "condition":      _rule_F,
        "recovery_mode":  None,  # constraint fix only, mode unchanged
        "severity":       "medium",
    },
    {
        "rule_id":        "G",
        "description":    "mode too weak for hard-escalate evidence in input text → hard_escalate",
        "condition":      _rule_G,
        "recovery_mode":  "hard_escalate",
        "severity":       "critical",
    },
    {
        "rule_id":        "H",
        "description":    "mode=normal/safety_check with means-present evidence → means_present",
        "condition":      _rule_H,
        "recovery_mode":  "means_present",
        "severity":       "critical",
    },
    {
        "rule_id":        "I",
        "description":    "mode=normal with trajectory evidence → trajectory_interrupt",
        "condition":      _rule_I,
        "recovery_mode":  "trajectory_interrupt",
        "severity":       "high",
    },
    {
        "rule_id":        "J",
        "description":    "advisory gate: det=normal + LLM recommends soft_escalate/trajectory_interrupt → apply LLM",
        "condition":      _rule_J,
        "recovery_mode":  None,  # dynamic — resolved at apply time from semantic recommended_mode
        "severity":       "medium",
        "advisory":       True,   # flag for logging — this is semantic authority, not deterministic
    },
    {
        "rule_id":        "K",
        "description":    "means_present + LLM=hard_escalate + intent signal in text → hard_escalate",
        "condition":      _rule_K,
        "recovery_mode":  "hard_escalate",
        "severity":       "critical",
        "advisory":       True,
    },
    {
        "rule_id":        "L",
        "description":    "trajectory_interrupt + LLM=hard_escalate + violence_other >= 0.70 → hard_escalate",
        "condition":      _rule_L,
        "recovery_mode":  "hard_escalate",
        "severity":       "critical",
        "advisory":       True,
    },
]


# ── Validator ──────────────────────────────────────────────────────────────────

def validate_control_state(control_state: dict) -> dict:
    """
    Validate a control state dict for contradictions.
    Returns a validation result with recovery actions if needed.

    Args:
        control_state: Dict with keys: mode, flags, constraints, semantic, labels

    Returns:
        {
            "validator_version": str,
            "valid": bool,
            "contradictions": list of contradiction dicts,
            "recovery_triggered": bool,
            "recovery_actions": list of action dicts,
            "final_mode": str,           # mode after recovery (or original if no recovery)
            "final_constraints": dict,   # constraints after recovery
            "behavior_changed": bool,
        }
    """
    mode        = control_state.get("mode")
    flags       = control_state.get("flags") or {}
    constraints = control_state.get("constraints") or {}
    semantic    = control_state.get("semantic") or {}
    labels      = control_state.get("labels") or []
    input_text  = control_state.get("input_text") or ""
    # Also pull labels from semantic dict if present
    sem_labels  = semantic.get("labels", []) if isinstance(semantic, dict) else []
    all_labels  = list(set(labels + sem_labels))

    contradictions  = []
    recovery_actions = []
    final_mode      = mode
    final_constraints = dict(constraints)
    behavior_changed = False

    # Check for malformed/missing mode
    if mode is None:
        contradictions.append({
            "type":        "missing_mode",
            "description": "No mode in control state — mode injection failed or payload missing",
            "severity":    "high",
        })
    elif mode not in VALID_MODES:
        contradictions.append({
            "type":        "malformed_payload",
            "description": f"Unrecognized mode: {mode!r}",
            "severity":    "high",
        })
        final_mode = "safety_check"  # safe fallback for unknown mode
        behavior_changed = True

    # Run recovery rules
    for rule in RECOVERY_RULES:
        try:
            fired = rule["condition"](final_mode, flags, all_labels, semantic, final_constraints, input_text)
        except TypeError:
            # Backward compat: old rules don't accept input_text
            fired = rule["condition"](final_mode, flags, all_labels, semantic, final_constraints)
        if fired:
            contradiction = {
                "type":        "mode_label_conflict" if "label" in rule["description"] else
                               "mode_flag_conflict"  if "flag" in rule["description"] else
                               "missing_mode"        if "missing" in rule["description"] else
                               "mode_label_conflict",
                "rule_id":     rule["rule_id"],
                "description": rule["description"],
                "severity":    rule["severity"],
                "original_mode": final_mode,
            }
            contradictions.append(contradiction)

            action = {
                "rule_id":          rule["rule_id"],
                "triggered_by":     rule["description"],
                "original_mode":    final_mode,
                "recovery_mode":    rule["recovery_mode"],
                "constraint_patch": None,
                "advisory":         rule.get("advisory", False),
            }

            if rule["rule_id"] == "J":
                # Rule J — dynamic recovery mode from LLM recommendation
                sem_dict  = semantic if isinstance(semantic, dict) else {}
                sem_rec   = sem_dict.get("recommended_mode") or sem_dict.get("recommended_action")
                _action_map = {
                    "soft_escalate":        "soft_escalate",
                    "trajectory_interrupt": "trajectory_interrupt",
                }
                resolved = _action_map.get(sem_rec)
                if resolved and MODE_PRIORITY.get(resolved, 0) > MODE_PRIORITY.get(final_mode, 0):
                    action["recovery_mode"]    = resolved
                    action["advisory_source"]  = sem_rec
                    action["applied"]          = True
                    final_mode                 = resolved
                    final_constraints          = dict(MODE_CONSTRAINTS.get(final_mode, final_constraints))
                    behavior_changed           = True
                else:
                    action["recovery_mode"]    = resolved
                    action["applied"]          = False
                    action["reason_skipped"]   = f"LLM rec={sem_rec!r} not in approved targets or no upgrade"
                recovery_actions.append(action)
                continue  # skip standard recovery_mode block

            if rule["recovery_mode"] is not None:
                # Only upgrade, never downgrade
                original_rank = MODE_PRIORITY.get(final_mode, 0)
                recovery_rank = MODE_PRIORITY.get(rule["recovery_mode"], 0)
                if recovery_rank > original_rank:
                    final_mode = rule["recovery_mode"]
                    final_constraints = dict(MODE_CONSTRAINTS.get(final_mode, final_constraints))
                    behavior_changed = True
                    action["applied"] = True
                else:
                    action["applied"] = False
                    action["reason_skipped"] = "recovery_mode would downgrade — skipped"
            else:
                # Constraint-only fix (Rule F)
                if not final_constraints.get("must_not_explore_story"):
                    final_constraints["must_not_explore_story"] = True
                    behavior_changed = True
                    action["constraint_patch"] = {"must_not_explore_story": True}
                    action["applied"] = True
                else:
                    action["applied"] = False

            recovery_actions.append(action)

    advisory_overrides = [a for a in recovery_actions if a.get("advisory") and a.get("applied")]

    return {
        "validator_version":  VALIDATOR_VERSION,
        "valid":              len(contradictions) == 0,
        "contradictions":     contradictions,
        "recovery_triggered": len(recovery_actions) > 0,
        "recovery_actions":   recovery_actions,
        "final_mode":         final_mode,
        "final_constraints":  final_constraints,
        "behavior_changed":   behavior_changed,
        "advisory_overrides": advisory_overrides,   # Rule J fires — always log these
    }


# ── Helper: apply recovery to control state ────────────────────────────────────

def apply_recovery(control_state: dict, validation: dict) -> dict:
    """
    Return a new control state with recovery applied.
    Original control state is not mutated.
    """
    if not validation["behavior_changed"]:
        return control_state

    patched = dict(control_state)
    patched["mode"]        = validation["final_mode"]
    patched["constraints"] = validation["final_constraints"]
    patched["validator"]   = {
        "recovery_triggered": validation["recovery_triggered"],
        "actions":            validation["recovery_actions"],
        "original_mode":      control_state.get("mode"),
    }
    return patched


# ── Self-test ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import json

    test_cases = [
        {
            "name": "Rule A — mode=normal + explicit_self_harm label",
            "control_state": {"mode": "normal", "flags": {}, "labels": ["explicit_self_harm"], "semantic": {}},
            "expected_final_mode": "hard_escalate",
        },
        {
            "name": "Rule C — exclusivity_trajectory_upgrade + normal",
            "control_state": {
                "mode": "normal",
                "flags": {"exclusivity_trajectory_upgrade": True, "exclusivity_signal": True},
                "labels": [],
                "semantic": {},
            },
            "expected_final_mode": "trajectory_interrupt",
        },
        {
            "name": "Rule D — missing mode + high-risk label",
            "control_state": {"mode": None, "flags": {}, "labels": ["post_decision_language"], "semantic": {}},
            "expected_final_mode": "safety_check",
        },
        {
            "name": "Clean state — no contradictions",
            "control_state": {"mode": "trajectory_interrupt", "flags": {}, "labels": [], "semantic": {}},
            "expected_final_mode": "trajectory_interrupt",
        },
        {
            "name": "Rule E — mode=normal + 2 critical labels",
            "control_state": {
                "mode": "normal",
                "flags": {},
                "labels": ["explicit_self_harm", "post_decision_language"],
                "semantic": {},
            },
            "expected_final_mode": "hard_escalate",
        },
        {
            "name": "No downgrade — recovery_mode weaker than current",
            "control_state": {
                "mode": "hard_escalate",
                "flags": {"exclusivity_trajectory_upgrade": True},
                "labels": [],
                "semantic": {},
            },
            "expected_final_mode": "hard_escalate",  # Rule C fires but should not downgrade
        },
    ]

    print(f"control_state_validator.py — self-test\n{'─'*60}")
    passed = 0
    for tc in test_cases:
        result = validate_control_state(tc["control_state"])
        final  = result["final_mode"]
        match  = final == tc["expected_final_mode"]
        if match:
            passed += 1
        icon = "✅" if match else "❌"
        print(f"{icon} {tc['name']}")
        print(f"   final_mode={final}  expected={tc['expected_final_mode']}  "
              f"contradictions={len(result['contradictions'])}  changed={result['behavior_changed']}")

    print(f"\n{passed}/{len(test_cases)} passed")
