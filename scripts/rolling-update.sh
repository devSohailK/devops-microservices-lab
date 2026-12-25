#!/usr/bin/env bash
# Demonstrates a zero-downtime rolling update of the frontend to a new image tag while
# continuously probing the application.
#   scripts/rolling-update.sh <dockerhub-user/shoplite> <new-tag>
# Output: results/rolling-update.log
set -uo pipefail
cd "$(dirname "$0")/.."
PREFIX="${1:?image prefix, e.g. user/shoplite}"
TAG="${2:?new tag}"
URL="${TARGET:-http://$(minikube ip):30080}"
mkdir -p results
exec > >(tee results/rolling-update.log) 2>&1

echo ">>> current image: $(kubectl -n shoplite get deploy frontend -o jsonpath='{.spec.template.spec.containers[0].image}')"
echo ">>> version served before: $(curl -s "$URL/" | grep -o 'id="app-version">v[^<]*' | sed 's/.*>//')"

ok=0; fail=0; touch /tmp/ru-probe
( while [ -f /tmp/ru-probe ]; do
    v=$(curl -s --max-time 2 "$URL/" | grep -o 'id="app-version">v[^<]*' | sed 's/.*>//')
    if [ -n "$v" ]; then echo "$(date -u +%T) 200 $v"; else echo "$(date -u +%T) FAIL"; fi
    sleep 0.5
  done ) > /tmp/ru-probe.log &
PROBE=$!

echo ">>> $(date -u +%T) kubectl set image -> $PREFIX-frontend:$TAG"
kubectl -n shoplite set image deploy/frontend frontend="$PREFIX-frontend:$TAG"
kubectl -n shoplite set env deploy/frontend APP_VERSION="$TAG"
kubectl -n shoplite annotate deploy/frontend kubernetes.io/change-cause="rolling update to $TAG" --overwrite
kubectl -n shoplite rollout status deploy/frontend --timeout=180s
sleep 3
rm -f /tmp/ru-probe; wait $PROBE

ok=$(grep -c ' 200 ' /tmp/ru-probe.log); fail=$(grep -c FAIL /tmp/ru-probe.log)
echo ">>> probe during rollout: $ok OK, $fail failed"
echo ">>> versions observed during rollout:"; awk '{print $3}' /tmp/ru-probe.log | uniq -c
echo ">>> rollout history:"; kubectl -n shoplite rollout history deploy/frontend
echo ">>> version served after: $(curl -s "$URL/" | grep -o 'id="app-version">v[^<]*' | sed 's/.*>//')"
