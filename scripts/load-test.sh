#!/usr/bin/env bash
# Load test of the local model: scripts/load-test.sh [seconds per stage]   default 60
# Raises the number of clients until p95 passes 10 s, for three prompt sizes. Uses alias load-test only.
# One size into its own file: SIZES=assistant SAVE_AS=load-local-assistant scripts/load-test.sh
set -euo pipefail
cd "$(dirname "$0")/.."
SECONDS_PER="${1:-60}"; OUT="evals/results/${SAVE_AS:-load-local}.jsonl"
K() { kubectl --context kind-tradeflow -n ai "$@"; }
trap 'K delete pod load-test --ignore-not-found --wait=false >/dev/null; kill "${MEM:-}" 2>/dev/null || true' EXIT
K delete pod load-test --ignore-not-found >/dev/null
K apply -f - >/dev/null <<'YAML'
apiVersion: v1
kind: Pod
metadata: { name: load-test, namespace: ai, labels: { app: load-test, tradeflow/llm-client: "true" } }
spec:
  restartPolicy: Never
  automountServiceAccountToken: false
  enableServiceLinks: false
  terminationGracePeriodSeconds: 1
  containers:
    - name: k6
      image: grafana/k6:2.4.0
      command: [sleep, "3600"]
      envFrom: [{ secretRef: { name: llm-key-loadtest } }]  # LLM_API_KEY, alias load-test only
      resources: { requests: { cpu: 50m, memory: 64Mi }, limits: { memory: 256Mi } }
YAML
K wait pod/load-test --for=condition=Ready --timeout=120s >/dev/null
sleep 15  # the network policies need a moment for a new pod
SCRIPT="$(python3 - <<'PY'
import json, pathlib, re
rules = [f"{i}. {p.strip()}" for i, p in enumerate((p for f in sorted(pathlib.Path("knowledge").glob("*.md")) for p in re.split(r"\n#+ .*\n", f.read_text())[1:] if p.strip()), 1)]
print(pathlib.Path("loadtest/local-model.js").read_text().replace("= RULES_JSON", "= " + json.dumps(rules)))
PY
)"
stage() { printf '%s' "${SCRIPT}" | K exec -i load-test -- k6 run --quiet --no-usage-report -e SIZE="$1" -e VUS="$2" -e SECONDS="$3" -; }
WARM="$(stage short 1 5)"  # loads the model, not counted
python3 -c 'import json,sys; sys.exit(json.loads(sys.argv[1])["failed"] > 0)' "${WARM}" || { echo "Warm-up failed, nothing measured (does the key allow alias load-test?): ${WARM}"; exit 1; }
: > "${OUT}"; MEMLOG="$(mktemp)"
SWAP0="$(vm_stat | awk '/Swapouts/ {gsub("\\.","",$2); print $2}')"
( while true; do echo "$(sysctl -n kern.memorystatus_vm_pressure_level) $(memory_pressure | awk '/free percentage/ {gsub("%","",$5); print $5}')"; sleep 5; done > "${MEMLOG}" ) & MEM=$!
for SIZE in ${SIZES:-short long assistant}; do
  for VUS in 1 2 3 4 6 8; do
    LINE="$(stage "${SIZE}" "${VUS}" "${SECONDS_PER}")"; echo "${LINE}" | tee -a "${OUT}"
    python3 -c 'import json,sys; d=json.loads(sys.argv[1]); sys.exit(d["p95_s"] > 10 or d["failed"] > 20)' "${LINE}" || break
  done
done
SWAP1="$(vm_stat | awk '/Swapouts/ {gsub("\\.","",$2); print $2}')"
awk -v s="$((SWAP1 - SWAP0))" '{if($1>m)m=$1; if(f==""||$2<f)f=$2} END {printf "{\"memory_samples\": %d, \"max_pressure_level\": %d, \"min_free_percent\": %d, \"pages_swapped_out\": %d}\n", NR, m, f, s}' "${MEMLOG}" | tee -a "${OUT}"
