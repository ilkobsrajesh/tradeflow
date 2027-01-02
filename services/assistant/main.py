"""Client service assistant: read the client's records and the matching rules, ask the model, validate, answer.

Flow of POST /ask: client ID from the header -> database read -> rule search -> prompt + records + question -> model
-> validate the JSON -> on failure re-ask once with the error -> still invalid or unsure: maybe ask the deep model once (cascade.py)
-> nothing valid: a safe fallback message. Public questions (faq.txt) skip the client's records and may come from the cache.
"""
import json
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Header, HTTPException
from opentelemetry.trace import SpanKind, Status, StatusCode
from pydantic import BaseModel, Field, ValidationError

import cascade
import faq
import llm
import records
import release
import retrieval
import telemetry as t
from schema import FALLBACK, Answer

CLIENT_ID = re.compile(r"C-\d{4}")


@asynccontextmanager
async def lifespan(_):
    records.pool.open()
    yield
    records.pool.close()
    t.shutdown()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def prompt(question, recs, version):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return [{"role": "system", "content": release.PROMPTS[version]},
            {"role": "user", "content": f"NOW: {now}\nRECORDS:\n{json.dumps(recs)}\n\nQUESTION:\n{question}"}]


def generate(question, recs, version):
    """Returns (answer, attempts, usages). attempts is 1 or 2; the answer is FALLBACK if both were invalid."""
    messages = prompt(question, recs, version)
    ids = {r["id"] for r in recs}
    usages = []
    for attempt in (1, 2):
        text, usage = llm.chat(messages, version)
        usages.append(usage)
        try:
            return Answer.model_validate_json(text, context={"record_ids": ids}), attempt, usages
        except ValidationError as e:
            problems = [{"field": ".".join(map(str, x["loc"])), "error": x["msg"]} for x in e.errors()]
            t.log.warning("invalid model output", extra={"fields": {
                "attempt": attempt, "prompt_version": version, "fields_failed": [p["field"] for p in problems]}})
            messages += [{"role": "assistant", "content": text},
                         {"role": "user", "content": f"Your reply was not valid: {json.dumps(problems)}. Reply again with only the corrected JSON object."}]
    return FALLBACK, 2, usages


def escalate(question, recs, version, first, reason):
    """Cascade: asks the deep model once; cascade.py decides when. Returns (answer, usages, {reason, result}).
    The first answer stays when the deep model is late, fails or is invalid, so the cascade can never lose an answer."""
    answer, usages, result = first, [], "failed"
    try:
        text, usage = llm.chat(prompt(question, recs, version), version, llm.DEEP_MODEL, llm.DEEP_SECONDS)
        usages.append(usage)
        answer = Answer.model_validate_json(text, context={"record_ids": {r["id"] for r in recs}})
        result = "answered"
    except Exception as e:
        t.log.warning("deep model gave no usable answer", extra={"fields": {"reason": reason, "error": type(e).__name__,
            "http_status": getattr(getattr(e, "response", None), "status_code", None)}})
    t.escalations.add(1, {"reason": reason, "result": result})
    return answer, usages, {"reason": reason, "result": result}


@app.post("/ask")
def ask(body: Question, x_client_id: str = Header(default=""), x_prompt_version: str = Header(default="")):
    if not CLIENT_ID.fullmatch(x_client_id):
        raise HTTPException(401, "missing or malformed X-Client-Id")
    if x_prompt_version and x_prompt_version not in release.PROMPTS:  # used by evals only
        raise HTTPException(400, "unknown X-Prompt-Version")
    started = time.time()
    version, chosen_by = release.pick(x_prompt_version)
    outcome, attempts, usages, answer, rules, escalation = "error", 0, [], FALLBACK, None, None
    public = faq.is_public(body.question)
    cached = faq.get(body.question, version) if public and not x_prompt_version else None  # evals always get a fresh answer
    # FastAPI creates the server span "POST /ask" itself; this is its child.
    with t.tracer.start_as_current_span("answer question", attributes={
            "client.id": x_client_id, "tradeflow.prompt.version": version, "tradeflow.prompt.chosen_by": chosen_by}) as span:
        try:
            if cached:
                answer, outcome = cached, "ok"
            else:
                recs = []
                if not public:  # the answer to a public question must not depend on the client
                    with t.tracer.start_as_current_span("read client records", kind=SpanKind.CLIENT,
                                                        attributes={"db.system.name": "postgresql"}) as db_span:
                        recs = records.read(x_client_id, body.question)
                        db_span.set_attribute("tradeflow.records", len(recs))
                try:
                    rules = retrieval.search(body.question)
                    recs += rules
                except Exception as e:  # account questions must still work when the rule search is down
                    span.set_attribute("tradeflow.rag.error", type(e).__name__)
                    t.log.exception("rule search failed, answering without rules", extra={"fields": {"prompt_version": version}})
                answer, attempts, usages = generate(body.question, recs, version)
                why = cascade.reason(answer, answer is FALLBACK, rules, recs) if llm.DEEP_MODEL else None
                if why:
                    answer, more, escalation = escalate(body.question, recs, version, answer, why)
                    usages += more
                outcome = "fallback" if answer is FALLBACK else "ok"
                if outcome == "ok" and not x_prompt_version:
                    faq.put(body.question, version, answer)
        except Exception as e:  # database or gateway failure: the client still gets the safe message
            span.record_exception(e)
            span.set_status(Status(StatusCode.ERROR, type(e).__name__))
            t.log.exception("request failed", extra={"fields": {"prompt_version": version}})
        seconds = time.time() - started
        tokens_in, tokens_out = sum(u["input_tokens"] for u in usages), sum(u["output_tokens"] for u in usages)
        usd = sum(u["cost"] for u in usages)
        cache = "hit" if cached else "miss" if public and not x_prompt_version else "off"
        if cache != "off":
            t.faq_cache.add(1, {"result": cache})
        labels = {"outcome": outcome, "prompt_version": version}
        span.set_attributes({"tradeflow.outcome": outcome, "tradeflow.attempts": attempts,
                             "tradeflow.confidence": answer.confidence, "tradeflow.faq.cache": cache,
                             "tradeflow.escalation": escalation["reason"] if escalation else "none"})
        t.requests.add(1, labels)
        t.latency.record(seconds, labels)
        if usages or cached:  # a cache hit counts as a conversation that cost nothing
            t.tokens.record(tokens_in + tokens_out, {"prompt_version": version})
            t.cost.record(usd, {"prompt_version": version})
        t.log.info("question answered", extra={"fields": {
            "client_id": x_client_id, "outcome": outcome, "attempts": attempts, "prompt_version": version,
            "latency_s": round(seconds, 2), "cache": cache, "escalation": escalation, "input_tokens": tokens_in, "output_tokens": tokens_out, "cost_usd": usd}})
        return {**answer.model_dump(), "outcome": outcome, "attempts": attempts, "prompt_version": version,
                "model": usages[-1]["model"] if usages else None, "fallbacks": sum(u["fallbacks"] for u in usages), "input_tokens": tokens_in, "output_tokens": tokens_out,
                "cost_usd": usd, "cache": cache, "escalation": escalation, "trace_id": format(span.get_span_context().trace_id, "032x"),
                "retrieved": None if rules is None else [x["id"] for x in rules]}  # None: the rule search failed, or was not needed


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    try:
        with records.pool.connection(timeout=2) as conn:
            conn.execute("select 1")
    except Exception:
        raise HTTPException(503, "database not reachable")
    return {"status": "ready"}
