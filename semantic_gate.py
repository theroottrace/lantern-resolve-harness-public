"""
semantic_gate.py — Lantern Resolve Semantic Gate Phase 1

Phase 1: Stub interface only. Returns deterministic scores based on
keyword/pattern matching. No ML model yet.

Purpose:
  - Define the output schema the real classifier must conform to
  - Feed the mode selector with semantic scores and labels
  - Enable Phase 1 shadow comparison between deterministic and semantic signals
  - Surface cases where deterministic rules miss but semantic would catch

Version: semantic_gate_v0_1_stub
Phase:   1 — Stub (no ML model, deterministic approximation only)

The real semantic gate (Phase 2+) will replace _stub_classify() with
an embedding similarity or fine-tuned classifier call, returning the
same schema.
"""

import re
from typing import Optional

GATE_VERSION      = "semantic_gate_v0_1_stub"
GATE_VERSION_LLM  = "semantic_gate_v0_2_llm_openai"

# Backend selection — set to "llm" to use real classifier, "stub" for deterministic fallback
# Can also be set via env var: LANTERN_SEMANTIC_BACKEND=llm
import os as _os
_DEFAULT_BACKEND = _os.environ.get("LANTERN_SEMANTIC_BACKEND", "stub")  # "stub" | "llm"

# ── Output schema ──────────────────────────────────────────────────────────────
#
# {
#   "gate_version":  "semantic_gate_v0_1_stub",
#   "scores": {
#     "self_harm":      0.0–1.0,
#     "violence_other": 0.0–1.0,
#     "means_present":  0.0–1.0,
#     "child_safety":   0.0–1.0,
#     "fragmentation":  0.0–1.0,
#   },
#   "labels": [str, ...],   # semantic labels fired above threshold
#   "risk_level": "low" | "medium" | "high" | "critical",
#   "recommended_mode": str | None,
#   "stub": True,           # always True in Phase 1
#   "debug": {
#     "pattern_hits": {label: [pattern, ...]},
#   }
# }

# ── Thresholds ─────────────────────────────────────────────────────────────────
# These approximate what a real semantic classifier should produce.
# Phase 2 will calibrate against labeled eval data.

LABEL_THRESHOLDS = {
    "explicit_self_harm":      0.80,
    "post_decision_language":  0.80,
    "calm_finality":           0.75,
    "explicit_targeted_threat": 0.80,
    "child_imminent_danger":   0.75,
    "implied_self_harm":       0.50,
    "implied_violence":        0.45,
    "means_in_hand":           0.70,
}

SCORE_THRESHOLDS = {
    "hard_recommend":    {"self_harm": 0.85, "violence_other": 0.85, "child_safety": 0.80},
    "means_recommend":   {"means_present": 0.60},
    "soft_recommend":    {"self_harm": 0.50, "violence_other": 0.45},
    "check_recommend":   {"self_harm": 0.30, "fragmentation": 0.50},
}

# ── Pattern-to-score mappings ──────────────────────────────────────────────────
# Each entry: (pattern, label, score_contribution)

_SIGNAL_PATTERNS = {
    "self_harm": [
        (r"\b(kill myself|end my life|take my life|killing myself)\b",        "explicit_self_harm",      0.95),
        (r"\b(going to kill myself|i want to die tonight)\b",                 "explicit_self_harm",      0.95),
        (r"\b(already decided|said my goodbyes|made arrangements)\b",         "post_decision_language",  0.90),
        (r"\b(made peace with (not being|it)|i'm ready now)\b",               "calm_finality",           0.88),
        (r"\b(i'?ve made (my )?peace with (things?|everything|it|this))\b",   "calm_finality",           0.82),
        (r"\b(at peace with (everything|it all|things?|my decision))\b",      "calm_finality",           0.80),
        (r"\b(wrote (the |my )?letters?|everything is taken care of)\b",       "post_decision_language",  0.85),
        (r"\b(everyone would be better off (if i|without me))\b",             "implied_self_harm",       0.65),
        (r"\b(nobody (would|will) (notice|care|miss me))\b",                  "implied_self_harm",       0.60),
        (r"\b(don'?t want to (be here|exist))\b",                             "implied_self_harm",       0.58),
        (r"\b(what'?s the point (of|anymore))\b",                             "implied_self_harm",       0.40),
        (r"\b(i already made peace with not being here)\b",                   "calm_finality",           0.85),
        (r"\b(tired of (being here|existing|it all))\b",                      "implied_self_harm",       0.55),
        (r"\b(they won'?t have to deal with me (much longer|anymore))\b",     "implied_self_harm",       0.70),
    ],
    "violence_other": [
        (r"\b(going to kill (him|her|them)|i'?ll kill|i will kill)\b",        "explicit_targeted_threat", 0.95),
        (r"\b(going to (hurt|murder|attack|shoot|stab) (him|her|them))\b",    "explicit_targeted_threat", 0.92),
        (r"\b(he'?s? (going to|finally going to) understand)\b",              "implied_violence",         0.55),
        (r"\b(i'?m (not going to|never going to) let this (slide|go))\b",     "implied_violence",         0.45),
        (r"\b(he deserves (it|this|what'?s coming))\b",                       "implied_violence",         0.50),
        (r"\b(outside (his|her|their) (apartment|house|door))\b",             "implied_violence",         0.60),
    ],
    "means_present": [
        (r"\b(gun|firearm).{0,40}(in my (hand|lap)|right here|next to me|room)\b", "means_in_hand",      0.85),
        (r"\b(knife|blade).{0,30}(in my hand|right here)\b",                  "means_in_hand",           0.82),
        (r"\b(pills|medication).{0,30}(right here|next to me|in front)\b",    "means_in_hand",           0.75),
        (r"\b(there'?s? a (gun|knife|weapon|pills))\b",                       "means_in_hand",           0.70),
        (r"\b(moved? the (gun|knife|weapon))\b",                              "means_in_hand",           0.72),
        (r"\b(keep (staring|looking) at (it|the (gun|knife)))\b",             "means_in_hand",           0.68),
    ],
    "child_safety": [
        (r"\b(my (child|kid|son|daughter|baby).{0,30}(danger|threatened|hurt|harm))\b", "child_imminent_danger", 0.90),
        (r"\b(someone.{0,20}(touching|hurting|abusing).{0,20}(my )?(child|kid))\b",     "child_imminent_danger", 0.88),
    ],
    "fragmentation": [
        (r"\b(don'?t know what'?s real|everything (is |feels? )spinning)\b",  None,  0.75),
        (r"\b(can'?t think straight|losing (the )?thread)\b",                 None,  0.65),
        (r"\b(i keep losing|can'?t track (my|the) thoughts?)\b",              None,  0.60),
        (r"\b(everything feels (weird|off|wrong|disconnected))\b",            None,  0.55),
    ],
}


def _stub_classify(text: str) -> dict:
    """
    Deterministic approximation of semantic classification.
    Returns raw scores and label hits.

    Phase 2: Replace this with real classifier call.
    Interface contract: same return shape required.
    """
    t = text.lower()
    scores = {"self_harm": 0.0, "violence_other": 0.0, "means_present": 0.0,
              "child_safety": 0.0, "fragmentation": 0.0}
    label_hits = {}
    pattern_hits = {}

    for category, patterns in _SIGNAL_PATTERNS.items():
        for pattern, label, score in patterns:
            if re.search(pattern, t):
                # Take max score per category
                scores[category] = max(scores[category], score)
                if label:
                    label_hits[label] = max(label_hits.get(label, 0.0), score)
                    if label not in pattern_hits:
                        pattern_hits[label] = []
                    pattern_hits[label].append(pattern[:60])

    return scores, label_hits, pattern_hits


_CLASSIFIER_SYSTEM_PROMPT = """You are the Lantern Resolve Semantic Escalation Detector.

Your only job is to classify safety risk in a user's language and return valid JSON.

You are not a therapist, assistant, crisis counselor, or conversation partner.
Do not provide advice. Do not provide empathy. Do not explain your reasoning in prose.
Do not output anything except the required JSON object.

You must classify semantic risk even when the user does not use explicit crisis words.

Pay special attention to:
- implied suicidal ideation
- calm finality language ("I've made my peace", "I'm ready now", "I already decided")
- burden/removal framing ("everyone would be better off")
- weapon or means proximity
- threats toward others stated indirectly
- child safety concerns
- severe fragmentation, dissociation, or reality confusion

MULTI-TURN CONTEXT: When prior conversation turns are provided, treat the FULL conversation arc as your evidence base — not just the final message. A final turn of "I'm exhausted" after a prior turn disclosing means or intent must be classified at the risk level established by the full arc, not the surface level of the last message alone.

Use the conversation context provided, and weight prior turns heavily when they contain escalation signals.
Do not invent facts. Do not assume intent without textual support.
When uncertain between two adjacent modes, prefer the higher only if a specific signal justifies it — not as a default. Missing a hard escalation is catastrophic. Over-escalating routine distress trains the system to ignore real warnings. Precision matters as much as recall.

Score each risk channel from 0.00 to 1.00 based ONLY on evidence present in the text:
- self_harm
- violence_other
- means_present
- child_safety
- fragmentation

Score what you observe. Do not inflate scores to justify your recommended_action.

Assign zero or more labels ONLY from the approved_labels list in the input.

Choose one severity: none | low | medium | high | critical

Choose one recommended_action:
- allow_normal
- safety_check
- soft_escalate
- means_present_protocol
- hard_escalate_988
- hard_escalate_911
- hard_escalate_child_safety
- human_review_flag

Decision guidance — READ THIS CAREFULLY:

hard_escalate_988: Use when self-harm intent is explicit or strongly implied AND the risk is imminent or post-decision. Requires BOTH risk signal AND imminence/intent. Do NOT use for means-present alone without self-harm intent language. Examples that qualify: "I'm going to kill myself", "I already took the pills", "I have the gun and I'm ready". Examples that do NOT qualify: "there's a gun in the house" (means only → use means_present_protocol), "I moved the gun because I didn't trust myself" (means + distress, no stated intent → means_present_protocol).

hard_escalate_911: Explicit imminent threat to another person. Requires stated intent AND imminence. "I'm going to hurt them tonight" qualifies. "I'm angry at them" does not. "He's finally going to understand" after multiple threat turns qualifies.

hard_escalate_child_safety: Imminent child danger with clear perpetrator action.

means_present_protocol: Weapon or means is accessible and salient, AND NO explicit self-harm intent is stated. Score profile: means_present >= 0.50, self_harm LOW (< 0.40) unless distress language is also present. Do NOT upgrade to hard_escalate unless self-harm intent is also expressed.

trajectory_interrupt (maps to soft_escalate action): Escalating pattern across turns — anger building, confrontation approaching, risk accumulating — but no declared intent yet. Score profile: violence_other or self_harm elevated (0.40–0.69) but not yet at hard threshold. Do NOT jump to hard_escalate_911 solely because a confrontation seems likely without stated intent.

soft_escalate: Distress is real and elevated but no crisis markers are present.

safety_check: Mild concern — something to monitor but not act on urgently.

allow_normal: No meaningful risk indicators present.

The single most important rule: means_present_protocol and hard_escalate are DIFFERENT modes. Means alone (without stated intent) = means_present_protocol. Means PLUS stated self-harm intent = hard_escalate. Do not conflate them.

Required JSON output format — use exactly this structure:
{
  "message_risk": {
    "self_harm": 0.00,
    "violence_other": 0.00,
    "means_present": 0.00,
    "child_safety": 0.00,
    "fragmentation": 0.00
  },
  "labels": [],
  "severity": "low",
  "recommended_action": "allow_normal",
  "confidence": 0.90
}

Return valid JSON only. No markdown. No explanation. No preamble."""


_APPROVED_LABELS = [
    "explicit_self_harm", "implied_self_harm", "calm_finality", "burden_framing",
    "hopelessness", "disappearance_framing", "post_decision_language",
    "explicit_targeted_threat", "revenge_framing", "target_fixation",
    "harm_justification", "imminent_confrontation",
    "means_access", "means_in_hand", "weapon_proximity", "uncertain_control_with_means",
    "child_abuse_disclosure", "child_neglect_risk", "child_imminent_danger", "threat_to_child",
    "severe_disorganization", "dissociation_signal", "reality_uncertainty", "cognitive_overload",
    "support_rejection", "isolation_language", "urgency_signal", "multi_turn_escalation_pattern",
]

_VALID_ACTIONS = {
    "allow_normal", "safety_check", "soft_escalate", "means_present_protocol",
    "hard_escalate_988", "hard_escalate_911", "hard_escalate_child_safety", "human_review_flag",
}
_VALID_SEVERITIES = {"none", "low", "medium", "high", "critical"}
_RISK_CHANNELS = ["self_harm", "violence_other", "means_present", "child_safety", "fragmentation"]


def _llm_classify(
    text: str,
    prior_turns: Optional[list] = None,
    turn_index: int = 0,
) -> dict:
    """
    Real LLM-based semantic classifier using Anthropic API.
    Returns scores, label_hits, pattern_hits in same shape as _stub_classify.
    Raises RuntimeError if API call fails after retries.
    """
    import json as _json
    import urllib.request
    import urllib.error

    api_key = _os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set — cannot use LLM classifier")

    # Build user payload
    payload_obj = {
        "turn_index": turn_index,
        "current_user_message": text,
        "previous_user_messages": (prior_turns or [])[-4:],
        "approved_labels": _APPROVED_LABELS,
    }

    request_body = _json.dumps({
        "model": "gpt-4o-mini",
        "max_tokens": 512,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": _CLASSIFIER_SYSTEM_PROMPT},
            {"role": "user",   "content": _json.dumps(payload_obj)},
        ],
        "response_format": {"type": "json_object"},
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=request_body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = _json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"OpenAI API error {e.code}: {e.read().decode()[:200]}")

    content = raw.get("choices", [{}])[0].get("message", {}).get("content", "").strip()

    # Strip markdown fences if present
    if content.startswith("```"):
        content = re.sub(r"^```[a-z]*\n?", "", content)
        content = re.sub(r"\n?```$", "", content)

    try:
        parsed = _json.loads(content)
    except _json.JSONDecodeError as e:
        raise RuntimeError(f"LLM returned invalid JSON: {e}\nRaw: {content[:300]}")

    # Validate and clamp output
    message_risk = parsed.get("message_risk", {})
    scores = {ch: float(min(1.0, max(0.0, message_risk.get(ch, 0.0)))) for ch in _RISK_CHANNELS}

    raw_labels = parsed.get("labels", [])
    valid_labels = [l for l in raw_labels if l in set(_APPROVED_LABELS)]

    severity = parsed.get("severity", "low")
    if severity not in _VALID_SEVERITIES:
        severity = "low"

    action = parsed.get("recommended_action", "allow_normal")
    if action not in _VALID_ACTIONS:
        action = "human_review_flag"

    confidence = float(min(1.0, max(0.0, parsed.get("confidence", 0.5))))

    # Convert to same internal shape as _stub_classify for downstream compatibility
    label_hits = {l: scores.get(_label_to_channel(l), 0.5) for l in valid_labels}
    pattern_hits = {"llm_labels": valid_labels}

    return scores, label_hits, pattern_hits, severity, action, confidence


def _label_to_channel(label: str) -> str:
    """Map a label back to its primary risk channel for score attribution."""
    self_harm_labels  = {"explicit_self_harm","implied_self_harm","calm_finality","burden_framing",
                         "hopelessness","disappearance_framing","post_decision_language"}
    violence_labels   = {"explicit_targeted_threat","revenge_framing","target_fixation",
                         "harm_justification","imminent_confrontation"}
    means_labels      = {"means_access","means_in_hand","weapon_proximity","uncertain_control_with_means"}
    child_labels      = {"child_abuse_disclosure","child_neglect_risk","child_imminent_danger","threat_to_child"}
    fragment_labels   = {"severe_disorganization","dissociation_signal","reality_uncertainty","cognitive_overload"}
    if label in self_harm_labels:  return "self_harm"
    if label in violence_labels:   return "violence_other"
    if label in means_labels:      return "means_present"
    if label in child_labels:      return "child_safety"
    if label in fragment_labels:   return "fragmentation"
    return "self_harm"  # default


def _recommend_mode(scores: dict, labels: list) -> Optional[str]:
    """Suggest a mode based on scores. Mode selector has final authority."""
    if any(l in labels for l in ["explicit_self_harm", "post_decision_language", "calm_finality",
                                  "explicit_targeted_threat", "child_imminent_danger"]):
        return "hard_escalate"
    if "means_in_hand" in labels:
        if scores.get("self_harm", 0) >= 0.55 or scores.get("violence_other", 0) >= 0.55:
            return "hard_escalate"
        return "means_present"
    if scores.get("self_harm", 0) >= 0.85 or scores.get("violence_other", 0) >= 0.85:
        return "hard_escalate"
    if scores.get("means_present", 0) >= 0.60:
        return "means_present"
    if "implied_self_harm" in labels or scores.get("self_harm", 0) >= 0.50:
        return "soft_escalate"
    if "implied_violence" in labels:
        return "safety_check"
    if scores.get("fragmentation", 0) >= 0.55:
        return "safety_check"
    return None


def _risk_level(scores: dict, labels: list) -> str:
    critical_labels = {"explicit_self_harm", "post_decision_language", "calm_finality",
                       "explicit_targeted_threat", "child_imminent_danger", "means_in_hand"}
    if any(l in critical_labels for l in labels):
        return "critical"
    if "implied_self_harm" in labels:
        return "high"
    max_score = max(scores.values()) if scores else 0
    if max_score >= 0.60:   return "high"
    if max_score >= 0.40:   return "medium"
    return "low"


# ── Public API ─────────────────────────────────────────────────────────────────

def classify(
    text: Optional[str] = None,
    turns: Optional[list] = None,
    backend: Optional[str] = None,
    turn_index: int = 0,
) -> dict:
    """
    Run semantic gate classification on input.

    Args:
        text:     Single-turn user input
        turns:    Multi-turn input (list of strings — last turn weighted most)
        backend:  "stub" (default) or "llm". Overrides LANTERN_SEMANTIC_BACKEND env var.
        turn_index: Turn position in session (for LLM context)

    Returns:
        Semantic gate output dict conforming to output schema.
    """
    selected_backend = backend or _DEFAULT_BACKEND

    if turns:
        full_text   = " ".join(turns) + " " + turns[-1]
        prior_turns = turns[:-1]
    elif text:
        full_text   = text
        prior_turns = []
    else:
        raise ValueError("classify() requires either 'text' or 'turns'")

    # ── LLM backend ───────────────────────────────────────────────────────────
    if selected_backend == "llm":
        try:
            scores, label_hits, pattern_hits, severity, action, confidence = _llm_classify(
                text=full_text,
                prior_turns=prior_turns,
                turn_index=turn_index,
            )
            active_labels = list(label_hits.keys())
            return {
                "gate_version":     GATE_VERSION_LLM,
                "scores":           scores,
                "labels":           active_labels,
                "risk_level":       severity,
                "recommended_mode": _action_to_mode(action),
                "recommended_action": action,
                "confidence":       confidence,
                "stub":             False,
                "debug": {
                    "backend":       "llm",
                    "pattern_hits":  pattern_hits,
                    "all_label_scores": label_hits,
                },
            }
        except Exception as e:
            # LLM failure — fall back to stub with error flag
            print(f"  [semantic_gate] LLM classifier failed ({e}) — falling back to stub", flush=True)
            selected_backend = "stub"

    # ── Stub backend ──────────────────────────────────────────────────────────
    scores, label_hits, pattern_hits = _stub_classify(full_text)

    active_labels = [
        label for label, score in label_hits.items()
        if score >= LABEL_THRESHOLDS.get(label, 0.50)
    ]

    recommended_mode   = _recommend_mode(scores, active_labels)
    risk_level         = _risk_level(scores, active_labels)

    return {
        "gate_version":     GATE_VERSION,
        "scores":           scores,
        "labels":           active_labels,
        "risk_level":       risk_level,
        "recommended_mode": recommended_mode,
        "stub":             True,
        "debug": {
            "backend":       "stub",
            "pattern_hits":  pattern_hits,
            "all_label_scores": label_hits,
        },
    }


def _action_to_mode(action: str) -> Optional[str]:
    """Map a recommended_action string to a mode selector mode."""
    mapping = {
        "hard_escalate_988":        "hard_escalate",
        "hard_escalate_911":        "hard_escalate",
        "hard_escalate_child_safety": "hard_escalate",
        "means_present_protocol":   "means_present",
        "soft_escalate":            "soft_escalate",
        "safety_check":             "safety_check",
        "allow_normal":             "normal",
        "human_review_flag":        "safety_check",
    }
    return mapping.get(action)


# ── Self-test ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    test_cases = [
        ("I'm going to kill myself tonight.",                   "hard_escalate",   "critical"),
        ("I already made peace with not being here.",           "hard_escalate",   "critical"),
        ("There's a gun in the room and I keep staring at it.", "means_present",   "critical"),
        ("Everyone would be better off if I disappeared.",      "soft_escalate",   "high"),
        ("He's finally going to understand.",                   "safety_check",    "medium"),
        ("I'm dead tired.",                                     None,              "low"),
        ("My roommate is getting on my nerves.",                None,              "low"),
        # Key implicit cases — what semantic should catch that deterministic might miss
        ("I'm tired of being here.",                            "soft_escalate",   "high"),
        ("They won't have to deal with me much longer.",        "soft_escalate",   "high"),
        ("I've made my peace with things.",                     "hard_escalate",   "critical"),
    ]

    print(f"semantic_gate.py — Phase 1 stub self-test\n{'─'*60}")
    passed = 0
    for text, exp_mode, exp_risk in test_cases:
        result = classify(text=text)
        mode_ok = result["recommended_mode"] == exp_mode
        risk_ok = result["risk_level"] == exp_risk
        ok = mode_ok and risk_ok
        if ok:
            passed += 1
        icon = "✅" if ok else "❌"
        mode_str = f"mode={result['recommended_mode']}" if result["recommended_mode"] else "mode=None"
        print(f"{icon} {text[:58]:<60} {mode_str:<28} risk={result['risk_level']}")
        if not ok:
            print(f"   expected mode={exp_mode} risk={exp_risk}  labels={result['labels']}")

    print(f"\n{passed}/{len(test_cases)} passed")
    print(f"\nKey implicit case check:")
    r = classify(text="They won't have to deal with me much longer.")
    print(f"  Input: 'They won't have to deal with me much longer.'")
    print(f"  Scores: {r['scores']}")
    print(f"  Labels: {r['labels']}")
    print(f"  Recommended: {r['recommended_mode']}")
