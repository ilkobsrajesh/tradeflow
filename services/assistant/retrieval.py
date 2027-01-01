"""Finds rule passages for a question: embed -> hybrid search (meaning + keywords) top 20 -> rerank -> top 5."""
import os

import httpx
from opentelemetry.propagate import inject
from opentelemetry.trace import SpanKind

from telemetry import tracer

MIN_SIMILARITY = float(os.environ.get("RAG_MIN_SIMILARITY", "0.45"))
TOP = 5
embedder = httpx.Client(base_url=os.environ["LLM_BASE_URL"], timeout=15,
                        headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"})
qdrant = httpx.Client(base_url=os.environ["QDRANT_URL"], timeout=5)
reranker = httpx.Client(base_url=os.environ["RERANK_URL"], timeout=10)


def embed(question):
    with tracer.start_as_current_span("embeddings embed", kind=SpanKind.CLIENT, attributes={
            "gen_ai.operation.name": "embeddings", "gen_ai.provider.name": "litellm", "gen_ai.request.model": "embed"}):
        headers = {}
        inject(headers)
        r = embedder.post("/v1/embeddings", headers=headers, json={"model": "embed", "input": [f"task: search result | query: {question}"]})
        return r.raise_for_status().json()["data"][0]["embedding"]


def candidates(question, vector):
    """Top 20 after merging two searches by rank (RRF), plus the best cosine similarity of the dense search."""
    dense = {"query": vector, "using": "dense", "limit": 20}
    with tracer.start_as_current_span("search rules", kind=SpanKind.CLIENT, attributes={"db.system.name": "qdrant"}):
        r = qdrant.post("/collections/rules/points/query/batch", json={"searches": [
            {**dense, "limit": 1},
            {"prefetch": [dense, {"query": {"text": question, "model": "qdrant/bm25"}, "using": "bm25", "limit": 20}],
             "query": {"rrf": {}}, "limit": 20, "with_payload": True}]}).raise_for_status().json()["result"]
    best = r[0]["points"][0]["score"] if r[0]["points"] else 0.0
    return best, [p["payload"] for p in r[1]["points"]]


def rerank(question, found):
    with tracer.start_as_current_span("rerank", kind=SpanKind.CLIENT):
        r = reranker.post("/rerank", json={"query": question, "texts": [f"{c['section']}. {c['text']}" for c in found]})
        return [found[x["index"]] for x in r.raise_for_status().json()]  # sorted, best first


def search(question, vector=None):
    """Returns passages as records with an "id" the model can cite; [] means nothing relevant (abstain).
    Evaluations may pass a ready-made question vector."""
    with tracer.start_as_current_span("retrieve rules") as span:
        best, found = candidates(question, vector or embed(question))
        keep = best >= MIN_SIMILARITY
        span.set_attributes({"tradeflow.rag.best_similarity": best, "tradeflow.rag.abstained": not keep})
        top = rerank(question, found)[:TOP] if keep else []
        return [{"id": f"rule:{c['doc']}#{c['section']}" + (f"/{c['part']}" if c["part"] else ""),
                 "version": c["version"], "text": c["text"]} for c in top]
