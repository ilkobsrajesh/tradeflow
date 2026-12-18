#!/usr/bin/env bash
# Creates cluster-only secrets if missing. Values are generated or prompted, never printed, never in Git.
set -euo pipefail
CTX=kind-tradeflow
ensure_ns() { kubectl --context "$CTX" create namespace "$1" --dry-run=client -o yaml | kubectl --context "$CTX" apply -f - >/dev/null; }

ensure_ns monitoring
if kubectl --context "$CTX" -n monitoring get secret grafana-admin >/dev/null 2>&1; then
  :
else
  kubectl --context "$CTX" -n monitoring create secret generic grafana-admin \
    --from-literal=admin-user=admin \
    --from-file=admin-password=<(openssl rand -base64 24 | tr -d '\n') >/dev/null
  echo "Created secret monitoring/grafana-admin"
fi
