#!/usr/bin/env bash
# Creates cluster-only secrets if missing. Values are generated, never printed, never in Git.
set -euo pipefail
CTX=kind-tradeflow
ensure_ns() { kubectl --context "$CTX" create namespace "$1" --dry-run=client -o yaml | kubectl --context "$CTX" apply -f - >/dev/null; }
ensure_secret() {
  local ns="$1" name="$2"; shift 2
  if kubectl --context "$CTX" -n "$ns" get secret "$name" >/dev/null 2>&1; then return 0; fi
  kubectl --context "$CTX" -n "$ns" create secret generic "$name" "$@" >/dev/null
  echo "Created secret ${ns}/${name}"
}
ensure_ns monitoring
ensure_secret monitoring grafana-admin --from-literal=admin-user=admin \
  --from-file=admin-password=<(openssl rand -base64 24 | tr -d '\n')
ensure_ns tradeflow
ensure_secret tradeflow postgres-auth --from-literal=username=tradeflow \
  --from-file=password=<(openssl rand -hex 24 | tr -d '\n')
