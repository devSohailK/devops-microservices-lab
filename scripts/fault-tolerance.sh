#!/usr/bin/env bash
# Simulates an unexpected pod crash and shows Kubernetes self-healing while the app stays up.
# Output: results/fault-tolerance.log
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p results
LOG=results/fault-tolerance.log
URL="${TARGET:-http://$(minikube ip):30080}"
exec > >(tee "$LOG") 2>&1

probe() {  # continuous availability probe, 4 req/s
  ok=0; fail=0
  while [ -f /tmp/ft-probe ]; do
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "$URL/") || code=000
    if [ "$code" = 200 ]; then ok=$((ok+1)); else fail=$((fail+1)); echo "  probe $(date -u +%T) HTTP $code"; fi
    sleep 0.25
  done
  echo "AVAILABILITY PROBE: $ok successful, $fail failed requests"
}

for target in frontend product-service; do
  echo "================ Killing a $target pod ================"
  kubectl -n shoplite get pods -l app=$target -o wide
  victim=$(kubectl -n shoplite get pods -l app=$target -o jsonpath='{.items[0].metadata.name}')
  touch /tmp/ft-probe; probe & PROBE=$!
  sleep 2
  echo ">>> $(date -u +%T) force-deleting pod $victim (simulated crash)"
  kubectl -n shoplite delete pod "$victim" --grace-period=0 --force
  for i in $(seq 1 12); do
    sleep 5
    echo "--- t+$((i*5))s"
    kubectl -n shoplite get pods -l app=$target --no-headers
    ready=$(kubectl -n shoplite get deploy $target -o jsonpath='{.status.readyReplicas}')
    want=$(kubectl -n shoplite get deploy $target -o jsonpath='{.spec.replicas}')
    if [ "$ready" = "$want" ] && [ $i -ge 2 ]; then echo ">>> recovered: $ready/$want replicas ready"; break; fi
  done
  rm -f /tmp/ft-probe; wait $PROBE
  echo ">>> post-recovery check: $(curl -s -o /dev/null -w 'HTTP %{http_code} in %{time_total}s' "$URL/")"
  echo
done

echo "================ Killing the container process inside a pod (in-place restart) ================"
victim=$(kubectl -n shoplite get pods -l app=order-service -o jsonpath='{.items[0].metadata.name}')
kubectl -n shoplite exec "$victim" -- sh -c 'kill 1' || true
sleep 15
kubectl -n shoplite get pod "$victim" -o custom-columns=POD:.metadata.name,RESTARTS:.status.containerStatuses[0].restartCount,READY:.status.containerStatuses[0].ready
kubectl -n shoplite get events --sort-by=.lastTimestamp | tail -n 15
