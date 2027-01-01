#!/usr/bin/env bash
# Build TradeFlow service images and load them into the kind cluster.
# Skips images already in the cluster unless called with --force.
set -euo pipefail
cd "$(dirname "$0")/.."
CLUSTER=tradeflow
FORCE="${1:-}"
for dir in services/*/; do
  [ -f "${dir}Dockerfile" ] || continue
  name="$(basename "$dir")"
  ver="$(tr -d '[:space:]' < "${dir}VERSION")"
  img="tradeflow/${name}:${ver}"
  if [ "$FORCE" = "--force" ]; then
    :
  elif docker exec "${CLUSTER}-control-plane" crictl images 2>/dev/null | grep -q "tradeflow/${name} .*${ver}"; then
    echo "==> ${img} already in cluster"
    continue
  fi
  echo "==> Building ${img}"
  ctx=()
  [ -d "prompts/${name}" ] && ctx=(--build-context "prompts=prompts/${name}")
  [ "$name" = "rag-ingest" ] && ctx=(--build-context "knowledge=knowledge")
  docker build -q ${ctx[@]+"${ctx[@]}"} -t "$img" "$dir" >/dev/null
  kind load docker-image "$img" --name "$CLUSTER" >/dev/null
  echo "    loaded into ${CLUSTER}"
done
