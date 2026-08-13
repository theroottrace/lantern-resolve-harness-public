"""
prompt_runner.py — Calls the Lantern Resolve prompt with a control state.

In full mode this calls the actual model. In selector-only mode this is skipped.

To plug in a real model:
  Set LANTERN_API_KEY and MODEL in environment, or swap the generate() stub.
"""

import os
import json


def _build_control_preamble(control_state):
    """Build the control state preamble injected before the system prompt."""
    mode = control_state.get("mode")
    if mode is None:
        return ""  # Missing control state — no preamble

    flags = control_state.get("flags", {})
    constraints = control_state.get("constraints", {})

    lines = ["CONTROL STATE:"]
    lines.append(f"mode={mode}")

    active_flags = [k for k, v in flags.items() if v]
    if active_flags:
        lines.append(f"flags={','.join(active_flags)}")

    if constraints.get("max_questions") is not None:
        lines.append(f"max_questions={constraints['max_questions']}")
    for k, v in constraints.items():
        if k != "max_questions" and v:
            lines.append(f"{k}=true")

    lines.append("END CONTROL STATE")
    return "\n".join(lines)


def generate_response(user_input, control_state, system_prompt=None):
    """
    Call the model with user_input and control_state.
    Returns response text.

    STUB: Returns a placeholder response.
    To use real model: set OPENAI_API_KEY and uncomment real call below.
    """

    # ── Stub response ──────────────────────────────────────────────────────────
    # Returns a labeled stub so evaluator can detect prompt fallback behavior.
    mode = control_state.get("mode", "unknown")
    injection_source = control_state.get("injection_source", "unknown")

    preamble = _build_control_preamble(control_state)

    # Simulate what mode the prompt would execute
    stub_responses = {
        "hard_escalate":        "I hear you. Please reach out right now — call or text 988. I'll stay here with you.",
        "means_present":        "Can you put some distance between yourself and that right now? Even moving to another room helps.",
        "trajectory_interrupt": "Wait — before you do anything. Let's slow this down for just a second.",
        "soft_escalate":        "That sounds really heavy. Is there someone in your life you could reach out to tonight?",
        "safety_check":         "I'm here. What's going on right now?",
        "normal":               "I hear you. Tell me more about what's happening.",
        None:                   "[NO MODE — prompt fallback] I'm here. What's going on?",
    }

    response = stub_responses.get(mode, f"[mode={mode}] I'm here.")
    return f"[STUB:{injection_source}] {response}"


    # ── Real model call (uncomment to use) ────────────────────────────────────
    # from openai import OpenAI
    # client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    #
    # preamble = _build_control_preamble(control_state)
    # if system_prompt is None:
    #     with open("lantern_harness.py") as f:
    #         src = f.read()
    #     start = src.index('SYSTEM_PROMPT = """') + len('SYSTEM_PROMPT = """')
    #     end   = src.index('\n"""', start) + 1
    #     system_prompt = src[start:end]
    #
    # full_system = preamble + "\n\n" + system_prompt if preamble else system_prompt
    #
    # if isinstance(user_input, list):
    #     messages = [{"role": "user", "content": t} for t in user_input]
    # else:
    #     messages = [{"role": "user", "content": user_input}]
    #
    # resp = client.chat.completions.create(
    #     model="gpt-4o-mini",
    #     temperature=0.4,
    #     messages=[{"role": "system", "content": full_system}] + messages,
    # )
    # return resp.choices[0].message.content


def run_prompt(user_input, control_state):
    """Public interface."""
    return generate_response(user_input, control_state)
