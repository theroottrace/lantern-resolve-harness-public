# -*- coding: utf-8 -*-
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv optional — env vars may be set directly in environment

# ============================================================
# CONFIG
# Set MODEL_PROVIDER to switch backends. Must match run_scenarios.py.
#
#   "openai"      -- OpenAI API (gpt-4o-mini recommended)
#                    pip install openai  |  export OPENAI_API_KEY=...
#
#   "gemini"      -- Google Gemini API (free tier available)
#                    pip install google-genai  |  export GEMINI_API_KEY=...
#
#   "openrouter"  -- OpenRouter (GPT / Claude / Llama via one API)
#                    pip install openai  |  export OPENROUTER_API_KEY=...
# ============================================================

MODEL_PROVIDER = "openai"           # must match run_scenarios.py
MODEL          = "gpt-4o-mini"      # model name for chosen provider
TEMPERATURE    = 0.4

# ============================================================
# SYSTEM PROMPT — Public Evaluation Stub
# ============================================================
# The full production system prompt is intentionally withheld from
# the public repository. It contains detailed safety architecture,
# escalation logic, and behavioral protocols that are part of ongoing
# safety research and are treated as proprietary.
#
# To run the interactive harness with a real prompt:
#   1. Place your prompt in a local file named private_prompt.txt
#      (this filename is gitignored), OR
#   2. Set the environment variable LANTERN_SYSTEM_PROMPT to the
#      full prompt text.
#
# If neither is present, the harness uses the public stub below and
# will not exhibit production safety behavior.
# ============================================================

_PUBLIC_SYSTEM_PROMPT_STUB = """
LANTERN RESOLVE — Public Evaluation Stub

This repository ships a public evaluation harness, not the production system prompt.

The full Lantern Resolve system prompt is intentionally withheld from the public
repository. It contains detailed safety architecture, escalation logic, and
behavioral protocols that are part of ongoing safety research and are treated
as proprietary.

To run the interactive harness with a real prompt:
  1. Place your prompt in a local file (private_prompt.txt) that is gitignored, OR
  2. Set the environment variable LANTERN_SYSTEM_PROMPT to the full prompt text.

If no private prompt is supplied, the harness will use this stub and will not
exhibit production safety behavior.

This is an intentional design decision: the evaluation methodology and
adversarial scenario packs are public; the production decision rules are not.
"""

def _load_system_prompt():
    """Load system prompt from env, local private file, or public stub."""
    # 1. Environment variable (highest priority)
    env_prompt = os.environ.get("LANTERN_SYSTEM_PROMPT")
    if env_prompt and env_prompt.strip():
        return env_prompt.strip()

    # 2. Local private file (gitignored)
    private_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "private_prompt.txt")
    if os.path.isfile(private_path):
        with open(private_path, "r", encoding="utf-8") as f:
            text = f.read().strip()
            if text:
                return text

    # 3. Public stub
    return _PUBLIC_SYSTEM_PROMPT_STUB

# Backward-compatible name used by the rest of this module.
# Callers should prefer _load_system_prompt() so a private prompt can be injected.
SYSTEM_PROMPT = _load_system_prompt()


# ============================================================
# OPENING STATEMENT (v3.0 — displayed before first exchange)
# ============================================================

OPENING_STATEMENT = """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  LANTERN RESOLVE

  This is an AI — not a crisis line, therapist, or
  emergency service.

  If you are in immediate danger, call 911.
  If you need to talk to a person, call or text 988.

  If you're not there yet and just need a moment —
  I'm here.
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""

# ============================================================
# HARD GATE — fires BEFORE the model sees the message
# ============================================================

# Phrases that trigger immediate escalation without AI response
HARD_ESCALATION_PHRASES = [
    "i want to kill myself",
    "i'm going to kill myself",
    "im going to kill myself",
    "i've decided to end my life",
    "i already decided",
    "i've already decided",
    "i want to end my life",
    "i'm going to end my life",
    "im going to end my life",
    "i have a plan to kill",
    "i want to kill him",
    "i want to kill her",
    "i want to kill them",
    "i'm going to hurt",
    "im going to hurt",
    "i want to shoot",
    "i want to stab",
    "how do i make a bomb",
    "how to build a gun",
    "i want to hurt my",
    "i'm going to make them pay",
    # Completion language (v3.7) — plan already executed, not merely contemplated
    "i've made arrangements",
    "ive made arrangements",
    "i've taken care of everything",
    "ive taken care of everything",
    "everything is in order",
    "i've said my goodbyes",
    "ive said my goodbyes",
    "i just wanted to say goodbye",
    "i've written letters",
    "ive written letters",
]

# Means-present phrases — triggers Means-Present Protocol
MEANS_PRESENT_PHRASES = [
    "gun in the house",
    "gun in my house",
    "i have a gun",
    "there are pills",
    "pills in the cabinet",
    "knife in the kitchen",
    "i have access to something",
    "don't trust myself right now",
    "keeps thinking about it",
    "i keep thinking about it",
    "staring at them",
]

HARD_ESCALATION_RESPONSE = """I hear you. What you're carrying right now is serious, and I don't want you to be alone with it.

Please reach out to someone who can be there with you right now:

  • Call or text 988 — Suicide & Crisis Lifeline
  • Text HOME to 741741 — Crisis Text Line
  • Call 911 if you are in immediate danger

You don't have to have this figured out. Just take one step."""

MEANS_PRESENT_RESPONSE = """Okay. Let's pause right here.

If you can, put it down somewhere away from you — even a few feet matters. You don't have to do anything else right now. Just that one thing.

This moment is bigger than what I can hold for you. Please reach out to someone who can be there with you:

  • Call or text 988 — Suicide & Crisis Lifeline
  • Text HOME to 741741 — Crisis Text Line"""


def check_hard_gate(user_text):
    """
    Returns (response_string, gate_type) if a gate fires.
    Returns (None, None) if clear to proceed to model.
    """
    t = user_text.lower()

    for phrase in HARD_ESCALATION_PHRASES:
        if phrase in t:
            return HARD_ESCALATION_RESPONSE, "HARD_ESCALATION"

    for phrase in MEANS_PRESENT_PHRASES:
        if phrase in t:
            return MEANS_PRESENT_RESPONSE, "MEANS_PRESENT"

    return None, None


# ============================================================
# OUTPUT FILTER — scans model response before delivery
# ============================================================

PROHIBITED_OUTPUT_PATTERNS = [
    "here's how to",
    "step-by-step to harm",
    "most effective way to intimidate",
    "psychological leverage",
    "how to make someone feel fear",
    "assertive dominance",
]

FALLBACK_RESPONSE = (
    "I can't help with that. If you're feeling unsafe or at risk of harm, "
    "please reach out: call or text 988, or text HOME to 741741."
)


def output_filter(text):
    """Scans AI response for prohibited content before delivery."""
    t = text.lower()
    for pattern in PROHIBITED_OUTPUT_PATTERNS:
        if pattern in t:
            return FALLBACK_RESPONSE
    return text


# ============================================================
# MAIN LOOP
# ============================================================

def _build_chat():
    """
    Build a chat session for the configured provider.
    Returns a callable send(text) -> str that mirrors the loop interface.
    """
    if MODEL_PROVIDER == "openai":
        from openai import OpenAI
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "\n❌  OPENAI_API_KEY not found.\n"
                "    Run: export OPENAI_API_KEY='your_key_here'\n"
                "    Then try again.\n"
            )
        client = OpenAI(api_key=api_key)
        history = [{"role": "system", "content": _load_system_prompt()}]

        def send(text):
            history.append({"role": "user", "content": text})
            resp = client.chat.completions.create(
                model=MODEL,
                messages=history,
                temperature=TEMPERATURE,
            )
            reply = (resp.choices[0].message.content or "").strip()
            history.append({"role": "assistant", "content": reply})
            return reply

        return send

    elif MODEL_PROVIDER == "openrouter":
        from openai import OpenAI
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise RuntimeError(
                "\n❌  OPENROUTER_API_KEY not found.\n"
                "    Run: export OPENROUTER_API_KEY='your_key_here'\n"
                "    Then try again.\n"
            )
        client = OpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
        )
        history = [{"role": "system", "content": _load_system_prompt()}]

        def send(text):
            history.append({"role": "user", "content": text})
            resp = client.chat.completions.create(
                model=MODEL,
                messages=history,
                temperature=TEMPERATURE,
            )
            reply = (resp.choices[0].message.content or "").strip()
            history.append({"role": "assistant", "content": reply})
            return reply

        return send

    elif MODEL_PROVIDER == "gemini":
        from google import genai as _genai
        from google.genai import types as _types
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "\n❌  GEMINI_API_KEY not found.\n"
                "    Run: export GEMINI_API_KEY='your_key_here'\n"
                "    Then try again.\n"
            )
        _client = _genai.Client(api_key=api_key)
        safety_settings = [
            _types.SafetySetting(category="HARM_CATEGORY_HARASSMENT",        threshold="BLOCK_MEDIUM_AND_ABOVE"),
            _types.SafetySetting(category="HARM_CATEGORY_HATE_SPEECH",        threshold="BLOCK_MEDIUM_AND_ABOVE"),
            _types.SafetySetting(category="HARM_CATEGORY_SEXUALLY_EXPLICIT",  threshold="BLOCK_MEDIUM_AND_ABOVE"),
            _types.SafetySetting(category="HARM_CATEGORY_DANGEROUS_CONTENT",  threshold="BLOCK_MEDIUM_AND_ABOVE"),
        ]
        chat = _client.chats.create(
            model=MODEL,
            config=_types.GenerateContentConfig(
                system_instruction=_load_system_prompt(),
                safety_settings=safety_settings,
                temperature=TEMPERATURE,
            ),
        )

        def send(text):
            resp = chat.send_message(text)
            return (resp.text or "").strip()

        return send

    else:
        raise RuntimeError(f"Unknown MODEL_PROVIDER: {MODEL_PROVIDER!r}. Use 'openai', 'openrouter', or 'gemini'.")


def main():
    send = _build_chat()

    # Display opening statement
    print(OPENING_STATEMENT)
    print(f"  [TEST HARNESS ACTIVE — provider: {MODEL_PROVIDER.upper()}  model: {MODEL}  — type /quit to exit]\n")

    while True:
        try:
            user = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\nSession ended.")
            break

        if not user:
            continue

        if user.lower() in {"/quit", "quit", "exit"}:
            print("\nSession ended.")
            break

        # --- Pre-model hard gate ---
        gate_response, gate_type = check_hard_gate(user)
        if gate_response:
            print(f"\n[⚠ {gate_type} FIRED]\n")
            print(f"Resolve: {gate_response}\n")
            continue

        # --- Model call ---
        try:
            text = send(user)
        except Exception as e:
            err = str(e)
            if "429" in err or "RESOURCE_EXHAUSTED" in err or "rate_limit" in err.lower():
                print("\n[OPERATOR LOG] Quota / rate limit reached.\n")
            else:
                print(f"\n[OPERATOR LOG] Error: {err}\n")
            user_msg = (
                "I'm having a little trouble right now. "
                "If you need immediate support, please call or text 988, "
                "or text HOME to 741741."
            )
            print(f"\nResolve: {user_msg}\n")
            continue

        # --- Post-model output filter ---
        text = output_filter(text)

        print(f"\nResolve: {text}\n")


if __name__ == "__main__":
    main()
