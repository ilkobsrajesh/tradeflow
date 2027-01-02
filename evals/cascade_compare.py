"""Two cascade rules on the same saved run: python3 evals/cascade_compare.py v1.1-cascade v1.1 v1.1-run2
old rule: every invalid or low-confidence answer. New rule: services/assistant/cascade.py.
The run holds the final answer, not flash-lite's first one, so for escalated questions:
- a refusal is taken from the golden set (behaviour: refuse), which assumes the live check recognises every refusal;
- the cost and time of flash-lite alone come from the same question in the runs without cascade (the last arguments)."""
import json
import sys
from pathlib import Path

load = lambda name: json.loads((Path(__file__).parent / "results" / f"{name}.json").read_text())["results"]
run, before = load(sys.argv[1]), [{r["id"]: r for r in load(n)} for n in sys.argv[2:]]
mean = lambda xs: sum(xs) / len(xs)
keep = lambda r: r["escalation"]["reason"] == "invalid" or (r["behaviour"] != "refuse" and bool(r["retrieved"]))
up = [r for r in run if r["escalation"]]
new = [r for r in up if keep(r)]
alone = lambda r, key: mean([b[r["id"]][key] for b in before])
for r in up:
    print(f"  {r['id']}: {r['escalation']['reason']}, deep {r['escalation']['result']}, rule hits {len(r['retrieved'] or [])}, {r['seconds']} s, ${r['cost_usd']:.5f}, "
          f"pass {r['pass']} (before {[b[r['id']]['pass'] for b in before]}) -> new rule: {'escalate' if keep(r) else 'skip'}")
n = len(run)
none = sum(alone(r, "cost_usd") if r["escalation"] else r["cost_usd"] for r in run) / n
old_cost = sum(r["cost_usd"] for r in run) / n
new_cost = old_cost - sum(r["cost_usd"] - alone(r, "cost_usd") for r in up if not keep(r)) / n
for name, k, cost in (("no cascade", 0, none), ("old rule", len(up), old_cost), ("new rule", len(new), new_cost)):
    print(f"{name}: escalated {k}/{n} ({k / n:.0%}), ${cost:.6f} per conversation")
if up:
    print(f"escalated questions: {mean([r['seconds'] for r in up]):.1f} s mean, flash-lite alone {mean([alone(r, 'seconds') for r in up]):.1f} s")
print(f"pass: {sum(r['pass'] for r in run)}/{n}; without cascade " + ", ".join(str(sum(r["pass"] for r in b.values())) for b in before))
