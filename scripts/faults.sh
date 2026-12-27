#!/usr/bin/env bash
# Switch TradeFlow fault flags (flagd). Runtime state, deliberately not in Git.
#   scripts/faults.sh init                 create the flags (all off) if missing
#   scripts/faults.sh status               show current values
#   scripts/faults.sh set <flag> <variant> e.g. set risk-delay-ms slow
#   scripts/faults.sh off                  turn every fault off
set -euo pipefail
cd "$(dirname "$0")/.."
CTX=kind-tradeflow; NS=tradeflow; CM=flagd-flags
DEFAULT='{"flags":{
 "risk-delay-ms":{"state":"ENABLED","variants":{"off":0,"slow":800,"very-slow":3000},"defaultVariant":"off"},
 "settlement-paused":{"state":"ENABLED","variants":{"off":false,"on":true},"defaultVariant":"off"},
 "market-data-frozen":{"state":"ENABLED","variants":{"off":false,"on":true},"defaultVariant":"off"}}}'

current() { kubectl --context $CTX -n $NS get cm $CM -o jsonpath='{.data.flags\.json}' 2>/dev/null; }
apply() {
  printf '%s' "$1" | kubectl --context $CTX -n $NS create configmap $CM --from-file=flags.json=/dev/stdin --dry-run=client -o yaml \
    | kubectl --context $CTX apply -f - >/dev/null
  kubectl --context $CTX -n $NS delete pod -l app=flagd --wait=false >/dev/null 2>&1 || true
}
show() { current | python3 -c 'import json,sys; [print(f"  {k:<20} {v[\"defaultVariant\"]}") for k,v in json.load(sys.stdin)["flags"].items()]'; }
record() { printf '| %s | %s | %s |\n' "$(date '+%F %T')" "$1" "$2" >> docs/chaos-log.md; }

case "${1:-status}" in
  init)
    [ -f docs/chaos-log.md ] || printf '# Chaos log\n\n| Time | Flag | Variant |\n|---|---|---|\n' > docs/chaos-log.md
    [ -n "$(current)" ] || { apply "$DEFAULT"; echo "Created fault flags (all off)"; } ;;
  status) show ;;
  set)
    flag="${2:?flag name}"; variant="${3:?variant}"
    new="$(current | python3 -c 'import json,sys
d=json.load(sys.stdin); f=d["flags"].get(sys.argv[1])
if f is None: sys.exit("unknown flag: "+sys.argv[1]+"; known: "+", ".join(d["flags"]))
if sys.argv[2] not in f["variants"]: sys.exit("unknown variant: "+sys.argv[2]+"; known: "+", ".join(f["variants"]))
f["defaultVariant"]=sys.argv[2]; print(json.dumps(d))' "$flag" "$variant")"
    apply "$new"; record "$flag" "$variant"; echo "Set $flag = $variant (takes effect within about 15 seconds)"; show ;;
  off)
    new="$(current | python3 -c 'import json,sys
d=json.load(sys.stdin)
for f in d["flags"].values(): f["defaultVariant"]="off"
print(json.dumps(d))')"
    apply "$new"; record "all" "off"; echo "All faults off"; show ;;
  *) echo "Usage: scripts/faults.sh init|status|set <flag> <variant>|off"; exit 1 ;;
esac
