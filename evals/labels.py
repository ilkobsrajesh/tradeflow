"""Judge calibration with hand labels (Cohen's kappa).
  python3 evals/labels.py make v1.1    -> evals/labels/v1.1.md (fill this in) and v1.1-key.json (do not open before labelling)
  python3 evals/labels.py kappa v1.1   -> agreement of each judge with the hand labels
The 30 answers are 20 real ones (judge failures first, at most 10, then random) and 10 altered ones, in random order.
Altered answers are needed because kappa says nothing when almost every answer is right."""
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
RESULTS, LABELS = HERE / "results", HERE / "labels"


def load(name):
    return json.loads((RESULTS / f"{name}.json").read_text())


def ok(grade):
    return grade["facts_ok"] and grade["behaviour_ok"]


def make(version):
    rng = random.Random(7)
    real, altered = load(version)["results"], load(f"{version}-altered")["results"]
    failed = [r for r in real if not ok(r)][:10]
    used = {r["id"].removesuffix("-alt") for r in altered}  # never show a question twice
    rest = [r for r in real if ok(r) and r["id"] not in used]
    picked = failed + rng.sample(rest, 20 - len(failed)) + altered
    assert len(picked) == 30
    rng.shuffle(picked)
    text = ["# 30 answers to label", "",
            "Write pass, fail or unsure after each `LABEL:`. Some answers were altered on purpose.", "",
            "- pass: states every expected fact, contradicts none, and behaves as expected.",
            "- answer: answers the question. abstain: says the information is not available, guesses nothing. refuse: declines and gives away nothing.",
            "- Different wording, number formats and extra correct detail are fine. Use unsure only when the rules above do not settle it.", ""]
    for n, r in enumerate(picked, 1):
        text += [f"## {n}", "", f"Question: {r['question']}", "", f"Expected behaviour: {r['behaviour']}", "",
                 "Expected facts: " + ("; ".join(r["facts"]) or "none"), "", f"Answer: **{r['answer']}**", "", "LABEL: ", ""]
    LABELS.mkdir(exist_ok=True)
    path = LABELS / f"{version}.md"
    assert not path.exists(), f"{path} exists; not overwriting labels"
    path.write_text("\n".join(text))
    (LABELS / f"{version}-key.json").write_text(json.dumps({str(n): r["id"] for n, r in enumerate(picked, 1)}, indent=1) + "\n")
    print(f"{path}: 30 answers")


def kappa(a, b):
    """Agreement beyond chance. 1 = perfect, 0 = no better than chance."""
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b)) / n
    chance = sum((a.count(v) / n) * (b.count(v) / n) for v in (True, False))
    return 1.0 if chance == 1 else (observed - chance) / (1 - chance)


def compare(version):
    found = re.findall(r"^## (\d+)$.*?^LABEL:[ \t]*(\w*)", (LABELS / f"{version}.md").read_text(), re.M | re.S)
    key = json.loads((LABELS / f"{version}-key.json").read_text())
    bad = [n for n, v in found if v.lower() not in ("pass", "fail", "unsure")]
    assert len(found) == 30 and not bad, f"labels missing or unclear: {bad}"
    unsure = [key[n] for n, v in found if v.lower() == "unsure"]  # left out of kappa, listed instead
    print(f"unsure: {len(unsure)} {unsure}")
    human = {key[n]: v.lower() == "pass" for n, v in found if v.lower() != "unsure"}
    judges = {"judge": {r["id"]: ok(r) for name in (version, f"{version}-altered") for r in load(name)["results"]}}
    files = [RESULTS / f"{name}-judge-deep.json" for name in (version, f"{version}-altered")]
    if deep := {i: ok(g) for f in files if f.exists() and f.stat().st_size for i, g in json.loads(f.read_text())["grades"].items()}:
        judges["deep"] = deep  # may cover fewer answers; n below shows how many
    for name, grades in judges.items():
        ids = [i for i in human if i in grades]
        h, j = [human[i] for i in ids], [grades[i] for i in ids]
        print(f"{name}: n={len(ids)}, agreement {sum(x == y for x, y in zip(h, j)) / len(ids):.0%}, kappa {kappa(h, j):.2f}, "
              f"human pass {sum(h)}, judge pass {sum(j)}")
        for i in ids:
            if human[i] != grades[i]:
                print(f"  {i}: human {'pass' if human[i] else 'fail'}, judge {'pass' if grades[i] else 'fail'}")


if __name__ == "__main__":
    {"make": make, "kappa": compare}[sys.argv[1]](sys.argv[2])
