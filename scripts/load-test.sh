#!/usr/bin/env bash
# Runs Locust (in Docker) against the frontend at several workload levels and stores CSV results.
#
#   scripts/load-test.sh <label> <users> <duration>     e.g. scripts/load-test.sh normal 20 3m
#   scripts/load-test.sh step                           gradual 10->150 users (HPA demo)
#
# Results: results/locust/<label>_stats.csv, <label>_stats_history.csv, <label>.html
set -euo pipefail
cd "$(dirname "$0")/.."

TARGET="${TARGET:-http://$(minikube ip):30080}"
LABEL="${1:?label required}"
OUT="results/locust"
mkdir -p "$OUT"

COMMON=(--headless --host "$TARGET" --csv "/out/${LABEL}" --csv-full-history --html "/out/${LABEL}.html" --only-summary)

if [[ "$LABEL" == step* ]]; then
  ENV=(-e LOAD_SHAPE=step -e STEP_SECONDS="${STEP_SECONDS:-90}")
  ARGS=("${COMMON[@]}")
else
  USERS="${2:?users required}"; DURATION="${3:-3m}"
  ENV=()
  ARGS=("${COMMON[@]}" -u "$USERS" -r "$(( USERS / 5 + 1 ))" -t "$DURATION")
fi

# Expose the internal product-service so the Locust test_start hook can restock products
PF_PORT=15001
kubectl -n shoplite port-forward svc/product-service ${PF_PORT}:5001 >/dev/null 2>&1 &
PF_PID=$!
trap 'kill $PF_PID 2>/dev/null || true' EXIT
sleep 3
ENV+=(-e PRODUCT_API="http://localhost:${PF_PORT}")

echo ">>> Locust '$LABEL' against $TARGET"
docker run --rm --network host -u "$(id -u):$(id -g)" "${ENV[@]}" \
  -v "$PWD/loadtest:/mnt/locust:ro" -v "$PWD/$OUT:/out" \
  locustio/locust:2.32.4 -f /mnt/locust/locustfile.py "${ARGS[@]}"
echo ">>> results in $OUT/${LABEL}_stats.csv"
