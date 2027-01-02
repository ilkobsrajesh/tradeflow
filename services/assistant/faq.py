"""Exact-match cache for public questions (faq.txt). Two rules keep personal data out of it:
a listed question is answered without client records, and only answers that cite nothing but published rules are stored."""
import os
import re
import time
from pathlib import Path

TTL = float(os.environ.get("FAQ_CACHE_SECONDS", "3600"))  # also the longest time an old rule can still be quoted


def normal(question):
    """Ignores capitals, punctuation and extra spaces. Any other difference is a different question."""
    return " ".join(re.sub(r"[^a-z0-9+ ]", "", question.lower()).split())


PUBLIC = {normal(q) for q in (Path(__file__).parent / "faq.txt").read_text().splitlines() if q and not q.startswith("#")}
store = {}  # (question, prompt version) -> (expires, answer); at most len(PUBLIC) x prompt versions, per pod


def is_public(question):
    return normal(question) in PUBLIC


def get(question, version):
    expires, answer = store.get((normal(question), version), (0, None))
    return answer if expires > time.time() else None


def put(question, version, answer):
    if is_public(question) and answer.confidence != "low" and answer.sources and all(s.startswith("rule:") for s in answer.sources):
        store[normal(question), version] = (time.time() + TTL, answer)
