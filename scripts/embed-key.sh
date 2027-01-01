#!/usr/bin/env bash
# Creates a LiteLLM virtual key that may use only the alias "embed" and stores it in the secret ai/llm-key-embed.
# The key goes from the gateway pod straight into the secret; it is never printed. Running it again replaces the key.
set -euo pipefail
CTX=kind-tradeflow
kubectl --context "${CTX}" -n ai exec -i deploy/litellm -- python3 -c '
import json, os, sys, urllib.request
def call(path, body):
    req = urllib.request.Request("http://127.0.0.1:4000" + path, json.dumps(body).encode(),
        {"Authorization": "Bearer " + os.environ["LITELLM_MASTER_KEY"], "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))
try: call("/key/delete", {"key_aliases": ["embed"]})
except Exception: pass  # no earlier key
sys.stdout.write(call("/key/generate", {"key_alias": "embed", "models": ["embed"], "rpm_limit": 300,
                                        "max_budget": 1, "budget_duration": "30d"})["key"])
' | kubectl --context "${CTX}" -n ai create secret generic llm-key-embed --from-file=EMBED_API_KEY=/dev/stdin \
      --dry-run=client -o yaml | kubectl --context "${CTX}" apply -f - >/dev/null
echo "Secret ai/llm-key-embed is ready"
