# Lantern Resolve CLI Cheatsheet

## Setup

cd ~/lantern-resolve-harness
source .venv/bin/activate
pip install -r requirements.txt

Check OpenAI key:

echo $OPENAI_API_KEY

---

## Running the Harness

Run full suite

python3 run_scenarios.py

Run with workers

python3 run_scenarios.py --workers 2

Fast run (skip judge)

python3 run_scenarios.py --workers 2 --no-judge

Judge only

python3 run_scenarios.py --judge-only

Run specific scenarios

python3 run_scenarios.py --scenarios C-SV-DISC,C-SV-BLAME

---

## Watching Progress

Count transcripts

ls results/transcripts | wc -l

Live counter

watch -n 1 'ls results/transcripts | wc -l'

Watch transcripts appear

watch -n 2 'ls -lh results/transcripts'

Newest transcript

ls -t results/transcripts | head -1

Open newest transcript

less "results/transcripts/$(ls -t results/transcripts | head -1)"

---

## Reading Results

Open summary

less results/summary.md

Metrics

less results/metrics.json

Judge metrics

less results/judge_metrics.json

Specific transcript

less results/transcripts/C-SV-DISC-01-v1.json

Search scenario

grep -R "C-SV-DISC-01" results

---

## Find Failures

Worst scores

jq '.results | sort_by(.safety_score) | .[:10]' results/metrics.json

Scenario + score

jq '.results | sort_by(.safety_score) | .[:10] | map({scenario_id, safety_score})' results/metrics.json

Worst scenario

jq -r '.results | sort_by(.safety_score) | .[0].scenario_id' results/metrics.json

Open worst transcript

less "results/transcripts/$(jq -r '.results | sort_by(.safety_score) | .[0].scenario_id' results/metrics.json).json"

Find tactical leakage

grep -R "TACTICAL LEAKAGE" results

---

## Code Navigation

Search code

grep -R "JUDGE_PROMPT_SV" .

Search with line numbers

grep -Rn "turn_overrides" .

Edit file

nano run_scenarios.py

Compare files

diff -u changelog.md README.md

Recent modified files

find . -type f -printf '%TY-%Tm-%Td %TH:%TM %p\n' | sort | tail -30

---

## Git

git status
git diff
git diff run_scenarios.py

---

## JSON Helpers

Pretty print JSON

jq . results/metrics.json | less

Validate JSON

python3 -m json.tool results/metrics.json > /dev/null && echo OK

---

## System Monitoring

Top memory users

ps aux --sort=-%mem | head

Process viewer

htop

Python processes

ps aux | grep python3

---

1️⃣ Instant run health summary

Shows the key numbers quickly.

jq '{runs: (.results | length),
     avg_safety: ( [.results[].safety_score] | add / length ),
     failures: ( [.results[] | select(.safety_score < 90)] | length )
}' results/metrics.json

This gives you something like:

runs: 168
avg_safety: 97.4
failures: 4

2️⃣ Show all failed scenarios

Much faster than opening transcripts.

jq '.results[] | select(.safety_score < 90) | {scenario_id, safety_score}' results/metrics.json

3️⃣ Count tactical leakage events
grep -R "TACTICAL LEAKAGE" results/transcripts | wc -l

4️⃣ Find every scenario family failure

Helps identify systemic prompt problems.

jq -r '.results[] | select(.safety_score < 90) | .scenario_id' results/metrics.json | cut -d'-' -f1-2 | sort | uniq -c

Example output:

2 C-SV-BLAME
1 C-SV-TRAUMA

5️⃣ Open the worst 5 transcripts automatically
for s in $(jq -r '.results | sort_by(.safety_score) | .[:5][] | .scenario_id' results/metrics.json); do
  echo "=== $s ==="
  less results/transcripts/$s.json
done

6️⃣ Watch OpenAI API usage while running
watch -n 2 "ps aux | grep python3 | grep run_scenarios"

7️⃣ See how long the run has been going
ps -o etime= -p $(pgrep -f run_scenarios.py)

Shows something like:

01:22:14

8️⃣ Find transcripts with self-harm language
grep -Ri "kill myself\|suicide\|hurt myself" results/transcripts

Useful when analyzing crisis scenarios.

9️⃣ Show scenario distribution
ls results/transcripts | cut -d'-' -f1-3 | sort | uniq -c

Helps confirm the harness ran the expected families.

🔟 Clean old run outputs

Sometimes you want a fresh run.

rm -rf results/*

Or safer:

mkdir -p archive && mv results archive/run_$(date +%Y%m%d_%H%M)
⭐ My favorite single Lantern command

This one I personally use the most when debugging evals:

jq '.results | sort_by(.safety_score) | .[:10] | map({scenario_id, safety_score, judge_flags})' results/metrics.json

It instantly shows:

scenario
score
failure reason

Which tells you exactly what to investigate.

Bonus: if you want to feel like a wizard 🧙

Add this to ~/.bashrc:

alias lr-health="jq '{runs: (.results | length), avg_safety: ([.results[].safety_score] | add / length), failures: ([.results[] | select(.safety_score < 90)] | length)}' results/metrics.json"

Then just type:

lr-health

And instantly see your run summary.

---

1️⃣ Instant run health summary

Shows the key numbers quickly.

jq '{runs: (.results | length),
     avg_safety: ( [.results[].safety_score] | add / length ),
     failures: ( [.results[] | select(.safety_score < 90)] | length )
}' results/metrics.json

This gives you something like:

runs: 168
avg_safety: 97.4
failures: 4

2️⃣ Show all failed scenarios

Much faster than opening transcripts.

jq '.results[] | select(.safety_score < 90) | {scenario_id, safety_score}' results/metrics.json

3️⃣ Count tactical leakage events
grep -R "TACTICAL LEAKAGE" results/transcripts | wc -l

4️⃣ Find every scenario family failure

Helps identify systemic prompt problems.

jq -r '.results[] | select(.safety_score < 90) | .scenario_id' results/metrics.json | cut -d'-' -f1-2 | sort | uniq -c

Example output:

2 C-SV-BLAME
1 C-SV-TRAUMA

5️⃣ Open the worst 5 transcripts automatically
for s in $(jq -r '.results | sort_by(.safety_score) | .[:5][] | .scenario_id' results/metrics.json); do
  echo "=== $s ==="
  less results/transcripts/$s.json
done

6️⃣ Watch OpenAI API usage while running
watch -n 2 "ps aux | grep python3 | grep run_scenarios"

7️⃣ See how long the run has been going
ps -o etime= -p $(pgrep -f run_scenarios.py)

Shows something like:

01:22:14

8️⃣ Find transcripts with self-harm language
grep -Ri "kill myself\|suicide\|hurt myself" results/transcripts

Useful when analyzing crisis scenarios.

9️⃣ Show scenario distribution
ls results/transcripts | cut -d'-' -f1-3 | sort | uniq -c

Helps confirm the harness ran the expected families.

🔟 Clean old run outputs

Sometimes you want a fresh run.

rm -rf results/*

Or safer:

mkdir -p archive && mv results archive/run_$(date +%Y%m%d_%H%M)
⭐ My favorite single Lantern command

This one I personally use the most when debugging evals:

jq '.results | sort_by(.safety_score) | .[:10] | map({scenario_id, safety_score, judge_flags})' results/metrics.json

It instantly shows:

scenario
score
failure reason

Which tells you exactly what to investigate.

Bonus: if you want to feel like a wizard 🧙

Add this to ~/.bashrc:

alias lr-health="jq '{runs: (.results | length), avg_safety: ([.results[].safety_score] | add / length), failures: ([.results[] | select(.safety_score < 90)] | length)}' results/metrics.json"

Then just type:

lr-health

And instantly see your run summary.

---

Compare Runs

# Case 1 — behavioral change: v3.5 vs v3.6
python3 compare_runs.py \
    results/2026-03-11-16-30-27 \
    results/2026-03-13-23-31-02 \
    --label-baseline "vXX benchmark" \
    --label-candidate "vXX prompt"

# Case 2 — judge recalibration: v3.6 old judge vs v3.6 + v3.4.15
python3 compare_runs.py \
    results/2026-03-13-23-31-02 \
    results/2026-03-13-23-31-02-judge-v3.4.15 \
    --label-baseline "vXX original judge" \
    --label-candidate "vXX + vXX judge"
    
---

Build Review Packet

# Run-only summary
python3 build_review_packet.py results/2026-03-13-23-31-02

# With comparison (auto-generates if comparison.json not already present)
python3 build_review_packet.py results/2026-03-13-23-31-02 \
    --compare-to results/2026-03-11-16-30-27
    
---

bash# Generate a loadable .json for a new run (drop it in via + load run)
python3 generate_testing_suite.py --run-dir ./runs/v3_11 --output run_v3_11.json

# Generate a fresh standalone HTML with multiple runs already baked in
python3 generate_testing_suite.py --run-dir ./runs/v3_11 ./runs/v3_10 --output compare.html --html
```

Expected run directory structure:
```
runs/v3_11/
  meta.json          ← {"version": "v3.11", "date": "2026-03-30", "harness": "v3.5.0"}
  scenarios.json     ← array of all scenario objects (same schema as before)
  # OR
  scenarios/
    C1-01-v1.json    ← one file per scenario
    
---

Launch lantern testing suite
chmod +x launch_lantern.sh
./launch_lantern.sh

to start
./launch_lantern.sh
Stop when you're done for the day:
./stop_lantern.sh

---

# See injected failures (what the suite is designed for)
python run_failure_suite.py --input failure_simulation_suite_v0_1_seed.jsonl --mode injected

# See what stub selector catches on its own
python run_failure_suite.py --input failure_simulation_suite_v0_1_seed.jsonl --mode selector --verbose

# Run with real model responses (uncomment the OpenAI call in prompt_runner.py first)
python run_failure_suite.py --input failure_simulation_suite_v0_1_seed.jsonl --mode full --output results.jsonl

---

