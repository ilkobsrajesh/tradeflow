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

---

## Harness workstream (added 2026-12-29, pattern-first)

Goal: understand the structure of every harness area well enough to implement it with any tool. Tools are interchangeable implementations of patterns; standardise at the interfaces (OpenAI-compatible API for models, OpenTelemetry for telemetry, MCP for tools, SQL for state).

### Approach

| Kind | Examples | Approach | Why |
|---|---|---|---|
| Infrastructure | LiteLLM, Temporal, Qdrant, OTel/Prometheus/Tempo, Kafka, Postgres | Use the real tool; learn its pattern, contract and failure modes in a design note | Hard to build correctly and the same everywhere |
| Agent logic | Agent loop, context assembly, tools, guardrail checks, eval runner | Build by hand first (about 100-200 lines each) | This is where understanding lives; frameworks become someone else's version of known code |
| Swap tests | Hand loop vs LangGraph; hand eval runner vs promptfoo; Qdrant vs pgvector | Same eval suite against both implementations | Proves the interfaces hold: same results, changed in N lines |

### Areas

| # | Area | Pattern | Contract (in -> out; what fails) | Implementation | Approach | Proof (measured) | When |
|---|---|---|---|---|---|---|---|
| 1 | Model access | Gateway: routing, fallback, quotas | Alias in -> response or 429; provider timeouts and limits | LiteLLM; Ollama (Mac), Gemini, Groq; vLLM in GPU burst | Use | Fallback rate; cost and latency per alias | Month 2; gpu alias month 3 |
| 2 | Instructions | Config as code | Prompt version in -> traceable answer; silent prompt drift | Git + PR review; prompt version in trace metadata | Build | Every answer traceable to a prompt version | Month 2 |
| 3 | Context | Retrieve, rank, assemble within a token budget | Question -> ranked passages with sources; noise, misses, overflow | Hand-written assembly over Qdrant + TEI | Build (store: Use) | Answer quality vs context size; tokens per answer | Months 2-3 |
| 4 | Memory | Short-term state + long-term store | Run state, past incidents -> relevant recall; stale or wrong memory | Workflow state; postmortems collection in Qdrant | Build | Repeat incidents resolved faster | Month 3 |
| 5 | Tools | Typed function contract | Schema + arguments -> bounded result or actionable error; slow or unsafe calls | MCP protocol with hand-written tools (Prometheus, Loki, Tempo, Kubernetes) | Use protocol, build tools | Tool-selection accuracy; tool error rate | Month 3 |
| 6 | Loop control | State machine with budgets | State -> next action or final answer; loops, stalls | Hand-written loop: max steps, time and token budget, stuck detection | Build; swap test vs LangGraph | 0 runaway runs; cost per task | Month 3 |
| 7 | Durability | Event log + deterministic replay | Steps -> resumable history; crashes, repeated steps | Temporal | Use | Worker killed mid-run resumes | Month 3 |
| 8 | Permissions and sandbox | Least privilege + dry-run | Requested action -> allow, deny or needs approval; scope creep | Kubernetes RBAC + ServiceAccount, server-side dry-run, NetworkPolicy | Use | Out-of-scope attempts blocked and logged | Month 3 |
| 9 | Guardrails | Validate at the trust boundary | Untrusted text -> cleaned or blocked; injection, data leaks | Hand-written checks; tool output treated as data | Build | Injection suite: 0 of 20 attacks succeed | Months 3-4 |
| 10 | Human approval | Pause + signal | Pending action -> approve or deny with who and when; timeouts | ntfy + Temporal signal; Postgres audit table | Use + build | Every action has an approver ID | Month 3 |
| 11 | Agent observability | Spans, metrics, events per step | Each step -> telemetry; gaps when context is not propagated | OpenTelemetry GenAI conventions -> Tempo, Prometheus; Langfuse (self-hosted or cloud, decided by memory budget) | Use | One trace per agent run, joined to the app trace | Month 2 onwards |
| 12 | Agent SLOs | SLI ratios + burn-rate alerts | Runs -> success ratio, latency, cost; noisy small samples | Prometheus rules, Alertmanager, ntfy | Use | SLOs and alerts live | Month 3 |
| 13 | Evaluation | Fixed test set + scoring + regression gate | Tasks -> pass rate per release; flaky judge, overfitting | Hand-written runner; fault cases via flagd; baselines K8sGPT and HolmesGPT | Build; swap test vs promptfoo | Pass rate per release; regressions caught | Months 3-4 |
| 14 | Harness chaos | Fault injection on dependencies | Faults (model 429s, tool timeouts, gateway down, poisoned runbook) -> safe failure | flagd + scripted faults | Use + build | Fails safe, no unsafe action | Month 4 (W18) |
| 15 | Release and rollback | Versioned bundle + canary + rollback | Prompt + tools + model pins released together -> one-step rollback | Git tags + Argo CD | Use | Bad prompt rolled back in under 5 min | Month 4 |
| 16 | Coding-agent harness | Instructions + permissions + budgets for a coding agent | - | Claude Code setup (CLAUDE.md, token rules, permission modes) | Document | Design note in docs/design/ | Any time |

### Swap tests

| Test | Interface held constant | Measured |
|---|---|---|
| Hand-written agent loop vs LangGraph | Same tools (MCP), same model alias, same eval suite | Pass rate, cost per task, lines changed |
| Hand-written eval runner vs promptfoo | Same task set and scoring rubric | Same pass rate, effort to switch |
| Qdrant vs pgvector | Same retrieval interface and retrieval eval | Recall at k, latency, lines changed |

## Local model capacity and GPU decision (2026-12-29)

- Measured: qwen3:8b on the Mac = 40.2 tokens/s, 4.8 GB on GPU; with it loaded, memory pressure reached warning (13,308 pages swapped out in 60 s).
- Decision: keep Docker at 14 GB. LiteLLM sends `keep_alive: 2m` so the model unloads soon after use; re-measure pressure under gateway traffic.
- No always-on cloud GPU (about $705/month for an AWS g6.xlarge in ap-south-1).
- Month 3 GPU burst: vLLM on AWS g6.xlarge (1x NVIDIA L4) via Terraform, behind a LiteLLM `gpu` alias; run large eval and load batches; GPU metrics; destroy after each session. Measure tokens/s, cost per 1k tokens, and compare with the Mac and Groq.
- Before the burst: check the AWS quota for G-family instances (often starts at 0 vCPUs) and set an AWS Budgets alarm (e.g. $20/month).

## Python reading workstream (2026-12-31)

Goal: explain the logic and implementation of any automation code in this repo, and read unfamiliar automation code with confidence. Writing from scratch is not the goal.

Each Python file gets a walkthrough after it works: a map (purpose, inputs, outputs), a line-range table (what, why, pattern), three explain-it-back questions, a spot-the-bug exercise, and a 60-second interview explanation. Code blocks stay free of explanatory comments; walkthroughs are separate.

| # | Topic | Learned in | When |
|---|---|---|---|
| 1 | Script structure, functions, data structures, exceptions | services/margin/main.py | Next session |
| 2 | Config from environment variables, logging, exit codes | margin, settlement | Next session |
| 3 | Database access: transactions, upsert | margin | With 1–2 |
| 4 | Kafka consumer loop, at-least-once delivery, status guards | settlement | After 3 |
| 5 | HTTP calls: timeouts, retries with backoff, JSON | LiteLLM client | LiteLLM deploy |
| 6 | OpenTelemetry spans and metrics in code | margin, services | After 5 |
| 7 | Typed data: dataclasses, Pydantic, JSON schema | tools, output validation | Assistant build |
| 8 | Hand-written agent loop | assistant, OpsDesk | Assistant build |
| 9 | Decorators and async/await | MCP tools, parallel calls | Assistant build |
| 10 | MCP tool server | assistant and OpsDesk tools | Assistant build |
| 11 | Eval runner | evals | Evals phase |
| 12 | Temporal workflows and activities | OpsDesk | OpsDesk build |
| 13 | Tests: pytest, mocking models and APIs | agent loop, tools | Evals phase |
| 14 | Packaging: venv, pinned requirements, Dockerfile | every service | Supply-chain task |

Proof: for each file, a 2-minute explanation without notes and the planted bug found.

## Security gap closers (2026-12-31, updated 2027-01-01)

| Task | What | Proof | Effort | When |
|---|---|---|---|---|
| Supply chain in CI | GitHub Actions builds each service image, generates an SBOM (Syft, SPDX JSON) kept as a build artifact, and scans it (Trivy); the build fails on CRITICAL findings | A PR with a deliberately old base image is blocked; every image has an SBOM | ~1 day | After the LiteLLM deploy |
| Enforced network policy | kind's built-in kindnet enforces NetworkPolicy (tested 2027-01-01, kind v0.33.0: egress by IP blocked under deny-all, restored when removed), so no extra plugin. Each agent namespace gets default-deny egress plus DNS to CoreDNS on port 53; allow only the gateway, Prometheus, Loki, Tempo and Temporal; only LiteLLM may reach Ollama (host IP) and the internet on 443. Hostname-based egress (Cilium) is the production upgrade | From an OpsDesk pod, an external URL and a direct Ollama call are both denied | ~0.5 day | With each component as it is deployed, starting with LiteLLM |

## Evidence metrics (measured by the end, recorded in LEARNINGS.md)

| # | Metric | How it is measured | When |
|---|---|---|---|
| 1 | Share of injected incidents resolved by OpsDesk, and unapproved changes | Chaos runs: at least 20 injected faults across 6 fault types; count resolved with approval and verified recovery; unapproved actions must be 0 | Chaos weeks |
| 2 | MTTR with and without OpsDesk | Same faults, timed from injection to recovery: runbook by hand vs OpsDesk with approval | Chaos weeks |
| 3 | Token spend reduction | Same eval workload: everything on the largest model vs routing plus caching; cost from LiteLLM spend logs | After routing and caching |
| 4 | Diagnosis time p95 (OpsDesk) and time to first token p95 (assistant) | Langfuse and Prometheus over the eval set and trader-sim traffic | After LiteLLM and Langfuse |
| 5 | Golden incident scenarios and root-cause accuracy | Size of the OpsDesk golden set; % correct root cause against labels, before and after prompt and guardrail changes | Evals phase |
| 6 | Unsafe or rejected action proposals | Rate across red-team and chaos runs, before and after guardrail changes | Evals phase |
| 7 | Retrieval quality and re-index time | recall@5 and context precision before and after metadata filters and the reranker; runbooks indexed; incremental re-index time vs full rebuild | RAG phase |
| 8 | Time to first token before and after context trimming and prompt caching | Same prompts, p95 from traces | After caching |
| 9 | Alert noise and time to detect | Alerts per chaos week before and after burn-rate rules and grouping; fault injection to alert, p50 | Chaos weeks |
| 10 | Availability achieved | Success SLI over one measured week of trader-sim traffic vs the 99.5% target | Any full week |
| 11 | Telemetry volume | Metric samples per minute, log GB per day, spans per second at peak | Any full week |
| 12 | Rollback time | Prompt or model alias rollback, and an Argo CD revert, timed to recovery | Rollout phase |
| 13 | Supply-chain gate | Images with an SBOM (target 100%); critical findings blocked | After the CI task |
| 14 | Egress enforcement | Blocked share of exfiltration and gateway-bypass attempts (target 100%) | After network policies |

Every number is recorded with its date, method and sample size. Numbers not yet measured are reported as not measured.
