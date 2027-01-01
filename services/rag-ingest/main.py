"""Ingestion job: knowledge/*.md -> chunks by heading -> embeddings -> Qdrant collection behind an alias.
Safe to run again: point IDs are fixed per chunk, and chunks from older runs are removed at the end."""
import os
import re
import time
import uuid
from pathlib import Path

import httpx

COLLECTION, ALIAS = os.environ.get("COLLECTION", "rules_v1"), os.environ.get("ALIAS", "rules")
MAX_WORDS, OVERLAP = 150, 25


def chunks(path):
    """One chunk per "## " section. A section over MAX_WORDS is split, repeating OVERLAP words."""
    text = path.read_text()
    title = re.search(r"^# (.+)$", text, re.M).group(1)
    version = re.search(r"^Version: (\S+)$", text, re.M).group(1)
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        section, body = block.split("\n", 1)
        words = body.split()
        for part, start in enumerate(range(0, max(1, len(words) - OVERLAP), MAX_WORDS - OVERLAP)):
            yield {"doc": path.name, "title": title, "section": section.strip(), "version": version, "part": part,
                   "text": " ".join(words[start:start + MAX_WORDS])}


def main():
    run = os.environ.get("RUN_ID", str(int(time.time())))
    items = [c for p in sorted(Path("knowledge").glob("*.md")) for c in chunks(p)]
    llm = httpx.Client(base_url=os.environ["LLM_BASE_URL"], timeout=60, headers={"Authorization": f"Bearer {os.environ['EMBED_API_KEY']}"})
    qdrant = httpx.Client(base_url=os.environ["QDRANT_URL"], timeout=30)

    # embeddinggemma expects this prefix on documents (the query prefix is in services/assistant/retrieval.py)
    r = llm.post("/v1/embeddings", json={"model": "embed", "input": [
        f"title: {c['title']}, {c['section']} | text: {c['text']}" for c in items]}).raise_for_status()
    vectors = [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
    assert len(vectors) == len(items)

    if qdrant.get(f"/collections/{COLLECTION}").status_code == 404:
        qdrant.put(f"/collections/{COLLECTION}", json={
            "vectors": {"dense": {"size": len(vectors[0]), "distance": "Cosine"}},
            "sparse_vectors": {"bm25": {"modifier": "idf"}}}).raise_for_status()
    points = [{"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{c['doc']}#{c['section']}#{c['part']}")),
               "vector": {"dense": v, "bm25": {"text": f"{c['title']} {c['section']} {c['text']}", "model": "qdrant/bm25"}},
               "payload": {**c, "run": run}} for c, v in zip(items, vectors)]
    qdrant.put(f"/collections/{COLLECTION}/points?wait=true", json={"points": points}).raise_for_status()
    qdrant.post(f"/collections/{COLLECTION}/points/delete?wait=true",
                json={"filter": {"must_not": [{"key": "run", "match": {"value": run}}]}}).raise_for_status()
    # Readers use the alias, so a new collection version goes live in one step.
    qdrant.post("/collections/aliases", json={"actions": [
        {"create_alias": {"collection_name": COLLECTION, "alias_name": ALIAS}}]}).raise_for_status()
    n = qdrant.post(f"/collections/{ALIAS}/points/count", json={"exact": True}).json()["result"]["count"]
    print(f"ingested {len(points)} chunks from {len({c['doc'] for c in items})} documents into {COLLECTION}; alias {ALIAS} has {n}")
    assert n == len(points)


if __name__ == "__main__":
    main()
