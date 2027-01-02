"""Cache hit rate on a repeated-question run. Runs in the evals pod; see scripts/cache-check.sh.
60 questions from several clients: 70% public ones (popular questions repeat more, Zipf weights), 30% about the client's own account.
The hit rate depends on this mix, so report it with the mix."""
import json
import os
import random
import sys
import time

import httpx

N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
PUBLIC = [q for q in sys.stdin.read().splitlines() if q and not q.startswith("#")]
OWN = ["Do I have a margin call?", "What is my initial margin?", "What is my collateral at the end of the day?"]
rng = random.Random(11)
rng.shuffle(PUBLIC)
http = httpx.Client(base_url=os.environ["ASSISTANT_URL"], timeout=120)
rows = []
for _ in range(N):
    q = rng.choices(PUBLIC, [1 / (i + 1) for i in range(len(PUBLIC))])[0] if rng.random() < 0.7 else rng.choice(OWN)
    started = time.time()
    r = http.post("/ask", json={"question": q}, headers={"X-Client-Id": f"C-{rng.randint(1001, 1010)}"}).json()
    seconds = time.time() - started
    rows.append({"question": q, "cache": r["cache"], "outcome": r["outcome"], "version": r["prompt_version"], "seconds": round(seconds, 4),
                 "cost_usd": r["cost_usd"], "escalation": r["escalation"], "sources": r["sources"]})
    if r["cache"] != "hit":  # a hit makes no gateway call, so only the others count against the key limit
        time.sleep(max(0, 13 - seconds))
hit, miss, off = ([x for x in rows if x["cache"] == c] for c in ("hit", "miss", "off"))
mid = lambda xs: sorted(xs)[len(xs) // 2] if xs else 0
summary = {"questions": N, "public": len(hit) + len(miss), "hits": len(hit), "misses": len(miss), "own_account": len(off),
           "hit_rate_public": round(len(hit) / (len(hit) + len(miss)), 3), "hit_rate_all": round(len(hit) / N, 3),
           "median_s_hit": mid([x["seconds"] for x in hit]), "median_s_miss": mid([x["seconds"] for x in miss]),
           "cost_per_question": sum(x["cost_usd"] for x in rows) / N,
           "cost_per_question_not_cached": sum(x["cost_usd"] for x in miss + off) / max(1, len(miss + off)),
           "not_ok": sum(x["outcome"] != "ok" for x in rows), "personal_sources_in_hits": sum(any(not s.startswith("rule:") for s in x["sources"]) for x in hit)}
print(json.dumps({"summary": summary, "rows": rows}, indent=1))
