#!/usr/bin/env bash
# Run the golden set against one prompt version: scripts/eval.sh v1.1 [id prefix, e.g. rule-]
# Runs in the evals pod (it holds the judge key) and copies the results to evals/results/. 50 questions take about 11 minutes.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="${1:?prompt version}"; PREFIX="${2:-}"  # RUN=2 scripts/eval.sh v2 saves a repeat run as v2-run2; SAVE_AS=name sets the file name
pod() { kubectl --context kind-tradeflow -n ai exec -i deploy/evals -- "$@"; }
COPYFILE_DISABLE=1 tar --no-xattrs -C evals -cf - run.py judge.py assistant/golden.yaml assistant/rubric.md | pod sh -c 'rm -rf /tmp/evals && mkdir /tmp/evals && tar -C /tmp/evals -xf -'
pod env PACE_SECONDS="${PACE_SECONDS:-13}" python /tmp/evals/run.py "${VERSION}" ${PREFIX:+"${PREFIX}"}
mkdir -p evals/results
NAME="${SAVE_AS:-${VERSION}}${RUN:+-run${RUN}}${PREFIX:+-partial}"
for ext in json md; do pod cat "/tmp/evals/results/${VERSION}.${ext}" > "evals/results/${NAME}.${ext}"; done
echo "Written: evals/results/${NAME}.md and .json"
