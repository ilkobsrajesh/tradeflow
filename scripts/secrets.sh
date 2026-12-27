#!/usr/bin/env bash
# Creates cluster-only secrets if missing. Values are generated, never printed, never in Git.
set -euo pipefail
CTX=kind-tradeflow
ensure_ns() { kubectl --context "$CTX" create namespace "$1" --dry-run=client -o yaml | kubectl --context "$CTX" apply -f - >/dev/null; }

ensure_ns monitoring
if ! kubectl --context "$CTX" -n monitoring get secret grafana-admin >/dev/null 2>&1; then
  pw="$(openssl rand -base64 24 | tr -d '\n')"
  printf '%s' "$pw" | kubectl --context "$CTX" -n monitoring create secret generic grafana-admin \
    --from-literal=admin-user=admin --from-file=admin-password=/dev/stdin >/dev/null
  unset pw; echo "Created secret monitoring/grafana-admin"
fi

ensure_ns tradeflow
if ! kubectl --context "$CTX" -n tradeflow get secret postgres-auth >/dev/null 2>&1; then
  pw="$(openssl rand -hex 24)"
  printf '%s' "$pw" | kubectl --context "$CTX" -n tradeflow create secret generic postgres-auth \
    --from-literal=username=tradeflow --from-file=password=/dev/stdin >/dev/null
  unset pw; echo "Created secret tradeflow/postgres-auth"
fi

if ! kubectl --context "$CTX" -n monitoring get secret alertmanager-ntfy >/dev/null 2>&1; then
  topic="tradeflow-$(openssl rand -hex 12)"
  printf 'https://ntfy.sh/%s?template=alertmanager' "$topic" | kubectl --context "$CTX" -n monitoring create secret generic alertmanager-ntfy \
    --from-file=url=/dev/stdin >/dev/null
  unset topic; echo "Created secret monitoring/alertmanager-ntfy"
fi
