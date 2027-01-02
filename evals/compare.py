"""Compares two prompt versions over all their saved runs: python3 evals/compare.py v1.1 v2"""
import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parent / "results"


def runs(version):
    files = [RESULTS / f"{version}.json", *sorted(RESULTS.glob(f"{version}-run?.json"))]
    return [{r["id"]: r for r in json.loads(f.read_text())["results"]} for f in files if f.exists()]


def main(old, new):
    a, b = runs(old), runs(new)
    for name, rs in ((old, a), (new, b)):
        rows = [r for run in rs for r in run.values()]
        mean = lambda key: sum(r[key] for r in rows) / len(rows)
        print(f"{name}: " + ", ".join(f"run {i + 1} {sum(r['pass'] for r in run.values())}/{len(run)}" for i, run in enumerate(rs))
              + f" | pass {mean('pass'):.0%}, facts {mean('facts_ok'):.0%}, behaviour {mean('behaviour_ok'):.0%}, citations {mean('citations_ok'):.0%}"
              + f" | {mean('output_tokens'):.0f} output tokens, ${mean('cost_usd'):.6f}, {mean('seconds'):.2f} s mean")
    print("\nQuestions that differ (passes out of runs):")
    for i in a[0]:
        x, y = sum(r[i]["pass"] for r in a), sum(r[i]["pass"] for r in b)
        if x < len(a) or y < len(b):
            print(f"  {i}: {old} {x}/{len(a)}, {new} {y}/{len(b)}  {'better' if y / len(b) > x / len(a) else 'worse' if y / len(b) < x / len(a) else 'same'}")


if __name__ == "__main__":
    main(*sys.argv[1:])
