#!/usr/bin/env bash
# FAQ cache hit rate: scripts/cache-check.sh [questions]   default 60, about 7 minutes because of the key limit
set -euo pipefail
cd "$(dirname "$0")/.."
K() { kubectl --context kind-tradeflow -n ai exec -i deploy/evals -- "$@"; }
K sh -c 'cat > /tmp/cache_run.py' < evals/cache_run.py
K python /tmp/cache_run.py "${1:-60}" < services/assistant/faq.txt > evals/results/faq-cache.json
python3 -c 'import json; print(json.dumps(json.load(open("evals/results/faq-cache.json"))["summary"], indent=1))'
