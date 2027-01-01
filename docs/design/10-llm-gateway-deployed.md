# 10 LLM gateway as deployed

What was built from note 09, what changed, and the measured numbers. State: 2027-01-02, LiteLLM v1.108.36 in namespace ai.

```mermaid
flowchart LR
  app[Pod with label llm-client + virtual key] -- "4000, ingress policy" --> gw[LiteLLM]
  gw --> gem[Gemini] -- fails --> groq[Groq] -- fails --> oll[Ollama on the Mac]
  gw -- "keys, spend" --> pg[(Postgres: litellm)]
  gw -- "traces, no prompt text" --> otel[OTel gateway] --> tempo[Tempo]
  gw -- "model calls with prompt text" --> lf[Langfuse Cloud]
```

## Built vs planned

| Topic | Note 09 (Designed) | Built | Why it changed |
|---|---|---|---|
| Primary model | Gemini | gemini-3.5-flash-lite; 3.8-flash only behind alias deep | 3.8-flash took 54.5 s for one word on the free tier, flash-lite 4.1 s |
| Fallback | Gemini -> Groq -> Ollama | Same | - |
| Retries | Gateway only | Plus: none on timeouts, 2 on 429, 1 on 5xx; timeout 20 s | Retrying timeouts took 166.5 s |
| Aliases | assistant, ops, local, gpu | Plus deep, embed, load-test, fallback-drill; gpu is for month 3 | embed for RAG; load-test is never sent to Langfuse |
| Ollama access | ExternalName Service | Same, full name ollama.ai.svc.cluster.local | Short names get 403 from Ollama's Host check |
| Any pod can reach Ollama | Rule by agreement | Enforced: default-deny egress in ai, only LiteLLM may reach Ollama | Pods in other namespaces have no egress policy yet |
| Who may call the gateway | Virtual key | Key and ingress policy: label tradeflow/llm-client in namespace ai | A leaked key does not work from a pod without the label |
| Telemetry | Metrics, trace, spend record | Traces to Tempo, model calls to Langfuse, spend in Postgres. Gateway metrics not built | Metrics can follow with the gateway SLO |

## Decisions

| Decision | Chosen | Alternative | Why / trade-off |
|---|---|---|---|
| Prompt text | Langfuse only | Also in Tempo | Tempo is for timing; one place to redact later. Cost: two tools to look at |
| Trace link | The assistant forwards traceparent | Separate traces | One trace ID in Tempo and Langfuse |
| Keep load tests out of Langfuse | no-log on alias load-test | Request header or key setting | Those two need a LiteLLM licence and are ignored without one |
| Sampling | Keep every trace that contains the assistant | Slow-trace rule only | The collector decides 10 s after the first span, so a 17.6 s answer was dropped. Cost: more traces, but traffic is low |

## Measured

| What | Number |
|---|---|
| Fallback drill (primary does not exist) | 200 from Groq in 2.2 s |
| Aliases, one-word prompt | assistant 3.8 s, ops 3.9 s, local 6.1 s |
| Local model stays loaded after a call | 120 s |
| Memory | LiteLLM 699 MiB |
| Ingress policy | Before: all 3 test pods got 200. After: labelled pod 200; unlabelled pod in ai and a pod in tradeflow time out |
| Gateway overhead on one chat call in a trace | 1,498.5 ms at the gateway, 1,481.9 ms of it the model call |
| Long traces after the sampling fix | 3 of 3 synthetic 13 s traces kept |

## Known gaps

| Gap | Effect | Next |
|---|---|---|
| One replica | Every AI feature stops during a restart | Accept in the lab |
| No gateway metrics or SLO | Failures show only in traces and in the assistant's own metrics | Add with the assistant SLO |
| Assistant key: 10 requests a minute | About 5 questions a minute (embed + chat) | Decided 2027-01-02: stays at 10; eval runs are paced to fit |
| One 17.6 s answer right after a gateway restart | 14 s passed before the model call; cause not proven, its trace was lost | Traces are now kept; check when it happens again |

Interview line: "The gateway is the only way to a model: network policy enforces it, not agreement. Each app has its own key, a timed-out provider falls back to the next, and one trace ID links the request in Tempo to the prompt in Langfuse."
