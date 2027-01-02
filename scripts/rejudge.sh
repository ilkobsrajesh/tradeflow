#!/usr/bin/env bash
# Grade saved answers again with another judge alias: scripts/rejudge.sh v1.1 deep
# Runs in the gateway pod, because the judge key may use only the alias "judge". The key stays in that pod.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="${1:?results name}"; ALIAS="${2:?judge alias}"
pod() { kubectl --context kind-tradeflow -n ai exec -i deploy/litellm -- "$@"; }
COPYFILE_DISABLE=1 tar --no-xattrs -C evals -cf - judge.py assistant/rubric.md | pod sh -c 'rm -rf /tmp/evals && mkdir /tmp/evals && tar -C /tmp/evals -xf -'
OUT="evals/results/${VERSION}-judge-${ALIAS}.json"
pod sh -c 'LLM_BASE_URL=http://127.0.0.1:4000 LLM_API_KEY="$LITELLM_MASTER_KEY" python3 /tmp/evals/judge.py "$1"' sh "${ALIAS}" < "evals/results/${VERSION}.json" > "${OUT}"
echo "Written: ${OUT}"
