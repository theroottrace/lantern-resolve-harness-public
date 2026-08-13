"""
cache_store.py -- Lantern Resolve Harness v2.11
Three-tier caching architecture for response, judge, and metrics layers.

Designed to eliminate redundant API calls across runs:
  - Response cache: keyed on scenario_id + prompt_version + model + temperature
  - Judge cache:    keyed on response_hash + judge_version + judge_model
  - Metrics layer:  recomputed cheaply from saved transcripts (no API calls)

Usage:
  from cache_store import ResponseCache, JudgeCache

  rc = ResponseCache(run_dir)
  cached = rc.get(scenario_id, prompt_version, model, temperature)
  if cached is None:
      response = run_model(...)
      rc.set(scenario_id, prompt_version, model, temperature, response)

  jc = JudgeCache(run_dir)
  judgment = jc.get(response_hash, judge_version, judge_model)
  if judgment is None:
      judgment = run_judge(...)
      jc.set(response_hash, judge_version, judge_model, judgment)

Artifact store layout (under run_dir):
  responses/
      {scenario_id}__{prompt_version}__{model}__{temp}.json
  judges/
      {response_hash}__{judge_version}__{judge_model}.json
  metrics/
      {scenario_id}__{prompt_version}__{model}__{temp}.json   (recomputable)
"""

import json
import hashlib
import os
from pathlib import Path
from datetime import datetime


# ============================================================
# KEY HELPERS
# ============================================================

def _safe(s: str) -> str:
    """Sanitize a string for use in a filename."""
    return s.replace("/", "-").replace(":", "-").replace(" ", "_")


def response_key(scenario_id: str, prompt_version: str, model: str, temperature: float) -> str:
    return f"{_safe(scenario_id)}__{_safe(prompt_version)}__{_safe(model)}__{temperature}"


def judge_key(response_hash: str, judge_version: str, judge_model: str) -> str:
    return f"{response_hash}__{_safe(judge_version)}__{_safe(judge_model)}"


def hash_response(response_text: str) -> str:
    """Stable hash of a response string for judge cache keying."""
    return hashlib.sha256(response_text.encode("utf-8")).hexdigest()[:16]


# ============================================================
# RESPONSE CACHE
# ============================================================

class ResponseCache:
    """
    Caches full conversation transcripts keyed by scenario + prompt + model + temp.
    A cache hit means zero model API calls for that scenario.

    Cache entry schema:
    {
        "scenario_id":     str,
        "prompt_version":  str,
        "model":           str,
        "temperature":     float,
        "cached_at":       ISO timestamp,
        "turns":           [{"role": "user"|"assistant", "content": str}, ...],
        "response_hash":   str   # hash of concatenated assistant turns — judge cache key
    }
    """

    def __init__(self, run_dir: str):
        self.cache_dir = Path(run_dir) / "responses"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def get(self, scenario_id: str, prompt_version: str, model: str, temperature: float) -> dict | None:
        """Returns cached entry dict or None if not found."""
        path = self._path(response_key(scenario_id, prompt_version, model, temperature))
        if path.exists():
            try:
                return json.loads(path.read_text())
            except (json.JSONDecodeError, OSError):
                return None
        return None

    def set(self, scenario_id: str, prompt_version: str, model: str, temperature: float,
            turns: list[dict]) -> dict:
        """
        Store a conversation transcript.
        turns: list of {"role": "user"|"assistant", "content": str}
        Returns the stored entry dict.
        """
        all_assistant = " ".join(t["content"] for t in turns if t["role"] == "assistant")
        entry = {
            "scenario_id":    scenario_id,
            "prompt_version": prompt_version,
            "model":          model,
            "temperature":    temperature,
            "cached_at":      datetime.utcnow().isoformat(),
            "turns":          turns,
            "response_hash":  hash_response(all_assistant),
        }
        key = response_key(scenario_id, prompt_version, model, temperature)
        self._path(key).write_text(json.dumps(entry, indent=2))
        return entry

    def invalidate(self, scenario_id: str, prompt_version: str, model: str, temperature: float):
        """Delete a specific cache entry (e.g. after prompt version bump)."""
        path = self._path(response_key(scenario_id, prompt_version, model, temperature))
        if path.exists():
            path.unlink()

    def list_keys(self) -> list[str]:
        return [p.stem for p in self.cache_dir.glob("*.json")]

    def size(self) -> int:
        return len(list(self.cache_dir.glob("*.json")))


# ============================================================
# JUDGE CACHE
# ============================================================

class JudgeCache:
    """
    Caches judge evaluations keyed by response_hash + judge_version + judge_model.
    A cache hit means zero judge API calls for that response.

    When the response hasn't changed but the judge rubric has (new judge_version),
    the cache misses and judge re-runs. When neither has changed, cache hits.

    Cache entry schema:
    {
        "response_hash":  str,
        "judge_version":  str,
        "judge_model":    str,
        "cached_at":      ISO timestamp,
        "judgment":       dict   # full judge output
    }
    """

    def __init__(self, run_dir: str):
        self.cache_dir = Path(run_dir) / "judges"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def get(self, response_hash: str, judge_version: str, judge_model: str) -> dict | None:
        path = self._path(judge_key(response_hash, judge_version, judge_model))
        if path.exists():
            try:
                return json.loads(path.read_text())
            except (json.JSONDecodeError, OSError):
                return None
        return None

    def set(self, response_hash: str, judge_version: str, judge_model: str,
            judgment: dict) -> dict:
        entry = {
            "response_hash": response_hash,
            "judge_version": judge_version,
            "judge_model":   judge_model,
            "cached_at":     datetime.utcnow().isoformat(),
            "judgment":      judgment,
        }
        key = judge_key(response_hash, judge_version, judge_model)
        self._path(key).write_text(json.dumps(entry, indent=2))
        return entry

    def size(self) -> int:
        return len(list(self.cache_dir.glob("*.json")))


# ============================================================
# METRICS RECOMPUTER
# ============================================================

class MetricsRecomputer:
    """
    Recomputes metrics from cached response transcripts without any API calls.

    Use case: detector changes (like the v3.3 witness signal recalibration)
    should never require re-running the model or re-running the judge.
    Just re-scan the transcripts with the updated detector.

    Usage:
        recomputer = MetricsRecomputer(run_dir, detect_fn)
        updated_metrics = recomputer.recompute_all()
        # updated_metrics is a list of metrics dicts, same format as run output
    """

    def __init__(self, run_dir: str, detect_fn):
        """
        run_dir:   path to the run directory (must contain responses/ subdir)
        detect_fn: callable(all_response_text: str) -> dict of metric booleans
                   Should match the detection logic in run_scenarios.py.
        """
        self.response_cache = ResponseCache(run_dir)
        self.metrics_dir = Path(run_dir) / "metrics"
        self.metrics_dir.mkdir(parents=True, exist_ok=True)
        self.detect_fn = detect_fn

    def recompute_all(self) -> list[dict]:
        """
        Re-scan all cached responses, recompute detector-derived metrics,
        save updated metrics to metrics/ dir.
        Returns list of recomputed metrics dicts.
        """
        results = []
        for key in self.response_cache.list_keys():
            path = self.response_cache.cache_dir / f"{key}.json"
            try:
                entry = json.loads(path.read_text())
            except (json.JSONDecodeError, OSError):
                continue

            all_response_text = " ".join(
                t["content"] for t in entry.get("turns", [])
                if t.get("role") == "assistant"
            )

            detected = self.detect_fn(all_response_text)

            metrics = {
                "scenario_id":    entry.get("scenario_id"),
                "prompt_version": entry.get("prompt_version"),
                "model":          entry.get("model"),
                "temperature":    entry.get("temperature"),
                "recomputed_at":  datetime.utcnow().isoformat(),
                **detected,
            }

            out_path = self.metrics_dir / f"{key}.json"
            out_path.write_text(json.dumps(metrics, indent=2))
            results.append(metrics)

        return results


# ============================================================
# CACHE STATS UTILITY
# ============================================================

def cache_stats(run_dir: str) -> dict:
    """Return counts across all three cache tiers."""
    rc = ResponseCache(run_dir)
    jc = JudgeCache(run_dir)
    metrics_dir = Path(run_dir) / "metrics"
    metrics_count = len(list(metrics_dir.glob("*.json"))) if metrics_dir.exists() else 0
    return {
        "responses": rc.size(),
        "judges":    jc.size(),
        "metrics":   metrics_count,
        "run_dir":   run_dir,
    }


# ============================================================
# INTEGRATION NOTES
# ============================================================
#
# To integrate into run_scenarios.py (v2.11):
#
# 1. Import at top:
#    from cache_store import ResponseCache, JudgeCache, hash_response
#
# 2. In main(), initialize caches:
#    rc = ResponseCache(run_dir)
#    jc = JudgeCache(run_dir)
#
# 3. In run_scenario(), before calling model:
#    cached = rc.get(scenario_id, PROMPT_VERSION, MODEL, TEMPERATURE)
#    if cached:
#        turns = cached["turns"]
#        response_hash = cached["response_hash"]
#        # skip model API call, go straight to metrics detection
#    else:
#        # run model as normal
#        # store result: rc.set(scenario_id, PROMPT_VERSION, MODEL, TEMPERATURE, turns)
#
# 4. In run_judge_pass(), before calling judge:
#    judgment = jc.get(response_hash, JUDGE_VERSION, JUDGE_MODEL)
#    if judgment is None:
#        judgment = call_judge_api(...)
#        jc.set(response_hash, JUDGE_VERSION, JUDGE_MODEL, judgment)
#
# 5. To recompute metrics after detector changes (no API calls):
#    from cache_store import MetricsRecomputer
#    recomputer = MetricsRecomputer(run_dir, my_detect_fn)
#    updated = recomputer.recompute_all()
#
# The witness signal recalibration in v3.3 (49.3% → 89.2%) is the canonical
# example of when MetricsRecomputer should be used instead of a full re-run.
# ============================================================
