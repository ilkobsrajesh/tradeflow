#!/usr/bin/env bash
# 1 = pause (free RAM and CPU, keep everything)
# 2 = delete the cluster (rebuild with up.sh)
# 3 = also wipe ALL Docker images and volumes on this Mac
set -uo pipefail
LEVEL="${1:-}"
CLUSTER=tradeflow
confirm() { read -r -p "$1 Type yes to continue: " a; [ "$a" = "yes" ] || { echo "Cancelled"; exit 1; }; }
pause() {
  ollama ps 2>/dev/null | awk 'NR>1{print $1}' | while read -r m; do [ -n "$m" ] && ollama stop "$m"; done
  brew services stop ollama >/dev/null 2>&1 || true
  docker stop "${CLUSTER}-control-plane" >/dev/null 2>&1 || true
  osascript -e 'quit app "Docker"'
  echo "Paused: models unloaded, cluster stopped, Docker quit."
}
case "$LEVEL" in
  1) pause ;;
  2) confirm "This deletes the kind cluster."
     docker info >/dev/null 2>&1 || { open -a Docker; sleep 30; }
     kind delete cluster --name "$CLUSTER" ;;
  3) confirm "This deletes ALL Docker images, containers and volumes on this Mac, including other projects."
     docker info >/dev/null 2>&1 || { open -a Docker; sleep 30; }
     kind delete cluster --name "$CLUSTER" 2>/dev/null
     docker system prune -a --volumes -f ;;
  *) echo "Usage: scripts/reset.sh 1|2|3   (1 pause, 2 delete cluster, 3 also wipe Docker data)"; exit 1 ;;
esac
