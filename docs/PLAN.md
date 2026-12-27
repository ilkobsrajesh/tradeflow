# TradeFlow plan v3 (2026-12-18)
Pace: about 2 h on weekdays plus a longer weekend session. Order matters, days don't: move on when a step passes its check.
After each phase: break-and-fix (chaos with a written hypothesis), a postmortem or ADR, and numbers in LEARNINGS.md.
Week N starts 2026-12-16 plus 7 x (N-1) days.

## Month 1: platform, telemetry and TradeFlow v1 (weeks 1-5, ends 2027-01-19)
- W1: Docker limits, kind, Argo CD, up.sh and reset.sh, GitHub repo, app-of-apps. ADR-001 local-first.
- W2: Prometheus, Grafana, Alertmanager; cert-manager; OTel Operator; Collector agent (DaemonSet) and gateway (Deployment); Tempo; Loki. ADR-002 telemetry architecture.
- W3: Kafka (single broker) and Postgres; Order API (Go) and Settlement (Python) with auto-instrumentation; trace context across REST and Kafka.
- W4: Risk (Java, gRPC), Matching (Go), market-data simulator, trader load generator, flagd fault switches.
- W5 (experiment): scale risk from 1 to 2 to 3 to 4 pods under load. Measure the rebalance pause, partition assignment, per-partition lag and throughput; confirm a 4th pod sits idle with 3 partitions, and that one client's orders stay on one pod.
- W5: SLOs (order acceptance latency, settlement within window, market-data freshness), burn-rate alerts to phone, persistent queues and retry in the Collector, tail sampling. Chaos: backend down, consumer lag, stuck settlement. Milestone 1 demo.

## Month 2: LLMOps through the client service assistant (weeks 6-10, ends 2027-02-23)
- W6 (first): Margin service: an end-of-day Kubernetes CronJob that computes initial and variation margin from positions and market-data prices, stores margin calls in Postgres; SLO: the margin run completes by its cutoff. Textbook, simplified rules and fictional names only.
- W6: Ollama and LiteLLM gateway (aliases, fallback), the assistant v1 with structured output and validation, OTel GenAI spans, tokens and cost per conversation.
- W7: RAG over a fee schedule and trading rules (TEI, Qdrant), with sources. Langfuse.
- W8: golden set, evals and an LLM judge; versioned prompt releases with canary.
- W9: semantic cache, cascades, A/B tests; load test to find capacity and cost per conversation.
- W10: guardrails: prompt injection, cross-client data leakage, PII. Chaos Mesh with a random-fault script. Instrumentation standards ADR.

## Month 3: AgentOps (weeks 11-15, ends 2027-03-30)
- W11-12: the assistant becomes an agent: tools via MCP (order lookup, settlement status, cancel order with confirmation), scoped to the client's own data; budgets on tokens, steps and time.
- W13: OpsDesk agent with read-only MCP tools for Prometheus, Grafana and Kubernetes; traced end to end.
- W14: Temporal for durable runs; human approval; evals in GitHub Actions blocking bad prompt or model changes.
- W15: OpsDesk proposes a fix PR for one fault type; human approves; Argo CD applies.

## Month 4: AIOps and AI SRE (weeks 16-19, ends 2027-04-27)
- W16-17: metric anomaly detection, log clustering, alert correlation and noise reduction.
- W18 (chaos session, doubles as AIOps evaluation): run every fault (flagd risk delay, settlement pause, market-data freeze, backend down, plus AI faults such as model rate limits and invalid JSON), each with a written hypothesis; record system behaviour (lag, SLO impact, alert timing, recovery) and how well OpsDesk, K8sGPT and HolmesGPT diagnose it.
- W18: K8sGPT and HolmesGPT vs OpsDesk on the same injected incidents: time to detect, time to root cause, accuracy.
- W19: indirect prompt injection via log and order data; optional Go tool; optional eBPF auto-instrumentation.

## Month 5: MLOps and GPU (weeks 20-23, ends 2027-05-25)
- W20-21: trade-surveillance model in the risk check: versioned synthetic data, training pipeline, model registry, signed model, canary rollout, drift monitoring.
- W22-23: rented GPU (provider chosen then, with an ADR): vLLM, load tests, full precision vs quantized, LoRA adapter, cost per request.

## Month 6: evidence and interviews (weeks 24-26, ends 2027-06-15)
- W24: repo polish, architecture diagram, demo video, write-ups with numbers.
- W25: one open-source contribution; certification exam.
- W26: interview stories and mock interviews.

## Memory rule
Each phase's components get their own Argo CD app. Scale idle parts to zero. Raise Docker to 12-14 GB only if measurements show the need.
