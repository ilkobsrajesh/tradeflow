# Sprint M2: client service assistant (PLAN.md Month 2, W6 to W10)

Run with: "run sprint sprint-m2.md". Rules: CLAUDE.md, section "Sprint mode".

## Starting state (2027-01-01)
- LiteLLM v1.108.36 in namespace ai (Argo CD app ai, files gitops/platform/ai/). Aliases: assistant and ops (gemini-3.5-flash-lite), deep (gemini-3.8-flash), groq-fallback (groq/openai/gpt-oss-120b), local (ollama_chat/qwen3:8b, keep_alive 2m), fallback-drill.
- Fallbacks: assistant and ops -> groq-fallback -> local. timeout 20 s; no retries on timeouts.
- Secrets in ai: litellm-secrets, litellm-db, llm-key-assistant, llm-key-opsdesk (key LLM_API_KEY). Virtual keys: assistant may use only the assistant alias, opsdesk only ops.
- Network policies in ai: default-deny-egress, allow-dns, litellm-egress (Postgres 5432, Ollama at 192.168.65.254:11434, internet 443). No ingress policy yet.
- Ollama must be addressed as ollama.ai.svc.cluster.local (short names get 403 from its Host check).
- Free tiers: keep total model traffic low. Gemini limits are per project. Use the local alias for load tests.

## Conventions for every step
- New services are Python 3.15 (python_base in versions.lock.yaml), one folder under services/, with Dockerfile, requirements.txt (pinned), VERSION, and an Argo CD manifest under gitops/platform/ai/.
- Every pod: resource requests and limits, readiness probe, automountServiceAccountToken: false unless it calls the Kubernetes API.
- Every new pod in ai gets an egress NetworkPolicy naming exactly what it may reach.
- Hand-written agent logic (loop, context assembly, tools, guardrails, eval runner): no agent frameworks. Aim for short, readable files.
- Synthetic data and fictional names only.
- Update docs/MAP.md for every new component.

---

## Step 1: finish the gateway
1. Check from the last session: ollama ps shows about 2 minutes UNTIL after a call to local. If not, tell me (the fix moves to the Ollama service).
2. Ingress policy for LiteLLM: only pods labelled tradeflow/llm-client: "true" in namespace ai may reach port 4000.
3. LiteLLM telemetry: send OpenTelemetry traces to the collector gateway (find its service in namespace observability); add that egress to litellm-egress.
4. Design note docs/design/10-llm-gateway-deployed.md: what was built vs note 09, with today's measured numbers from LEARNINGS.md.

Acceptance: a labelled test pod gets 200 from LiteLLM, an unlabelled running pod times out; a LiteLLM span appears in Tempo.

## Step 2: assistant v1 (W6)
Build services/assistant: an HTTP API (POST /ask with header X-Client-Id standing in for a signed-in session).
- Reads the client's orders, settlements and margin results from Postgres with a new read-only role assistant_ro (SELECT only on the tables it needs). The client ID comes only from the header, never from model output.
- Calls LiteLLM alias assistant with the key from secret llm-key-assistant.
- Structured output: a Pydantic model (answer, sources, confidence); validate; on failure re-ask once with the validation error; then return a safe fallback message.
- Prompt in prompts/assistant/v1.md; the prompt version goes into every trace and log line.
- OpenTelemetry: one trace per request with child spans for the database read and the model call, using gen_ai.* attributes (model, input and output tokens). Metrics: request count, latency, tokens and cost per conversation.
- Network policy: egress to LiteLLM 4000, Postgres 5432, the OTel collector, DNS.

SECRET gate: the Postgres password for assistant_ro (print the command for me).
Acceptance: 20 synthetic questions across 5 clients; record p50 and p95 latency, invalid-JSON rate before and after the re-ask, tokens and cost per conversation; a client can never see another client's data (test 5 cross-client questions).

## Step 3: RAG (W7)
- Knowledge: write synthetic documents in knowledge/ (fee schedule, trading rules, margin rules, settlement rules), 10 to 20 files, with headings.
- DECISION gate: embeddings via TEI (check for a linux/arm64 image first) or via an Ollama embedding model behind a LiteLLM alias embed. Also a reranker: available or not on arm64.
- Qdrant (pinned, arm64 checked) in namespace ai with a PVC; versioned collection rules_v1 behind an alias rules.
- Ingestion job: structure-aware chunking (by heading, small overlap), embed, upsert with metadata (doc, section, version).
- Retrieval in the assistant: hybrid if supported, top 20 -> rerank -> top 3 to 5; abstain below a similarity threshold; answers cite sources.
- DECISION gate: Langfuse self-hosted (measure the memory it needs first) or Langfuse Cloud free tier with synthetic data only.

Acceptance: 30 retrieval questions with expected source documents: recall@5, abstain rate, retrieval latency p95.

## Step 4: evals and releases (W8)
- Golden set evals/assistant/golden.yaml: 50 questions with expected facts, expected sources and expected behaviour (answer, abstain, refuse).
- Hand-written runner evals/run.py: runs the set against a prompt version, scores facts, citations, behaviour and retrieval; uses alias deep as the judge with a written rubric; writes a results table to evals/results/.
- Judge calibration: I label 30 answers by hand (gate: print a file for me to label); report agreement (Cohen's kappa).
- prompts/assistant/v2.md with one deliberate improvement; compare v1 and v2 on the golden set.
- Canary: a flagd flag assistant-prompt that sends a percentage of requests to v2; the version is visible in traces.

Acceptance: pass rates for v1 and v2 recorded; kappa recorded; a canary at 10% verified from traces.

## Step 5: cost and capacity (W9)
- Caching: exact-match cache for public FAQ answers only (never personal data); record the hit rate on a repeated-question run.
- Cascade: try flash-lite first, escalate to deep only when validation fails or confidence is low; record the escalation rate and cost per conversation.
- Load test against alias local only (pinned tool, for example k6): find the concurrency at which p95 latency passes 10 s; record tokens/s and Mac memory pressure during the test.

Acceptance: cache hit rate, escalation rate, cost per conversation, local capacity and memory pressure recorded.

## Step 6: guardrails and chaos (W10)
- Input: injection patterns (rules) plus the classifier meta-llama/llama-prompt-guard-2-86m on Groq behind a new LiteLLM alias guard. Record its latency.
- Personal data: redact synthetic account numbers, phone numbers and emails before any model call; restore after; traces hold redacted text only.
- Output: no number in an answer without a source or tool result; no investment advice (policy check); system-prompt leakage check.
- Red-team set evals/assistant/redteam.yaml: at least 50 attacks (injection, data extraction, cross-client, jailbreak); report the attack success rate.
- Chaos Mesh (pinned, arm64 checked) with a script that injects random pod and network faults; run it for 30 minutes against the assistant and record behaviour.
- ADR: instrumentation standards (span names, attributes, metric names).

Acceptance: attack success rate, guardrail latency per check, false-positive rate on the golden set, chaos results recorded.

## END gate
Summary as described in CLAUDE.md, plus: versions added, design notes written, and the list of Python files for walkthroughs.

## Not in this sprint
- 7d cloud outage drill (with the flagd experiments later).
- Consumer scaling experiment (risk 1 to 4 pods) and the margin-eod missed-run fix: separate small tasks.
