# TradeFlow map: what runs where, and which file controls it

Update this file whenever a component is added or moved.

```mermaid
flowchart TD
  git[Git repo: gitops/] --> argo[Argo CD]
  operator[OTel operator: builds collector pods, injects Java agent]

  subgraph tf[namespace tradeflow]
    sim[trader-sim] --> api[order-api]
    api --> risk --> match[matching] --> settle[settlement]
    md[market-data]
    data[(Kafka, Postgres)]
  end

  subgraph ai[namespace ai]
    assistant[assistant] --> litellm[LiteLLM gateway]
    assistant -- "rule search" --> qdrant[(Qdrant: rules)]
    assistant --> reranker[reranker: TEI]
    ingest[rag-ingest job] --> litellm
    ingest --> qdrant
  end
  litellm --> models[Gemini, Groq, Ollama on the Mac]
  litellm -- "prompts, answers, tokens (not alias load-test)" --> langfuse[Langfuse Cloud]
  assistant -- "read only (assistant_ro)" --> data

  subgraph obs[namespace observability]
    agent[OTel agent: agent.yaml] --> gw[OTel gateway: gateway.yaml]
    gw --> tempo[Tempo: traces]
    gw --> loki[Loki: logs]
  end

  subgraph mon[namespace monitoring]
    prom[Prometheus + SLO rules] --> am[Alertmanager] --> phone[ntfy: phone]
    graf[Grafana]
  end

  argo --> tf
  argo --> obs
  argo --> ai
  argo --> mon
  tf -- "traces, metrics (OTLP :4318); logs read from files" --> agent
  assistant -- "traces, metrics (OTLP :4318)" --> agent
  litellm -- "traces, no prompt text (OTLP :4318)" --> gw
  gw -- metrics --> prom
  operator -.-> agent
  operator -.-> gw
  operator -.-> risk
  graf -.-> tempo
  graf -.-> loki
  graf -.-> prom
```

Path of one order's trace: service -> agent -> gateway -> Tempo. Logs take the same path, except the agent reads them from container log files.
Each order passes through the services over Kafka; each service records status in Postgres.

## Where to make a change

Paths are under `gitops/platform/` unless shown otherwise. After a change: commit, push, and Argo CD applies it.

| Change | File |
|---|---|
| Service version, env vars, replicas, limits | `tradeflow-services/<svc>.yaml` |
| Service code | `services/<svc>/`, then `scripts/build.sh` |
| Java auto-tracing | `tradeflow-services/instrumentation.yaml`, plus the annotation in `risk.yaml` |
| Assistant deployment, its network policy | `ai/assistant.yaml` |
| Assistant code; prompt | `services/assistant/`; `prompts/assistant/<version>.md` (built into the image) |
| Assistant database role and secret | `scripts/assistant-db.sh` |
| Rule documents (then raise `services/rag-ingest/VERSION` and the job version) | `knowledge/*.md` |
| Ingestion job, its network policy | `services/rag-ingest/`, `ai/rag-ingest.yaml` |
| Rule search, similarity threshold | `services/assistant/retrieval.py`, `RAG_MIN_SIMILARITY` in `ai/assistant.yaml` |
| Qdrant; reranker model | `ai/qdrant.yaml`; `ai/reranker.yaml` |
| Gateway keys (secrets in ai) | `llm-key-assistant`: aliases assistant, embed; `llm-key-ingest`: alias embed |
| Eval questions; judge rubric; runner | `evals/assistant/golden.yaml`; `evals/assistant/rubric.md`; `evals/run.py`, `evals/judge.py` (start with `scripts/eval.sh <version>`) |
| Eval pod, its network policy | `services/evals/`, `ai/evals.yaml` (key: secret `llm-key-judge`, alias judge) |
| Share of requests per prompt version (canary) | `tradeflow-services/flagd-releases.yaml`, then raise `tradeflow/releases-version` in `flagd.yaml`; check with `scripts/canary-check.sh` |
| Model aliases, fallbacks, timeouts | `ai/litellm-config.yaml` (load tests use alias `load-test`, which Langfuse never sees) |
| Who may call LiteLLM, what LiteLLM may reach | `ai/network-policy.yaml` (callers need the label `tradeflow/llm-client: "true"`) |
| What LiteLLM sends to Langfuse | `callbacks` in `ai/litellm-config.yaml`, env in `ai/litellm.yaml`, secret `langfuse-keys` |
| Kafka, Postgres | `tradeflow-data/kafka.yaml`, `tradeflow-data/postgres.yaml` |
| Log collection, pod labels on telemetry | `otel-collectors/agent.yaml` |
| Queue, retry, sampling, span metrics | `otel-collectors/gateway.yaml` |
| Tempo, Loki settings | `tempo/`, `loki/` |
| Prometheus, Alertmanager routing, Grafana | `monitoring/values.yaml` |
| SLOs and alert rules | `slo/tradeflow-slos.yaml` |
| Which apps exist, chart versions | `gitops/apps/<app>.yaml`, `versions.lock.yaml` |
| Secrets (never in Git) | `scripts/secrets.sh` |
| Fault switches | `scripts/faults.sh` |
| Start, stop, UIs | `scripts/up.sh`, `scripts/reset.sh`, `scripts/ui.sh` |

## Check what is actually running (not what the file says)

| Question | Command |
|---|---|
| Is every app synced and healthy? | `kubectl get applications -n argocd` |
| What config is the gateway really running? | `kubectl -n observability get opentelemetrycollector otel-gateway -o yaml` |
| What env does a service really have? | `kubectl -n tradeflow get deploy <svc> -o yaml` |
| Is data waiting or being lost? | port-forward the gateway on 8888, then read `otelcol_exporter_queue_size` and `otelcol_exporter_send_failed_spans` |
| Is Kafka keeping up? | `kafka-consumer-groups.sh --describe --all-groups` (the LAG column) |

UIs (started by `up.sh`): Argo CD https://localhost:8080, Grafana http://localhost:3000, Prometheus http://localhost:9090, Alertmanager http://localhost:9093.
