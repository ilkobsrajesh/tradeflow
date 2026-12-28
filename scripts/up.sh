#!/usr/bin/env bash
# Create or restart the TradeFlow cluster and install Argo CD. Safe to run repeatedly.
set -euo pipefail
cd "$(dirname "$0")/.."
CLUSTER=tradeflow
CTX="kind-${CLUSTER}"
ARGOCD_VERSION="$(awk -F'"' '/argocd_server:/{print $2}' versions.lock.yaml)"
SECONDS=0

echo "==> Docker"
t(){ perl -e 'alarm shift; exec @ARGV' "$@"; }   # macOS has no timeout(1)
t 5 docker info >/dev/null 2>&1 || { open -a Docker; for i in $(seq 1 60); do t 5 docker info >/dev/null 2>&1 && break; sleep 3; done; }
t 5 docker info >/dev/null 2>&1 || { echo "Docker did not start or engine is hung; try: docker desktop restart"; exit 1; }

echo "==> Cluster ${CLUSTER}"
if kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
  docker start "${CLUSTER}-control-plane" >/dev/null
  kind export kubeconfig --name "$CLUSTER" >/dev/null
else
  kind create cluster --config clusters/kind/kind-config.yaml
fi
# The API server can answer "Forbidden" while it is still starting, and kubectl wait does not retry that.
for i in $(seq 1 60); do kubectl --context "$CTX" get --raw=/readyz --request-timeout=5s >/dev/null 2>&1 && break; sleep 2; done
kubectl --context "$CTX" wait --for=condition=Ready node --all --timeout=180s

echo "==> Argo CD ${ARGOCD_VERSION}"
kubectl --context "$CTX" create namespace argocd --dry-run=client -o yaml | kubectl --context "$CTX" apply -f - >/dev/null
kubectl --context "$CTX" apply -n argocd --server-side --force-conflicts \
  -f "https://raw.githubusercontent.com/argoproj/argo-cd/${ARGOCD_VERSION}/manifests/install.yaml" >/dev/null
kubectl --context "$CTX" -n argocd wait --for=condition=Available deployment --all --timeout=300s
kubectl --context "$CTX" -n argocd rollout status statefulset/argocd-application-controller --timeout=300s

echo "==> Service images"
./scripts/build.sh

echo "==> Secrets"
./scripts/secrets.sh

echo "==> Fault flags"
./scripts/faults.sh init

if [ -f gitops/bootstrap/root-app.yaml ]; then
  echo "==> Root app"
  kubectl --context "$CTX" apply -f gitops/bootstrap/root-app.yaml
fi
pkill -f scripts/ui.sh 2>/dev/null || true
nohup bash "$(cd "$(dirname "$0")" && pwd)/ui.sh" > /tmp/tradeflow-ui.log 2>&1 &
echo "UIs: Argo CD https://localhost:8080 | Grafana http://localhost:3000 | Prometheus http://localhost:9090 | Alertmanager http://localhost:9093"
echo "==> Ready in ${SECONDS}s"
