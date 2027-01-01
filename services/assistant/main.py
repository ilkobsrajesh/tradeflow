"""Client service assistant: read the client's records and the matching rules, ask the model, validate, answer.

Flow of POST /ask: client ID from the header -> database read -> rule search -> prompt + records + question -> model
-> validate the JSON -> on failure re-ask once with the error -> on a second failure a safe fallback message.
"""
import json
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from opentelemetry.trace import SpanKind, Status, StatusCode
from pydantic import BaseModel, Field, ValidationError

import llm
import records
import retrieval
import telemetry as t
from schema import FALLBACK, Answer

PROMPT_VERSION = os.environ.get("PROMPT_VERSION", "v1")
PROMPT = (Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md").read_text()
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


def generate(question, recs):
    """Returns (answer, attempts, usages). attempts is 1 or 2; the answer is FALLBACK if both were invalid."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    messages = [{"role": "system", "content": PROMPT},
                {"role": "user", "content": f"NOW: {now}\nRECORDS:\n{json.dumps(recs)}\n\nQUESTION:\n{question}"}]
    ids = {r["id"] for r in recs}
    usages = []
    for attempt in (1, 2):
        text, usage = llm.chat(messages, PROMPT_VERSION)
        usages.append(usage)
        try:
            return Answer.model_validate_json(text, context={"record_ids": ids}), attempt, usages
        except ValidationError as e:
            problems = [{"field": ".".join(map(str, x["loc"])), "error": x["msg"]} for x in e.errors()]
            t.log.warning("invalid model output", extra={"fields": {
                "attempt": attempt, "prompt_version": PROMPT_VERSION, "fields_failed": [p["field"] for p in problems]}})
            messages += [{"role": "assistant", "content": text},
                         {"role": "user", "content": f"Your reply was not valid: {json.dumps(problems)}. Reply again with only the corrected JSON object."}]
    return FALLBACK, 2, usages


@app.post("/ask")
def ask(body: Question, x_client_id: str = Header(default="")):
    if not CLIENT_ID.fullmatch(x_client_id):
        raise HTTPException(401, "missing or malformed X-Client-Id")
    started = time.time()
    outcome, attempts, usages, answer = "error", 0, [], FALLBACK
    # FastAPI creates the server span "POST /ask" itself; this is its child.
    with t.tracer.start_as_current_span("answer question", attributes={
            "client.id": x_client_id, "tradeflow.prompt.version": PROMPT_VERSION}) as span:
        try:
            with t.tracer.start_as_current_span("read client records", kind=SpanKind.CLIENT,
                                                attributes={"db.system.name": "postgresql"}) as db_span:
                recs = records.read(x_client_id, body.question)
                db_span.set_attribute("tradeflow.records", len(recs))
            try:
                recs += retrieval.search(body.question)
            except Exception as e:  # account questions must still work when the rule search is down
                span.set_attribute("tradeflow.rag.error", type(e).__name__)
                t.log.exception("rule search failed, answering without rules", extra={"fields": {"prompt_version": PROMPT_VERSION}})
            answer, attempts, usages = generate(body.question, recs)
            outcome = "fallback" if answer is FALLBACK else "ok"
        except Exception as e:  # database or gateway failure: the client still gets the safe message
            span.record_exception(e)
            span.set_status(Status(StatusCode.ERROR, type(e).__name__))
            t.log.exception("request failed", extra={"fields": {"prompt_version": PROMPT_VERSION}})
        seconds = time.time() - started
        tokens_in, tokens_out = sum(u["input_tokens"] for u in usages), sum(u["output_tokens"] for u in usages)
        usd = sum(u["cost"] for u in usages)
        labels = {"outcome": outcome, "prompt_version": PROMPT_VERSION}
        span.set_attributes({"tradeflow.outcome": outcome, "tradeflow.attempts": attempts,
                             "tradeflow.confidence": answer.confidence})
        t.requests.add(1, labels)
        t.latency.record(seconds, labels)
        if usages:
            t.tokens.record(tokens_in + tokens_out, {"prompt_version": PROMPT_VERSION})
            t.cost.record(usd, {"prompt_version": PROMPT_VERSION})
        t.log.info("question answered", extra={"fields": {
            "client_id": x_client_id, "outcome": outcome, "attempts": attempts, "prompt_version": PROMPT_VERSION,
            "latency_s": round(seconds, 2), "input_tokens": tokens_in, "output_tokens": tokens_out, "cost_usd": usd}})
        return {**answer.model_dump(), "outcome": outcome, "attempts": attempts, "prompt_version": PROMPT_VERSION,
                "model": usages[-1]["model"] if usages else None, "fallbacks": sum(u["fallbacks"] for u in usages), "input_tokens": tokens_in, "output_tokens": tokens_out,
                "cost_usd": usd, "trace_id": format(span.get_span_context().trace_id, "032x")}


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
