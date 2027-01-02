"""One chat call through the LiteLLM gateway, recorded as a span with gen_ai.* attributes."""
import os

import httpx
from opentelemetry.propagate import inject
from opentelemetry.trace import SpanKind

from telemetry import tracer

MODEL = os.environ.get("LLM_MODEL", "assistant")
DEEP_MODEL = os.environ.get("LLM_DEEP_MODEL", "")  # empty: no cascade
DEEP_SECONDS = float(os.environ.get("LLM_DEEP_SECONDS", "30"))  # a client is waiting
# The gateway may try three models at up to 20 s each, so wait a little longer than that.
client = httpx.Client(base_url=os.environ["LLM_BASE_URL"], timeout=70,
                      headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"})


def chat(messages, prompt_version, model=MODEL, timeout=70):
    """Returns (text, usage). usage has input_tokens, output_tokens, cost, model and fallbacks."""
    with tracer.start_as_current_span(f"chat {model}", kind=SpanKind.CLIENT, attributes={
            "gen_ai.operation.name": "chat", "gen_ai.provider.name": "litellm", "gen_ai.request.model": model,
            "tradeflow.prompt.version": prompt_version}) as span:
        headers = {}
        inject(headers)  # the gateway continues this trace, so Langfuse and Tempo share one trace ID
        r = client.post("/v1/chat/completions", headers=headers, timeout=timeout, json={
            "model": model, "messages": messages, "temperature": 0, "max_tokens": 800,
            "response_format": {"type": "json_object"},
            "metadata": {"trace_name": "assistant", "tags": [f"prompt:{prompt_version}"]}})
        r.raise_for_status()
        body = r.json()
        u = body.get("usage") or {}
        usage = {"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0),
                 "cost": float(r.headers.get("x-litellm-response-cost") or 0), # the body only repeats the alias; the header names the model that really answered
                 "model": r.headers.get("x-litellm-model-name") or body.get("model", ""),
                 "fallbacks": int(r.headers.get("x-litellm-attempted-fallbacks") or 0)}
        span.set_attribute("gen_ai.response.model", usage["model"])
        span.set_attribute("gen_ai.usage.input_tokens", usage["input_tokens"])
        span.set_attribute("gen_ai.usage.output_tokens", usage["output_tokens"])
        span.set_attribute("tradeflow.llm.fallbacks", usage["fallbacks"])
        span.set_attribute("tradeflow.llm.cost_usd", usage["cost"])
        return body["choices"][0]["message"]["content"] or "", usage
