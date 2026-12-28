#!/usr/bin/env bash
# 1 = pause (free RAM and CPU, keep everything)
# 2 = delete the cluster (rebuild with up.sh)
# 3 = also wipe ALL Docker images and volumes on this Mac
set -uo pipefail
pkill -f scripts/ui.sh 2>/dev/null || true
LEVEL="${1:-}"
CLUSTER=tradeflow
confirm() { read -r -p "$1 Type yes to continue: " a; [ "$a" = "yes" ] || { echo "Cancelled"; exit 1; }; }
t() { perl -e 'alarm shift; exec @ARGV' "$@"; }   # macOS has no timeout(1)
wait_docker() {
  t 5 docker info >/dev/null 2>&1 || { open -a Docker; for i in $(seq 1 60); do t 5 docker info >/dev/null 2>&1 && break; sleep 3; done; }
  t 5 docker info >/dev/null 2>&1 || { echo "Docker did not start or engine is hung; try: docker desktop restart"; exit 1; }
}
docker_running() { pgrep -f com.docker.backend >/dev/null; }
pause() {
  ollama ps 2>/dev/null | awk 'NR>1{print $1}' | while read -r m; do [ -n "$m" ] && ollama stop "$m"; done
  brew services stop ollama >/dev/null 2>&1 || true
  if docker_running; then
    t 60 docker stop "${CLUSTER}-control-plane" >/dev/null 2>&1 \
      || echo "WARNING: could not confirm the cluster container stopped cleanly; check Kafka and Postgres on next start."
    t 90 docker desktop stop >/dev/null 2>&1
    for i in $(seq 1 15); do docker_running || break; sleep 2; done
    if docker_running; then echo "ERROR: Docker is still running; try: docker desktop stop --force"; exit 1; fi
  fi
  echo "Paused: models unloaded, Docker stopped (cluster is down)."
}
case "$LEVEL" in
  1) pause ;;
  2) confirm "This deletes the kind cluster."
     wait_docker
     kind delete cluster --name "$CLUSTER" ;;
  3) confirm "This deletes ALL Docker images, containers and volumes on this Mac, including other projects."
     wait_docker
     kind delete cluster --name "$CLUSTER" 2>/dev/null
     docker system prune -a --volumes -f ;;
  *) echo "Usage: scripts/reset.sh 1|2|3   (1 pause, 2 delete cluster, 3 also wipe Docker data)"; exit 1 ;;
esac
