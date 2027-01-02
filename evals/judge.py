"""Grades answers with a judge model and the rubric. Used by run.py, and by scripts/rejudge.sh to grade saved answers again."""
import json
import os
import sys
import time
from pathlib import Path

import httpx

BATCH = 10


def for_judge(r):
    return {"id": r["id"], "question": r["question"], "behaviour": r["behaviour"], "expected_facts": r["facts"], "answer": r["answer"]}


def grade(items, alias="judge", tries=2):
    """items come from for_judge. Returns ({id: grade}, {"alias", "models"}); models are the ones that really answered."""
    gateway = httpx.Client(base_url=os.environ["LLM_BASE_URL"], timeout=150, headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"})
    rubric, grades, models = (Path(__file__).parent / "assistant/rubric.md").read_text(), {}, set()
    for i in range(0, len(items), BATCH):
        batch = items[i:i + BATCH]
        for attempt in range(1, tries + 1):
            started = time.time()
            try:
                r = gateway.post("/v1/chat/completions", json={
                    "model": alias, "temperature": 0, "response_format": {"type": "json_object"},
                    "messages": [{"role": "system", "content": rubric}, {"role": "user", "content": json.dumps({"items": batch})}]})
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}")
                got = {g["id"]: g for g in json.loads(r.json()["choices"][0]["message"]["content"])["grades"]}
                if set(got) != {x["id"] for x in batch} or not all(isinstance(g[k], bool) for g in got.values() for k in ("facts_ok", "behaviour_ok")):
                    raise ValueError("grades missing or malformed")
                grades |= got
                models.add(r.headers.get("x-litellm-model-name", "unknown"))
                print(f"  judge {alias} batch {i // BATCH + 1}: {time.time() - started:.1f}s", file=sys.stderr, flush=True)
                break
            except Exception as e:
                print(f"  judge {alias} batch {i // BATCH + 1} try {attempt}: {type(e).__name__} {e} after {time.time() - started:.0f}s", file=sys.stderr, flush=True)
                time.sleep(30)
        time.sleep(3)
    return grades, {"alias": alias, "models": sorted(models)}


if __name__ == "__main__":  # python judge.py <alias> < results.json > grades.json; batches that keep failing are left out
    saved = json.load(sys.stdin)["results"]
    grades, meta = grade([for_judge(r) for r in saved], sys.argv[1], tries=3)
    json.dump({"judge": meta, "grades": grades}, sys.stdout, indent=1)
