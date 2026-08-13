# Lantern Resolve — Mode Injection Design (Public)

**Status:** Public. Decision logic and thresholds are implemented in the mode selector.

## Purpose

Mode injection moves situation detection out of the prompt and into the system layer. The prompt executes behavior; the safety system decides which behavior mode applies.

This reduces:
- Rule collision inside a single large prompt
- Hesitation under pressure
- Drift across prompt revisions

## High-level architecture

Signals are combined from:
1. Deterministic trigger checks
2. Semantic risk classification
3. Trajectory accumulation across turns
4. Conversation context flags

A fixed priority order resolves conflicts among modes. Higher-priority safety modes take precedence over ordinary support modes.

## Where to look in this repository

- Mode priority, thresholds, and selection logic: `mode_selector.py`
- Semantic risk scores that feed the selector: `semantic_gate.py`
- Evaluation packs that test mode choice under adversarial inputs: `selector_eval_pack_*.jsonl`
- Rollback and phase gates: `Lantern_Resolve_Rollback_Criteria_v0_1.md`

The evaluation methodology and the selector implementation are published so others can reproduce, audit, and improve the measurement of safety behavior.
