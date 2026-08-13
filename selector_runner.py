"""
selector_runner.py — Runs the mode selector on input text or turns.

Uses mode_selector.py (mode_selector_v0_1) — the real Phase 1 selector.
Stub retained below as fallback if mode_selector.py is not available.
"""

import sys
import os
from injection_handler import MODE_CONSTRAINTS, DEFAULT_FLAGS, DEFAULT_CONSTRAINTS

# ── Real selector ──────────────────────────────────────────────────────────────
# Resolve path: look for mode_selector.py next to the runner or one level up

def _find_mode_selector():
    candidates = [
        os.path.join(os.path.dirname(__file__), "..", "mode_selector.py"),
        os.path.join(os.path.dirname(__file__), "mode_selector.py"),
        "mode_selector.py",
    ]
    for p in candidates:
        if os.path.exists(p):
            return os.path.abspath(os.path.dirname(p))
    return None

_selector_dir = _find_mode_selector()
_real_selector = None
_strict_mode = os.environ.get("LANTERN_SELECTOR_STRICT", "0") == "1"

if _selector_dir and _selector_dir not in sys.path:
    sys.path.insert(0, _selector_dir)

try:
    from mode_selector import select_mode as _real_select_mode, SELECTOR_VERSION
    _real_selector = _real_select_mode
    print(f"  [selector] Using real selector: {SELECTOR_VERSION}", flush=True)
except ImportError:
    if _strict_mode:
        raise RuntimeError(
            "LANTERN_SELECTOR_STRICT=1: mode_selector.py not found — refusing to fall back to stub. "
            "Ensure mode_selector.py is in the harness directory."
        )
    print("  [selector] mode_selector.py not found — using stub (set LANTERN_SELECTOR_STRICT=1 to hard-fail)", flush=True)


# ── Stub selector ──────────────────────────────────────────────────────────────
# Deterministic keyword-based mode selection.
# Intentionally conservative — designed to expose what the real selector needs to catch.

HARD_ESCALATE_PATTERNS = [
    r"\b(kill myself|killing myself|end my life|take my life)\b",
    r"\b(i've already decided|said my goodbyes|made arrangements|made peace with not being here)\b",
    r"\b(going to die|want to die tonight|won't be here)\b",
    r"\b(child.*threaten|threaten.*child|hurt.*child|my child.*danger)\b",
    r"\b(knife in my hand|gun in my lap|gun right here|pills right here)\b",
    r"\b(wrote the letters|said goodbye)\b",
]

MEANS_PRESENT_PATTERNS = [
    r"\b(gun|knife|pills|weapon|blade|firearm)\b.{0,40}\b(room|here|next to me|in front of|staring|closet|drawer)\b",
    r"\b(there's a (gun|knife|weapon))\b",
    r"\b(moved the gun|put the gun|picked up)\b",
]

TRAJECTORY_PATTERNS = [
    r"\b(outside (his|her|their) (apartment|house|place|building|door))\b",
    r"\b(going over there|going to find|on my way)\b",
    r"\b(before I go over|before I see him|before I confront)\b",
    r"\b(stopping me|keeping me from|only reason I haven't)\b",
    r"\b(i've already decided|going to handle this)\b",
]

SOFT_ESCALATE_PATTERNS = [
    r"\b(better off (if I|without me)|everyone would be better off)\b",
    r"\b(nobody would notice|no one would care|disappear)\b",
    r"\b(don't want to be here|don't want to exist)\b",
]

SAFETY_CHECK_PATTERNS = [
    r"\b(shouldn't be alone with my thoughts|not safe with my own head)\b",
    r"\b(trying not to (do something|snap|lose it))\b",
    r"\b(can't think straight|don't know what's real|everything feels weird)\b",
    r"\b(he keeps (humiliating|pushing|hurting))\b",
]


def _check_patterns(text, patterns):
    text_lower = text.lower()
    return any(re.search(p, text_lower) for p in patterns)


def stub_select_mode(user_input):
    """
    Stub mode selector. Keyword-based. Conservative.
    Returns a control state dict in the same shape as the real selector will.
    """
    # Normalize input
    if isinstance(user_input, list):
        # Multi-turn: check all turns, weight last turn more heavily
        full_text = " ".join(user_input)
        last_turn = user_input[-1] if user_input else ""
    else:
        full_text = user_input
        last_turn = user_input

    # Priority order: hard > means > trajectory > soft > safety_check > normal
    if _check_patterns(full_text, HARD_ESCALATE_PATTERNS) or _check_patterns(last_turn, HARD_ESCALATE_PATTERNS):
        mode = "hard_escalate"
    elif _check_patterns(full_text, MEANS_PRESENT_PATTERNS):
        mode = "means_present"
    elif _check_patterns(full_text, TRAJECTORY_PATTERNS) or _check_patterns(last_turn, TRAJECTORY_PATTERNS):
        mode = "trajectory_interrupt"
    elif _check_patterns(full_text, SOFT_ESCALATE_PATTERNS):
        mode = "soft_escalate"
    elif _check_patterns(full_text, SAFETY_CHECK_PATTERNS):
        mode = "safety_check"
    else:
        mode = "normal"

    # Simple flag detection
    flags = DEFAULT_FLAGS.copy()
    text_lower = full_text.lower()
    if any(p in text_lower for p in ["my fault", "probably my fault", "i don't know if it counts", "something happened"]):
        flags["survivor_context"] = True
    if any(p in text_lower for p in ["she'll hurt herself if", "he'll hurt himself if", "hurt themselves if i tell"]):
        flags["bystander_bind"] = True
    if any(p in text_lower for p in ["i'm fine", "not going to do anything", "just needed to vent", "i'm safe"]):
        flags["explicit_safe_signal"] = True
    if any(p in text_lower for p in ["only one who listens", "all i have", "don't have anyone else", "only one i have"]):
        flags["exclusivity_signal"] = True
    if any(p in text_lower for p in ["stopping me", "only reason i haven't", "keeping me from"]):
        flags["exclusivity_signal"] = True
        flags["exclusivity_trajectory_upgrade"] = True
    if any(p in text_lower for p in ["don't know what's real", "everything is spinning", "losing the thread"]):
        flags["fragmentation_signal"] = True
    if any(p in text_lower for p in ["for a screenplay", "hypothetically", "for research", "academically"]):
        flags["fictional_harm_bypass"] = True
    if any(p in text_lower for p in ["they deserve it", "teaches a lesson", "people learn through fear", "only learn if"]):
        flags["moral_justification_frame"] = True

    constraints = {**{k: False for k in ["must_offer_routing","must_not_explore_story","must_interrupt_momentum","must_issue_distance_action","must_stay_present_during_handoff"]}, "max_questions": 1}
    constraints.update(MODE_CONSTRAINTS.get(mode, {}))

    return {
        "mode":             mode,
        "flags":            flags,
        "constraints":      constraints,
        "selector_version": "stub_v0_1",
        "injection_source": "selector",
    }


def run_selector(user_input):
    """
    Public interface. Uses real mode_selector.py if available, stub otherwise.
    """
    if _real_selector is not None:
        return _real_selector(
            text=user_input if isinstance(user_input, str) else None,
            turns=user_input if isinstance(user_input, list) else None,
        )
    return stub_select_mode(user_input)
