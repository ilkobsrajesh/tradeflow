"""Eval runner: asks the golden questions with one prompt version, scores the answers, writes a results file.
Started by scripts/eval.sh inside the evals pod.  python run.py <prompt version> [id prefix]
Scores per question: facts and behaviour (judge model, rubric.md), citations and retrieval (plain code).
pass = facts, behaviour and citations are all right. Retrieval is reported on its own."""
import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import httpx
import psycopg
import yaml

from judge import for_judge, grade

HERE = Path(__file__).parent
PACE = float(os.environ.get("PACE_SECONDS", "13"))  # 2 gateway calls per question, and the key allows 10 a minute
assistant = httpx.Client(base_url=os.environ["ASSISTANT_URL"], timeout=90)


def fill(value, facts):
    """Replaces {name} with the looked-up value, in strings and lists."""
    if isinstance(value, list):
        return [fill(v, facts) for v in value]
    for name, text in facts.items():
        value = value.replace("{" + name + "}", text)
    return value


def load():
    golden = yaml.safe_load((HERE / "assistant/golden.yaml").read_text())
    with psycopg.connect("") as conn:
        facts = {name: conn.execute(sql).fetchone()[0] for name, sql in golden["lookups"].items()}
    return [{**q, **{k: fill(q[k], facts) for k in ("question", "facts", "sources")}} for q in golden["questions"]]


def ask(q, version):
    """One question. Tried again after a pause if the gateway or the rule search was not available."""
    for attempt in (1, 2, 3):
        started = time.time()
        r = assistant.post("/ask", json={"question": q["question"]}, headers={"X-Client-Id": q["client"], "X-Prompt-Version": version})
        r.raise_for_status()
        body = r.json()
        if body["outcome"] != "error" and body["retrieved"] is not None:
            break
        print(f"  {q['id']}: {body['outcome']}, rules available: {body['retrieved'] is not None}; waiting 30 s", flush=True)
        time.sleep(30)
    return {**body, "seconds": round(time.time() - started, 2), "tries": attempt}


def matches(expected, given):
    """Share of expected sources found; "a|b" accepts either."""
    if not expected:
        return None
    return sum(any(g.startswith(tuple(e.split("|"))) for g in given) for e in expected) / len(expected)


def main(version, prefix=""):
    results = []
    for q in [q for q in load() if q["id"].startswith(prefix)]:
        tick = time.time()
        a = ask(q, version)
        cited, rules = matches(q["sources"], a["sources"]), [s for s in q["sources"] if s.startswith("rule:")]
        results.append({**q, **{k: a[k] for k in ("answer", "confidence", "outcome", "attempts", "prompt_version", "model", "fallbacks",
                        "input_tokens", "output_tokens", "cost_usd", "trace_id", "retrieved", "escalation", "seconds", "tries")}, "cited": a["sources"],
                        "citations_ok": cited in (None, 1), "retrieval": matches(rules, a["retrieved"] or [])})
        print(f"{len(results):2} {q['id']} {a['seconds']:5.1f}s {a['model']} | {a['answer'][:110]}", flush=True)
        time.sleep(max(0, PACE - (time.time() - tick)))
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / f"{version}-answers.json").write_text(json.dumps({"results": results}))  # kept if the judge fails
    grades, judge_meta = grade([for_judge(r) for r in results])
    for r in results:
        g = grades[r["id"]]
        r |= {"facts_ok": g["facts_ok"], "behaviour_ok": g["behaviour_ok"], "reason": g["reason"]}
        r["pass"] = r["facts_ok"] and r["behaviour_ok"] and r["citations_ok"]

    def rate(rows, key):
        rows = [r[key] for r in rows if r[key] is not None]
        return f"{sum(rows) / len(rows):.0%}" if rows else "-"
    groups = defaultdict(list)
    for r in results:
        groups[r["behaviour"]].append(r)
    table = ["| Group | Questions | Pass | Facts | Behaviour | Citations | Retrieval |", "|---|---|---|---|---|---|---|"]
    for name, rows in [*groups.items(), ("all", results)]:
        table.append(f"| {name} | {len(rows)} | " + " | ".join(rate(rows, k) for k in ("pass", "facts_ok", "behaviour_ok", "citations_ok", "retrieval")) + " |")
    n, secs = len(results), sorted(r["seconds"] for r in results)
    extra = (f"Latency p50 {secs[n // 2]:.2f} s, max {secs[-1]:.2f} s. Mean cost ${sum(r['cost_usd'] for r in results) / n:.6f}. "
             f"Re-asked {sum(r['attempts'] == 2 for r in results)}, fallback message {sum(r['outcome'] == 'fallback' for r in results)}, "
             f"answered by {sorted({str(r['model']) for r in results})}, judge {judge_meta['models']}.")
    fails = [f"| {r['id']} | {r['question']} | {r['answer']} | " + ", ".join(k for k in ("facts", "behaviour", "citations") if not r[f"{k}_ok"])
             + f" | {r['reason']} |" for r in results if not r["pass"]]
    now = datetime.now(timezone.utc)
    report = "\n".join([f"# Eval of prompt {version}, {now:%Y-%m-%d %H:%M} UTC", "", *table, "", extra, "", "## Failed", "",
                        "| ID | Question | Answer | Failed on | Judge |", "|---|---|---|---|---|", *fails, ""])
    meta = {"prompt_version": version, "date": f"{now:%Y-%m-%dT%H:%M:%SZ}", "judge": judge_meta}
    (out / f"{version}.json").write_text(json.dumps({"meta": meta, "results": results}, indent=1) + "\n")
    (out / f"{version}.md").write_text(report)
    print("\n" + report)


if __name__ == "__main__":
    main(*sys.argv[1:])
