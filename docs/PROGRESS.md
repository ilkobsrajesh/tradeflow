# TradeFlow progress

```mermaid
flowchart LR
  subgraph M1[Month 1: platform and TradeFlow]
    A[Docker limits] --> B[kind] --> C[Argo CD] --> D[GitHub and app-of-apps] --> E[Prometheus and Grafana]
    E --> F[OTel Operator and Collector] --> G[Tempo and Loki]
    G --> H[Kafka and Postgres] --> I[Order API and Settlement] --> J[Risk, Matching, market data]
    J --> K[SLOs, alerts, resilience]
  end
  subgraph M2[Month 2: client assistant LLMOps]
    L0[Margin end-of-day job] --> L[Gateway and assistant v1] --> M[RAG] --> N[Evals and prompt releases] --> O[Cache, cascades, cost] --> P[Guardrails and Chaos Mesh]
  end
  subgraph M3[Month 3: AgentOps]
    Q[Assistant agent with MCP tools] --> R[OpsDesk agent] --> S[Temporal, approval, CI evals] --> T[Fix as PR]
  end
  subgraph M4[Month 4: AIOps]
    U[Anomaly and correlation] --> V[OpsDesk vs K8sGPT and HolmesGPT]
  end
  subgraph M5[Month 5: MLOps and GPU]
    W[Surveillance model lifecycle] --> X[vLLM, quantization, LoRA]
  end
  subgraph M6[Month 6: evidence]
    Y[Repo, demo, write-ups] --> Z[Interviews]
  end
  K --> L0
  P --> Q
  T --> U
  V --> W
  X --> Y
  classDef done fill:#2e7d32,color:#fff
  classDef doing fill:#f9a825,color:#000
  classDef next fill:#9e9e9e,color:#fff
  classDef blocked fill:#c62828,color:#fff
  class A,B,C,D,E,F,G,H,I,J done
  class K doing
  class L,M,N,O,P,Q,R,S,T,U,V,W,X,Y,Z,L0 next
```

| Item | State | Evidence |
|---|---|---|
| Docker limits | Built | 6 CPUs, 14 GB VM (docker info: 13.6 GiB) |
| kind and Argo CD | Built | up.sh build 120 s; node 1.29 GiB |
| GitHub and app-of-apps | Built | root app + 10 child apps, all Synced/Healthy |
| Prometheus and Grafana | Built | Grafana limit 512Mi (OOMKilled at 256Mi) |
| OTel Operator and Collector | Built | agent + gateway collectors, cert-manager |
| Tempo and Loki | Built | Grafana data sources wired |
| Kafka and Postgres | Built | Kafka KRaft single broker |
| Order API and Settlement | Built | first end-to-end trace across Kafka |
| Risk, Matching, market data | Built | one trace across Go, Java and Python; replay test: 0 changes; trader-sim at 2 orders/s; 3 flagd faults |
| SLOs, alerts, resilience | Doing | SLO rules and ntfy routing built; tail sampling 26.0 -> 3.0 spans/s (Measured); to do: Tempo outage retest, scaling experiment |
