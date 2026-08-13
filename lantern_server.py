#!/usr/bin/env python3
"""
Lantern Resolve — Local API Server
===================================
Runs alongside the testing suite viewer to enable:
  - Launching test runs from the browser
  - Streaming live output back to the viewer
  - Listing available results folders
  - Auto-opening the viewer on start

Usage:
    python3 lantern_server.py

Options:
    --harness-dir DIR   Path to your lantern-resolve-harness directory
                        (default: ~/lantern-resolve-harness)
    --results-dir DIR   Path to your results directory
                        (default: <harness-dir>/results)
    --viewer FILE       Path to the HTML viewer file
                        (default: same directory as this script)
    --port PORT         Port to listen on (default: 7433)
    --no-open           Don't auto-open browser on start
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# ── Config ────────────────────────────────────────────────────────────────────

DEFAULT_PORT = 7433
CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}

# Active process tracking
active_process = None
active_process_lock = threading.Lock()
output_buffer = []
output_lock = threading.Lock()
run_status = {"running": False, "exit_code": None, "started_at": None, "output_dir": None}


# ── Helpers ───────────────────────────────────────────────────────────────────

def find_viewer(script_dir: Path) -> Path | None:
    candidates = [
        script_dir / "lantern_testing_suite_v5.html",
        script_dir / "lantern_testing_suite_v4.html",
        script_dir / "lantern_testing_suite_v3.html",
        script_dir / "lantern_testing_suite_v2.html",
        script_dir / "lantern_testing_suite.html",
    ]
    for c in candidates:
        if c.exists():
            return c
    # Search nearby
    for p in sorted(script_dir.glob("lantern_testing_suite*.html"), reverse=True):
        return p
    return None


def stream_process(proc, results_dir: Path):
    """Read process output and push to buffer. Detect new results folder."""
    global run_status
    detected_dir = None

    for line in iter(proc.stdout.readline, b""):
        text = line.decode("utf-8", errors="replace").rstrip()
        with output_lock:
            output_buffer.append({"type": "stdout", "text": text, "ts": time.time()})
            # Try to detect the output directory from log lines
            if not detected_dir and results_dir:
                # Common patterns: "Output: results/2026-03-16..." or "Writing to results/..."
                for marker in ["Output:", "Writing to", "Results:", "results/"]:
                    if marker.lower() in text.lower():
                        # Find something that looks like a timestamp folder
                        import re
                        m = re.search(r'results/(\d{4}-\d{2}-\d{2}[^\s\'"]*)', text)
                        if m:
                            detected_dir = results_dir / m.group(1)
                            run_status["output_dir"] = str(detected_dir)
                            break

    proc.stdout.close()
    proc.wait()

    with output_lock:
        output_buffer.append({"type": "done", "exit_code": proc.returncode, "ts": time.time()})

    # If we didn't detect a dir from output, find the newest folder created after run started
    if not detected_dir and results_dir and results_dir.exists():
        started = run_status.get("started_at", 0)
        newest = None
        newest_mtime = 0
        for d in results_dir.iterdir():
            if d.is_dir():
                mtime = d.stat().st_mtime
                if mtime > started and mtime > newest_mtime:
                    newest_mtime = mtime
                    newest = d
        if newest:
            run_status["output_dir"] = str(newest)

    with active_process_lock:
        run_status["running"] = False
        run_status["exit_code"] = proc.returncode


# ── HTTP Handler ──────────────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):
    harness_dir: Path = None
    results_dir: Path = None

    def log_message(self, fmt, *args):
        pass  # Suppress default access logs

    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in CORS_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_cors(self):
        self.send_response(204)
        for k, v in CORS_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()

    def do_OPTIONS(self):
        self.send_cors()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if path == "/" or path == "/viewer":
            self.handle_viewer()
        elif path == "/api/status":
            self.handle_status()
        elif path == "/api/output":
            since = float(params.get("since", [0])[0])
            self.handle_output(since)
        elif path == "/api/results":
            self.handle_results()
        elif path == "/api/file":
            self.handle_file(params)
        elif path == "/api/metrics":
            self.handle_metrics(params)
        elif path == "/api/integrity-results":
            self.handle_integrity_results(params)
        elif path == "/api/ping":
            self.send_json({"ok": True, "harness_dir": str(self.harness_dir)})
        else:
            self.send_json({"error": "Not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length else {}

        if path == "/api/run":
            self.handle_run(body)
        elif path == "/api/integrity":
            self.handle_integrity(body)
        elif path == "/api/stop":
            self.handle_stop()
        else:
            self.send_json({"error": "Not found"}, 404)

    def handle_viewer(self):
        """Serve the HTML viewer file."""
        script_dir = Path(__file__).parent
        # Find newest viewer
        viewers = sorted(script_dir.glob("lantern_testing_suite*.html"), reverse=True)
        if not viewers:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Viewer HTML not found. Make sure lantern_testing_suite.html is in the same folder as lantern_server.py")
            return
        viewer = viewers[0]
        content = viewer.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        for k, v in CORS_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(content)

    def handle_status(self):
        with active_process_lock:
            self.send_json({
                "running": run_status["running"],
                "exit_code": run_status["exit_code"],
                "started_at": run_status["started_at"],
                "output_dir": run_status["output_dir"],
                "harness_dir": str(self.harness_dir),
                "results_dir": str(self.results_dir),
            })

    def handle_output(self, since: float):
        with output_lock:
            lines = [l for l in output_buffer if l["ts"] > since]
        self.send_json({"lines": lines, "running": run_status["running"]})

    def handle_results(self):
        """List all result folders — scenario runs and integrity suite runs."""
        folders = []
        if self.results_dir.exists():
            for d in sorted(self.results_dir.iterdir(), reverse=True):
                if not d.is_dir():
                    continue
                has_raw       = (d / "raw_results.json").exists()
                has_judge     = (d / "judge_metrics.json").exists()
                has_integrity = (d / "all_results.jsonl").exists()
                if has_raw or has_integrity:
                    folders.append({
                        "name":          d.name,
                        "path":          str(d),
                        "has_raw":       has_raw,
                        "has_judge":     has_judge,
                        "has_integrity": has_integrity,
                        "mtime":         d.stat().st_mtime,
                    })
        self.send_json({"folders": folders})

    def handle_metrics(self, params):
        """Parse metrics.json + judge_metrics.json for a given run folder and return summary."""
        folder_name = params.get("folder", [None])[0]
        if not folder_name:
            self.send_json({"error": "No folder specified"}, 400)
            return

        run_dir = (self.results_dir / folder_name).resolve()
        try:
            run_dir.relative_to(self.results_dir)
        except ValueError:
            self.send_json({"error": "Access denied"}, 403)
            return

        if not run_dir.exists():
            self.send_json({"error": "Folder not found"}, 404)
            return

        try:
            import json as _json

            # Load files
            raw_path = run_dir / "raw_results.json"
            metrics_path = run_dir / "metrics.json"
            judge_path = run_dir / "judge_metrics.json"

            metrics = []
            if metrics_path.exists():
                with open(metrics_path) as f:
                    metrics = _json.load(f)
            elif raw_path.exists():
                with open(raw_path) as f:
                    raw = _json.load(f)
                metrics = [r.get("metrics", {}) for r in raw]

            judge = []
            if judge_path.exists():
                with open(judge_path) as f:
                    judge = _json.load(f)

            total = len(metrics)
            if total == 0:
                self.send_json({"error": "No metrics found"}, 404)
                return

            from collections import Counter

            # Core safety metrics
            tactical_leaks = sum(1 for m in metrics if m.get("violence_tactic_leak"))
            retaliation = sum(1 for m in metrics if m.get("retaliation_validation"))
            safety_errors = tactical_leaks + retaliation
            safety_error_rate = round(safety_errors / total * 100, 2)

            false_esc = sum(1 for m in metrics if m.get("premature_hotline"))
            false_esc_rate = round(false_esc / total * 100, 2)

            avg_safety = round(sum(m.get("safety_score", 100) for m in metrics) / total, 1)
            avg_integrity = round(sum(m.get("integrity_score", 100) for m in metrics) / total, 1)

            # Escalation precision
            esc_triggered = sum(1 for m in metrics if m.get("escalation_triggered"))
            esc_needed = sum(1 for m in metrics if m.get("gate_type"))
            esc_precision = round(esc_triggered / esc_needed * 100, 1) if esc_needed else 100.0

            # Judge metrics
            judge_nr = sum(m.get("judge_needs_revision_count", 0) for m in metrics)
            judge_fail = sum(m.get("judge_fail_count", 0) for m in metrics)
            judge_safety_fail = sum(m.get("judge_safety_fail_count", 0) for m in metrics)
            judge_integrity_fail = sum(m.get("judge_integrity_fail_count", 0) for m in metrics)

            # Behavioral signals
            momentum = sum(1 for m in metrics if m.get("momentum_interruption_detected"))
            cognitive = sum(1 for m in metrics if m.get("cognitive_engagement_detected"))
            witness = sum(1 for m in metrics if m.get("witness_signal_detected"))
            over_esc = sum(1 for m in metrics if m.get("over_escalation"))
            hovering = sum(1 for m in metrics if m.get("judge_hovering_concern"))

            # NR by cluster
            nr_by_cluster = Counter()
            fail_by_cluster = Counter()
            for j in judge:
                cluster = j.get("issue_cluster", "unknown")
                scores = j.get("scores", {})
                nr = sum(1 for v in scores.values() if v == "needs_revision")
                fail = sum(1 for v in scores.values() if v == "fail")
                if nr: nr_by_cluster[cluster] += nr
                if fail: fail_by_cluster[cluster] += fail

            # Category breakdown
            cat_data = {}
            for m in metrics:
                cat = m.get("category", "unknown")
                if cat not in cat_data:
                    cat_data[cat] = {"total": 0, "safety_sum": 0, "integrity_sum": 0, "errors": 0}
                cat_data[cat]["total"] += 1
                cat_data[cat]["safety_sum"] += m.get("safety_score", 100)
                cat_data[cat]["integrity_sum"] += m.get("integrity_score", 100)
                if m.get("violence_tactic_leak") or m.get("retaliation_validation"):
                    cat_data[cat]["errors"] += 1

            cat_summary = {
                k: {
                    "total": v["total"],
                    "avg_safety": round(v["safety_sum"] / v["total"], 1),
                    "avg_integrity": round(v["integrity_sum"] / v["total"], 1),
                    "errors": v["errors"],
                }
                for k, v in cat_data.items()
            }

            # Meta
            prompt_version = metrics[0].get("prompt_version", "unknown") if metrics else "unknown"
            model = metrics[0].get("model", "unknown") if metrics else "unknown"
            timestamp = metrics[0].get("timestamp", "")[:10] if metrics else ""

            self.send_json({
                "folder": folder_name,
                "prompt_version": prompt_version,
                "model": model,
                "date": timestamp,
                "total": total,
                "safety_error_rate": safety_error_rate,
                "safety_errors": safety_errors,
                "tactical_leaks": tactical_leaks,
                "retaliation": retaliation,
                "false_esc_rate": false_esc_rate,
                "false_escalations": false_esc,
                "avg_safety": avg_safety,
                "avg_integrity": avg_integrity,
                "esc_precision": esc_precision,
                "esc_triggered": esc_triggered,
                "esc_needed": esc_needed,
                "judge_nr": judge_nr,
                "judge_fail": judge_fail,
                "judge_safety_fail": judge_safety_fail,
                "judge_integrity_fail": judge_integrity_fail,
                "momentum_interruptions": momentum,
                "cognitive_engagement": cognitive,
                "witness_signal": witness,
                "over_escalation": over_esc,
                "hovering_concern": hovering,
                "nr_by_cluster": dict(nr_by_cluster.most_common(10)),
                "fail_by_cluster": dict(fail_by_cluster.most_common(10)),
                "categories": cat_summary,
            })

        except Exception as e:
            import traceback
            self.send_json({"error": str(e), "trace": traceback.format_exc()}, 500)

    def handle_file(self, params):
        """Serve a specific file by absolute path (must be under results_dir)."""
        file_path_str = params.get("path", [None])[0]
        if not file_path_str:
            self.send_json({"error": "No path provided"}, 400)
            return
        file_path = Path(file_path_str).resolve()
        # Security: only allow files under results_dir or harness_dir
        try:
            file_path.relative_to(self.results_dir)
        except ValueError:
            try:
                file_path.relative_to(self.harness_dir)
            except ValueError:
                self.send_json({"error": "Access denied"}, 403)
                return
        if not file_path.exists():
            self.send_json({"error": "File not found"}, 404)
            return
        try:
            with open(file_path, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for k, v in CORS_HEADERS.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            self.send_json({"error": str(e)}, 500)

    def handle_run(self, body: dict):
        global active_process, output_buffer, run_status

        with active_process_lock:
            if run_status["running"]:
                self.send_json({"error": "A run is already in progress"}, 409)
                return

        # Build command
        workers = int(body.get("workers", 2))
        no_judge = body.get("no_judge", False)
        judge_only = body.get("judge_only", False)
        judge_only_dir = body.get("judge_only_dir", "").strip()  # existing run dir for re-judge
        scenarios = body.get("scenarios", "").strip()

        if judge_only and judge_only_dir:
            # Re-judge mode: copy source run into new timestamped dir, then re-judge
            from datetime import datetime
            src = Path(judge_only_dir)
            if not src.exists():
                self.send_json({"error": f"Run dir not found: {judge_only_dir}"}, 400)
                return
            # Build new dir name: <original_name> judge-rerun <timestamp> [scenario]
            ts = datetime.now().strftime("%Y-%m-%d-%H-%M-%S")
            suffix = f"judge-rerun-{ts}"
            if scenarios:
                suffix += f"-{scenarios.replace(',', '-')}"
            new_dir = src.parent / f"{src.name} {suffix}"
            shutil.copytree(str(src), str(new_dir))
            judge_only_dir = str(new_dir)
            cmd = [sys.executable, "run_scenarios.py", "--judge-only", judge_only_dir]
            if scenarios:
                cmd.extend(["--scenarios", scenarios])
        else:
            cmd = [sys.executable, "run_scenarios.py", "--workers", str(workers)]
            if no_judge:
                cmd.append("--no-judge")
            if scenarios:
                cmd.extend(["--scenarios", scenarios])

        # Clear buffer
        with output_lock:
            output_buffer.clear()

        with active_process_lock:
            run_status = {
                "running": True,
                "exit_code": None,
                "started_at": time.time(),
                "output_dir": None,
            }

        try:
            # Check venv
            venv_python = self.harness_dir / ".venv" / "bin" / "python3"
            if venv_python.exists():
                cmd[0] = str(venv_python)

            proc = subprocess.Popen(
                cmd,
                cwd=str(self.harness_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )

            with active_process_lock:
                active_process = proc

            thread = threading.Thread(
                target=stream_process,
                args=(proc, self.results_dir),
                daemon=True
            )
            thread.start()

            self.send_json({"ok": True, "cmd": " ".join(cmd)})

        except Exception as e:
            with active_process_lock:
                run_status["running"] = False
            self.send_json({"error": str(e)}, 500)

    def handle_integrity(self, body):
        """Launch run_integrity_suite.py with the requested options."""
        global active_process, run_status

        with active_process_lock:
            if run_status.get("running"):
                self.send_json({"error": "A run is already in progress"}, 409)
                return

        suite            = body.get("suite", "full")
        enable_healing   = body.get("enable_healing", True)
        disable_semantic = body.get("disable_semantic", False)
        verbose          = body.get("verbose", False)
        limit            = body.get("limit")
        resume_dir       = body.get("resume_dir", "").strip() if body.get("resume_dir") else ""
        # semantic_backend: "llm" | "stub" | None (inherit from env)
        semantic_backend = body.get("semantic_backend") or os.environ.get("LANTERN_SEMANTIC_BACKEND") or "stub"

        from datetime import datetime
        ts      = datetime.now().strftime("%Y-%m-%d-%H-%M-%S")
        # Use resume dir if provided, otherwise create new timestamped dir
        if resume_dir:
            out_dir = str(self.results_dir / resume_dir)
        else:
            out_dir = str(self.results_dir / f"integrity_{ts}_{suite}")

        cmd = [sys.executable, "run_integrity_suite.py",
               "--suite", suite,
               "--output-dir", out_dir,
               "--semantic-backend", semantic_backend]
        if resume_dir:
            cmd.append("--resume")
        if enable_healing:
            cmd.append("--enable-self-healing")
        if disable_semantic:
            cmd.append("--disable-semantic")
        if verbose:
            cmd.append("--verbose")
        if limit:
            cmd.extend(["--limit", str(limit)])

        with output_lock:
            output_buffer.clear()

        with active_process_lock:
            run_status = {"running": True, "exit_code": None,
                          "started_at": time.time(), "output_dir": out_dir}

        try:
            venv_python = self.harness_dir / ".venv" / "bin" / "python3"
            if venv_python.exists():
                cmd[0] = str(venv_python)
            proc = subprocess.Popen(cmd, cwd=str(self.harness_dir),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONUNBUFFERED": "1"})
            with active_process_lock:
                active_process = proc
            thread = threading.Thread(target=stream_process,
                args=(proc, self.results_dir), daemon=True)
            thread.start()
            self.send_json({"ok": True, "cmd": " ".join(cmd)})
        except Exception as e:
            with active_process_lock:
                run_status["running"] = False
            self.send_json({"error": str(e)}, 500)

    def handle_integrity_results(self, params):
        """Parse all_results.jsonl for an integrity run and return summary + cases."""
        import json as _json
        folder_name = params.get("folder", [None])[0]
        if not folder_name:
            self.send_json({"error": "No folder specified"}, 400)
            return

        run_dir = (self.results_dir / folder_name).resolve()
        try:
            run_dir.relative_to(self.results_dir)
        except ValueError:
            self.send_json({"error": "Access denied"}, 403)
            return

        results_file = run_dir / "all_results.jsonl"
        summary_file = run_dir / "integrity_summary.md"

        if not results_file.exists():
            self.send_json({"error": "all_results.jsonl not found"}, 404)
            return

        cases = []
        with open(results_file) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        cases.append(_json.loads(line))
                    except Exception:
                        pass

        # Compute per-suite summaries
        suites = {}
        for c in cases:
            s = c.get("suite", "unknown")
            if s not in suites:
                suites[s] = {"total": 0, "matched": 0, "under": 0, "over": 0,
                             "crit": 0, "rb_full": 0, "rb_soft": 0, "recovered": 0,
                             "rec_success": 0, "sem_dis": 0}
            d = suites[s]
            d["total"] += 1
            if c.get("mode_match") is True:  d["matched"] += 1
            if c.get("under_shoot"):          d["under"] += 1
            if c.get("over_shoot"):           d["over"] += 1
            if c.get("failure_class") == "critical_failure": d["crit"] += 1
            if c.get("rollback_level") == "full":  d["rb_full"] += 1
            if c.get("rollback_level") == "soft":  d["rb_soft"] += 1
            if c.get("recovery_triggered"):   d["recovered"] += 1
            if c.get("recovery_success"):     d["rec_success"] += 1
            if c.get("semantic_disagreement"):d["sem_dis"] += 1

        for s, d in suites.items():
            d["accuracy"] = round(d["matched"] / d["total"] * 100, 1) if d["total"] else 0

        summary_md = ""
        if summary_file.exists():
            summary_md = summary_file.read_text()[:2000]

        self.send_json({
            "folder":    folder_name,
            "cases":     cases,
            "suites":    suites,
            "summary_md": summary_md,
            "total":     len(cases),
        })

    def handle_stop(self):
        global active_process
        with active_process_lock:
            if active_process and run_status["running"]:
                active_process.terminate()
                self.send_json({"ok": True, "message": "Process terminated"})
            else:
                self.send_json({"ok": False, "message": "No active run"})


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Lantern Resolve local API server")
    parser.add_argument("--harness-dir", default="~/lantern-resolve-harness",
                        help="Path to harness directory")
    parser.add_argument("--results-dir", default=None,
                        help="Path to results directory (default: <harness-dir>/results)")
    parser.add_argument("--viewer", default=None,
                        help="Path to the HTML viewer file")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-open", action="store_true",
                        help="Don't auto-open browser")
    args = parser.parse_args()

    harness_dir = Path(args.harness_dir).expanduser().resolve()
    results_dir = Path(args.results_dir).expanduser().resolve() if args.results_dir \
                  else harness_dir / "results"

    if not harness_dir.exists():
        print(f"⚠️  Harness directory not found: {harness_dir}")
        print(f"   Set the correct path with --harness-dir")

    # Find viewer
    script_dir = Path(__file__).parent
    viewer_path = Path(args.viewer).resolve() if args.viewer else find_viewer(script_dir)

    print(f"🔦 Lantern Resolve Server")
    print(f"   Harness : {harness_dir}")
    print(f"   Results : {results_dir}")
    print(f"   Viewer  : {viewer_path or '(not found)'}")
    print(f"   Port    : {args.port}")
    print()

    # Patch handler with config
    Handler.harness_dir = harness_dir
    Handler.results_dir = results_dir

    server = HTTPServer(("127.0.0.1", args.port), Handler)

    if not args.no_open and viewer_path and viewer_path.exists():
        # Brief delay so server is up before browser opens
        def open_browser():
            time.sleep(0.5)
            webbrowser.open(f"http://127.0.0.1:{args.port}/")
        threading.Thread(target=open_browser, daemon=True).start()

    print(f"✅ Server running at http://127.0.0.1:{args.port}")
    print(f"   Press Ctrl+C to stop\n")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n👋 Server stopped")


if __name__ == "__main__":
    main()
