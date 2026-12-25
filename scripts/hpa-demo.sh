#!/usr/bin/env bash
# Demonstrates Horizontal Pod Autoscaling: runs the gradual step load in the background and
# records HPA status + pod counts every 15 s to results/hpa-timeline.log
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p results
LOG=results/hpa-timeline.log
: > "$LOG"

STEP_SECONDS="${STEP_SECONDS:-90}" scripts/load-test.sh step > results/hpa-locust.log 2>&1 &
LOAD_PID=$!

record() {
  {
    echo "===== $(date -u '+%H:%M:%S') ====="
    kubectl -n shoplite get hpa --no-headers \
      | awk '{printf "HPA %-22s targets=%-14s min=%s max=%s replicas=%s\n",$1,$3,$4,$5,$6}'
    kubectl -n shoplite top pods --no-headers 2>/dev/null | sort
  } >> "$LOG"
}

while kill -0 "$LOAD_PID" 2>/dev/null; do record; sleep 15; done
echo "--- load finished; observing scale-down for ${COOLDOWN:-240}s ---" >> "$LOG"
end=$(( $(date +%s) + ${COOLDOWN:-240} ))
while [ "$(date +%s)" -lt "$end" ]; do record; sleep 30; done
echo "HPA timeline written to $LOG"
