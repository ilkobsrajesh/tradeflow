#!/usr/bin/env bash
# Creates a LiteLLM key that may use only the alias "judge" and stores it in the secret ai/llm-key-judge.
# The key goes from the gateway pod straight into the secret; it is never printed. Running it again replaces the key.
set -euo pipefail
CTX=kind-tradeflow
kubectl --context "${CTX}" -n ai exec -i deploy/litellm -- python3 -c '
import json, os, sys, urllib.request
def call(path, body):
    req = urllib.request.Request("http://127.0.0.1:4000" + path, json.dumps(body).encode(),
        {"Authorization": "Bearer " + os.environ["LITELLM_MASTER_KEY"], "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))
try: call("/key/delete", {"key_aliases": ["judge"]})
except Exception: pass  # no earlier key
sys.stdout.write(call("/key/generate", {"key_alias": "judge", "models": ["judge"], "rpm_limit": 20,
                                        "max_budget": 1, "budget_duration": "30d"})["key"])
' | kubectl --context "${CTX}" -n ai create secret generic llm-key-judge --from-file=LLM_API_KEY=/dev/stdin \
      --dry-run=client -o yaml | kubectl --context "${CTX}" apply -f - >/dev/null
echo "Secret ai/llm-key-judge is ready"
