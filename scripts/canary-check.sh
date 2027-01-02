#!/usr/bin/env bash
# Check the split of the flag assistant-prompt: 2000 flag reads, then real questions read back from Tempo.
#   scripts/canary-check.sh [questions]   default 40, one every 13 s because of the gateway key limit (about 9 minutes)
#   IDS_FILE=ids.txt scripts/canary-check.sh   only read these traces again (lines: trace_id version outcome)
set -euo pipefail
N="${1:-40}"
K() { kubectl --context kind-tradeflow "$@"; }
if [[ -n "${IDS_FILE:-}" ]]; then IDS="$(cat "${IDS_FILE}")"; else
K -n ai exec -i deploy/assistant -- env OTEL_SDK_DISABLED=true python -c '
import collections, release
print("2000 flag reads:", dict(collections.Counter(release.pick() for _ in range(2000))))'
IDS="$(K -n ai exec -i deploy/evals -- python - "${N}" <<'PY'
import sys, time, httpx
qs = ["What is the spread?", "Can I cancel an order?", "Do I have a margin call?", "When are fees collected?"]
c = httpx.Client(base_url="http://assistant.ai.svc.cluster.local:8080", timeout=90)
for i in range(int(sys.argv[1])):
    t = time.time()
    r = c.post("/ask", json={"question": qs[i % 4]}, headers={"X-Client-Id": "C-1001"}).json()
    print(r["trace_id"], r["prompt_version"], r["outcome"], flush=True)
    time.sleep(max(0, 13 - (time.time() - t)))
PY
)"
echo "${IDS}" > "${TMPDIR:-/tmp}/canary-ids.txt"  # kept, so a failed read does not cost another run
sleep 30  # the collector decides after 10 s, then Tempo stores the trace
fi
echo "${IDS}" | while read -r id version outcome; do
  BODY=""
  for _ in 1 2 3; do  # a missing trace is counted below, it must not end the script
    BODY="$(K get --raw "/api/v1/namespaces/observability/services/tempo:3200/proxy/api/traces/${id}" </dev/null 2>/dev/null)" && break
    sleep 2
  done
  printf '%s' "${BODY}" | python3 -c '
import json, sys
try: d = json.load(sys.stdin)
except ValueError: print("missing"); sys.exit()
for b in d.get("batches", d.get("resourceSpans", [])):
    for s in (s for x in b["scopeSpans"] for s in x["spans"] if s["name"] == "answer question"):
        a = {k["key"]: list(k["value"].values())[0] for k in s["attributes"]}
        print("trace", a["tradeflow.prompt.version"], a["tradeflow.prompt.chosen_by"], "| reply", *sys.argv[1:])' "${version}" "${outcome}"
done | sort | uniq -c
