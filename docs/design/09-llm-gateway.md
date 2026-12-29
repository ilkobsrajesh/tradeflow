# 09 LLM gateway

Pattern: API gateway for models (same idea as the OTel gateway): one entry point; routing, retries, limits and telemetry in one place.

Contract: OpenAI-format request with an alias + per-app virtual key -> response with tokens and cost, or a clear error (429 budget/quota, 5xx all routes failed, 401 bad key). Fails on provider timeouts/limits, unloaded local model, tool-call format differences between models.

```mermaid
flowchart LR
  app[Caller: virtual key + alias] --> auth[Auth + budget check] --> route[Route by alias]
  route --> p1[Provider 1] -- 429 or timeout --> p2[Provider 2] -- 429 or timeout --> p3[Provider 3]
  p1 --> out[Response + tokens + cost]
  out --> tel[Metrics, trace, spend record]
```

| Alias | Provider order | Used by |
|---|---|---|
| assistant | Gemini -> Groq -> Ollama | Client assistant |
| ops | Gemini -> Groq -> Ollama | OpsDesk |
| local | Ollama only | Load tests, evals, development |
| gpu (month 3) | vLLM on g6.xlarge | Burst eval and load batches |

## Decisions

| Decision | Chosen | Alternative | Why / trade-off |
|---|---|---|---|
| Gateway | Central proxy | SDK per app | Keys, fallback, budgets, telemetry in one place. Cost: extra hop, single point of failure |
| Interface | OpenAI-compatible | Provider-native APIs | Any caller works; gateway itself swappable |
| Implementation | LiteLLM, LTS line 1.108.x | Latest stable, Envoy AI Gateway, Portkey | Fewer changes; includes OOM-on-429-retries fix |
| Aliases | Purpose names | Model names in apps | Swap providers without app changes |
| Fallback | Quality -> speed -> local | One provider | Tight free tiers. Cost: answers differ; trace records the model |
| Retries | Gateway only, honours retry-after | Apps retry too | Avoid retry storms |
| Ollama access | ExternalName Service ollama.ai.svc -> host.docker.internal:11434 | Raw host address | Normal cluster name; later GPU pods change only what is behind it |
| Ollama memory | keep_alive 2m per request | Default 5 min | Memory back sooner (pressure hit warning with model loaded). Cost: 6.4 s reload |
| Keys | Provider keys in cluster secret (hidden prompt); virtual key + budget per app | Shared keys | One-place rotation; per-app spend; runaway agents capped |
| State | Postgres, separate litellm database | Config only | Keys and spend need storage; reuse saves memory |
| Data | No client or personal data to free tiers | - | Free-tier prompts may be used to improve products |

Measured: qwen3:8b 40.2 tokens/s, first load 6.4 s, 4.8 GB on GPU; pod reached Ollama via host.docker.internal ({"version":"0.40.23"}).

## Failures

| What breaks | Effect | How you would know |
|---|---|---|
| Provider 429 or timeout | Fallback to next | Fallback rate per alias |
| All routes fail | App gets 5xx/429 | Gateway success SLO and burn alert |
| Ollama down or unloaded | local fails or first call ~6 s slower | Error rate and latency per model |
| Gateway down | Every AI feature stops | up, success SLO |
| Runaway agent | Budget hit, 429 | Spend per key, budget alerts |
| Fallback model formats tool calls differently | Agent breaks only during fallback | Evals per provider |
| Any pod can reach Ollama (no auth) | Bypass of the gateway | Rule: only LiteLLM calls it; production: network rules + authenticated model server |

SLIs: success rate, time to first token, total latency, fallback rate, tokens and cost per request, per alias and per app.

Interview line: "Every AI feature calls one OpenAI-compatible gateway through aliases, so providers change without touching apps. The gateway alone owns retries and fallback, per-app keys and budgets, and telemetry. The local model sits behind a cluster Service name, so moving it to GPU pods later changes only what is behind that name."
