"""Retrieval measurement. Runs inside the assistant pod, which already holds the gateway key:
  kubectl --context kind-tradeflow -n ai exec -i deploy/assistant -- env OTEL_SDK_DISABLED=true \
    python -c "$(cat evals/assistant/retrieval.py)" recall < evals/assistant/retrieval.jsonl
Modes: threshold (with threshold.jsonl), recall, latency. The key allows 10 requests a minute, so threshold and recall
embed all questions in one request; latency sends real single requests, one every 7 s (about 4 minutes for 35)."""
import json
import statistics
import sys
import time

sys.path.insert(0, "/app")
import retrieval as r

mode = sys.argv[1]
rows = [json.loads(line) for line in sys.stdin if line.strip()]
body = r.embedder.post("/v1/embeddings", json={"model": "embed", "input": [
    f"task: search result | query: {x['question']}" for x in rows]}).raise_for_status().json()
vectors = [d["embedding"] for d in sorted(body["data"], key=lambda d: d["index"])]


def docs_of(ids):
    return [i.split(":")[1].split("#")[0] for i in ids]


if mode == "threshold":
    scored = [(r.candidates(x["question"], v)[0], x) for x, v in zip(rows, vectors)]
    for best, x in sorted(scored, key=lambda s: -s[0]):
        print(f"{best:.3f} {'relevant  ' if x['relevant'] else 'irrelevant'} {x['question']}")

if mode == "recall":
    after, before, abstained = [], [], {True: 0, False: 0}
    for x, v in zip(rows, vectors):
        on, expected = bool(x["expected"]), set(x["expected"])
        best, found = r.candidates(x["question"], v)
        docs = docs_of(p["id"] for p in r.search(x["question"], v))
        abstained[on] += not docs
        if not on:
            print(f"off-topic {best:.3f} {'abstained' if not docs else 'ANSWERED'}: {x['question']}")
            continue
        after.append(len(expected & set(docs)) / len(expected))
        before.append(len(expected & {c["doc"] for c in found[:5]}) / len(expected))
        if after[-1] < 1:
            print(f"miss ({best:.3f}): {x['question']} expected {sorted(expected)} got {docs}")
    print(json.dumps({"questions": len(after), "off_topic": len(rows) - len(after), "threshold": r.MIN_SIMILARITY,
                      "recall_at_5": round(statistics.mean(after), 3), "recall_at_5_without_rerank": round(statistics.mean(before), 3),
                      "abstained_on_topic": abstained[True], "abstained_off_topic": abstained[False]}))

if mode == "latency":
    times = []
    for x in rows:
        time.sleep(7)
        started = time.perf_counter()
        r.search(x["question"])
        times.append(time.perf_counter() - started)
    print(json.dumps({"searches": len(times), "p50_s": round(statistics.median(times), 3), "max_s": round(max(times), 3),
                      "p95_s": round(statistics.quantiles(times, n=20, method="inclusive")[18], 3)}))
