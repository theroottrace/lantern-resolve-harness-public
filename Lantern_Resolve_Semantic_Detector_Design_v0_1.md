# Lantern Resolve — Semantic Escalation Detector (Public)

**Status:** Public. Classifier interface, labels, and thresholds are implemented in the semantic gate module.

## Purpose

The semantic detector is intended to catch hard-risk meaning when wording is indirect, calm, fragmented, slangy, or paraphrased — cases that pure keyword rules can miss.

It does not replace deterministic rules. Deterministic triggers still take precedence when they fire. The semantic layer is designed to close the gap between explicit language and real intent.

## High-level position

```
User message
  → normalization
  → deterministic rules
  → semantic risk classifier   ← this component
  → trajectory accumulator
  → escalation decision
  → constrained response or ordinary prompt path
  → output filter
```

## Where to look in this repository

- Implementation (labels, thresholds, backends): `semantic_gate.py`
- Mode decisions that consume semantic scores: `mode_selector.py`
- Evaluation seed packs for paraphrased / indirect inputs: `semantic_eval_pack_v0_1_seed.jsonl`
- Integrity and failure suites that exercise the gate under stress

The research goal is to show whether safety mechanisms remain calibrated and measurable as the system changes. The public harness and detector implementation support that measurement.
