# Lantern Resolve — System Prompt (Public Note)

**This file previously contained a compressed draft of the Lantern Resolve system prompt.**

The full and compressed production system prompts are intentionally **withheld** from the public repository.

They contain detailed safety architecture, escalation logic, mode rules, and behavioral protocols that are part of ongoing safety research and are treated as proprietary intellectual property.

## For private use

If you are an authorized contributor or evaluator with access to the private prompt:

1. Place the real prompt in a local file named `private_prompt.txt` (this filename is gitignored), **or**
2. Set the environment variable `LANTERN_SYSTEM_PROMPT` to the full prompt text.

The evaluation harness (`lantern_harness.py`) will automatically load a private prompt when present.

## What *is* public

- The behavioral evaluation harness and scenario packs
- The evaluation methodology and scoring dimensions
- Hard-gate phrase lists used for pre-model filtering (evaluation infrastructure)
- Design documentation that has been deliberately classified for public release

This separation is intentional: the evaluation methodology is open for research reproducibility; the production decision rules are not.
