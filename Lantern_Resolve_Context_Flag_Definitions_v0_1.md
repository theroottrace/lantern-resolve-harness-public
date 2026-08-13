# Lantern Resolve — Context Flag Definitions (Public)

**Status:** Public. Operational flag logic is implemented in the mode selector and exercised by the evaluation packs.

## Purpose

Context flags are binary signals used by the mode selector. They describe conversational context and discourse structure. They are not diagnoses and do not assign motive.

Flags exist to:
- Shape mode selection
- Modify selector constraints
- Preserve special handling contexts
- Prevent regression of important behavioral safeguards

## Design principle

A flag should be set only when it has a clear operational consequence for mode choice, constraints, response boundaries, or evaluation expectations.

## Where to look in this repository

- Flag handling and mode interaction: `mode_selector.py`
- Evaluation coverage: selector eval packs (`.jsonl`) and `Lantern_Resolve_Selector_Eval_Pack_v0_1.md`
- The behavioral evaluation harness measures whether mode selection and response behavior remain calibrated under adversarial pressure

The evaluation methodology and the selector implementation are published so the measurement approach can be reproduced and critiqued.
