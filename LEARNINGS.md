# LEARNINGS

| Date | What | Number | Notes |
|---|---|---|---|
| 2026-12-18 | Docker VM limits | 6 CPUs, 10496 MiB | Set in Docker Desktop Resources |
| 2026-12-18 | Baseline before cluster | System-wide memory free percentage: 77%; total = 0.00M  used = 0.00M  free = 0.00M  (encrypted) | Nothing project-related running |
| 2026-12-18 | First cluster build (up.sh) | Ready in 120s | kind node and Argo CD from scratch |
| 2026-12-18 | Memory with kind and Argo CD | node 1.288GiB / 9.95GiB; Mac System-wide memory free percentage: 68% |  |
| 2026-12-18 | Rebuild drill 1 (delete, rename, up.sh) | Ready in 70s | Images cached, so faster than the first build |
| 2026-12-18 | Memory with monitoring stack | node 3.781GiB / 9.95GiB; Mac System-wide memory free percentage: 46% |  |
| 2026-12-18 | Grafana memory, measured | now 270 MiB, 1h peak 291 MiB, limit 512Mi | Steady state already exceeded the old 256Mi limit |
| 2026-12-18 | Incident 1: Grafana OOMKilled | 256Mi -> 512Mi, 6 restarts before fix | Startup dashboard load exceeded limit; fixed via Git |
| 2026-12-18 | Incident 2: otel-operator sync Unknown | chart schema rejected kubeRBACProxy key | Removed key; now render charts locally before pushing |
| 2026-12-18 | Memory with OTel pipeline, Tempo, Loki | node 5.824GiB / 9.95GiB; Mac System-wide memory free percentage: 52% |  |
| 2026-12-18 | Memory with Kafka and Postgres | node 6.59GiB / 9.95GiB; Mac System-wide memory free percentage: 53% |  |
| 2026-12-18 | Incident 3: postgres CreateContainerConfigError | Secret postgres-auth missing | Cluster-only secret not created by bootstrap; secrets.sh fixed to pipe values via stdin |
| 2026-12-18 | Memory with Kafka and Postgres | node 6.636GiB / 9.95GiB; Mac System-wide memory free percentage: 56% |  |
| 2026-12-19 | Incident 4: Docker engine 500 after resize | settings file edited by script | Restored backup, resized via Docker Settings; change app settings through the app |
| 2026-12-19 | First end-to-end trace (1 order) | API 12.6 ms (publish 12.1, insert 0.4); Kafka wait ~172 ms; settle 40 ms; total ~225 ms | Publish time dominated by 10 ms writer BatchTimeout |
| 2026-12-27 | Risk service (Java, auto-instrumented) | 3 approved and settled, 1 rejected (1,275,000 > 1,000,000) | One trace across Go, Java and Python; zero tracing code in risk |
| 2026-12-27 | Incident 5: new consumer replayed history | matching (new group, earliest) reprocessed 3 old orders; no damage | Added status guards: each service updates only orders in the status it expects |
| 2026-12-27 | Replay test (idempotency) | duplicate sent to 3 topics: 0 changes, each service logged skips | Status guards hold under replay |
| 2026-12-27 | Memory with full flow and 2 orders/s | node 7.531GiB / 13.63GiB; Mac System-wide memory free percentage: 53% |  |
| 2026-12-27 | SLIs measured (2 orders/s) | API 2.04 req/s, 0 errors, 100% under 300 ms, p99 20-25 ms; settlement p99 <0.25 s; market data age 0-16 s (15 s export) | Error SLI uses good/total; freshness alert threshold must exceed export interval |
| 2026-12-27 | Tempo down 3 min (functional check) | INCIDENT 6: only 1 of ~35 outage-window traces delivered; 421 spans dropped after 145 retries; cause: gateway had no persistent queue or retry config; default retry window exhausted ('no more retries left'). Fix: persistent queue with 1h retry window. Also a few remote-write samples rejected (HTTP 400) during rollout | Persistent queue on gateway |
| 2026-12-27 | Tail sampling (errors, >500 ms, 10% of rest) | Tempo ingest 26.0 -> 3.0 spans/s | Span metrics still from 100% of spans |
| 2026-12-28 | Incident 6 closed: retest after fix | 3-min Tempo outage: 0 spans failed; queue peaked at 28 batches, drained to 0; outage-window traces 31 vs baseline 34 (91%) | Lesson: count only after queue_size is back to 0 (an early count showed 11) |
| 2026-12-28 | Margin job: first run | 44 clients, 6 margin calls, shortfall 33,207.14, 0.66 s; rerun same day gave identical results (md5 match); Kafka 12 messages / 6 distinct call_ids after 2 runs | Rerun safety via fixed cutoff, first price snapshot, upsert |
| 2026-12-28 | Margin job: failure alert test | Job with bad PGHOST failed after 3 attempts; MarginJobFailed fired and reached the phone via ntfy | Pushed metrics vanish ~5 min after a job exits: alerts use max(max_over_time(...[26h])) |
| 2026-12-28 | Ollama qwen3:8b on Mac (Metal) | 40.2 tokens/s; first load 6.4 s; 4.8 GB, 100% GPU; context 4096; system memory free 52% -> 25% while loaded | Unloads after 5 min idle (keep_alive), memory returns |
| 2026-12-28 | Capacity: Mac memory with qwen3:8b loaded | Pressure level 2 (warning); 13,308 pages (~208 MB) swapped out in 60 s; swap 2.07 GB of 3 GB; Docker limit 14 GB, cluster uses 7.9 GiB | Fix planned: Docker 14 -> 12 GB, then re-measure |
| 2027-01-01 | Network policy on kind (kindnet, kind v0.33.0) | Deny-all egress: by name and by IP both BLOCKED; restored on removal | No extra CNI needed; every deny-all policy needs a DNS (port 53) rule |
| 2027-01-01 | Ollama Host-header check | http://ollama:11434 -> 403; ollama.ai.svc.cluster.local and host.docker.internal -> 200 | Ollama bound to 127.0.0.1 accepts only local-looking Host names; LiteLLM uses the full Service name |
| 2027-01-01 | Gemini free-tier latency, one-word prompt, direct | gemini-3.8-flash 54.5 s (101 thinking tokens); gemini-3.5-flash-lite 4.1 s (0) | Primary switched to flash-lite; 3.8-flash kept as the deep alias |
| 2027-01-01 | LiteLLM fallback under a slow primary | Gemini 3.8 timed out, Groq answered: 70.4 s total, Groq itself 0.05 s; with fallbacks disabled 166.5 s (timeouts retried) | timeout 60 -> 20 s; no retries on timeouts, 2 on 429, 1 on 5xx |
| 2027-01-01 | LiteLLM 1.108.36 aliases through the gateway | assistant 3.8 s, ops 3.9 s (flash-lite), local 6.1 s (qwen3:8b); 0 fallbacks | One-word prompt via port-forward |
| 2027-01-01 | Fallback drill (primary = nonexistent Gemini model) | 200 from Groq in 2.2 s; 0 retries, 1 fallback | fallback-drill alias kept in Git; mock_testing_fallbacks is disabled by default in LiteLLM and stays off |
| 2027-01-01 | Network policies in ai (default-deny egress, DNS, LiteLLM-only egress) | Running probe pod: DNS allowed, internet and Ollama blocked (timeouts); LiteLLM: Gemini 1.5 s, Groq 1.1 s, Ollama 5.4 s | Gateway bypass blocked for every pod but LiteLLM |
| 2027-01-01 | Policy enforcement race (kindnet) | A pod tested the instant it starts: all ALLOWED; the same test after 15 s: BLOCKED | kindnet learns new pods ~1 s after start; test policies on running pods; Cilium/Calico avoid the window |
| 2027-01-01 | Virtual keys per app (assistant, opsdesk) | Own alias 200; other aliases 403; $2/30d notional budget, 10 rpm each | 403 = valid key, model not allowed; 401 = bad or revoked key |
| 2027-01-01 | Incident 8: virtual key printed to terminal | Cause: zsh "$AK:a" applied the :a modifier (absolute path) and the label printed the key; revoke 200, old key 401 within ~2 min, new key issued | Always write ${VAR} before a colon; keys only in pipes and arguments, never in labels. Blast radius limited to one alias, $2, 10 rpm |
| 2027-01-01 | Memory: gateway + qwen3:8b loaded | Node 8.55 GiB / 13.63 GiB (LiteLLM +0.65 GiB); Mac free 31% (Dec: 25%); swapouts 0 pages in 60 s (Dec: 13,308); swap 4.1 GB used is historical | Docker stays at 14 GB; re-measure under eval load |
| 2027-01-01 | Assistant v1 latency and cost (Measured) | 20 questions, 5 clients: p50 3.63 s, p95 4.89 s, max 8.16 s (the one re-ask); mean 2,722 input + 97 output tokens; $0.00106 per conversation (list price; free tier used) | evals/assistant/acceptance_v1.py via port-forward, one question per 7 s (key limit 10 rpm); one question = one conversation; all answers from flash-lite, 0 fallbacks; n=20, so p95 is rough |
| 2027-01-01 | Assistant v1 invalid output (Measured) | 1 of 25 invalid on the first try (4%), 0 of 25 after the re-ask | JSON mode + Pydantic; a source ID that was not in the context also counts as invalid |
| 2027-01-01 | Assistant v1 correctness and isolation (Measured) | 20/20 answers matched Postgres; 5/5 cross-client questions leaked nothing; 440 cross-client database reads, 0 leaks | Isolation is in the SQL filter (client ID from the header only), not in the prompt; assistant_ro has SELECT on 3 tables |
| 2027-01-01 | Reranker on arm64 (Measured) | ms-marco-MiniLM-L6-v2 on TEI 1.10.1: 20 passages in 0.135 s median, 12 calls, 2 CPUs, 217 MiB | Local container test; bge-reranker-base was still downloading after 150 s, so it was not compared |
| 2027-01-01 | RAG retrieval (Measured) | 30 questions: recall@5 1.0 (0.967 without the reranker); 0 of 30 wrongly abstained; 4 of 5 off-topic abstained | evals/assistant/retrieval.py; 12 documents, 42 chunks; small clean set with self-written questions; missed abstain: "Can I trade bitcoin options?" at 0.368 |
| 2027-01-01 | RAG abstain threshold (Measured) | 0.28 on the best cosine similarity: relevant 0.332 to 0.644, irrelevant 0.014 to 0.238 | Midpoint on a separate set of 20 questions; the first guess of 0.45 would have rejected 3 of 10 valid ones; reranker scores were not usable for this (a valid question scored 0.0012) |
| 2027-01-01 | RAG retrieval latency (Measured) | 35 searches: p50 0.135 s, p95 0.158 s, max 0.239 s | Embed + hybrid search + rerank, inside the assistant pod, one search per 7 s, embedding model loaded (first call after idle: 1.4 s) |
| 2027-01-01 | Memory with RAG (Measured) | reranker 245 MiB, Qdrant 160 MiB, LiteLLM 699 MiB, assistant 67 MiB; node 8.99 GiB / 13.63 GiB; Mac free 59% | embeddinggemma:300m adds 686 MB on the Mac while loaded (keep_alive 2m) |
| 2027-01-01 | Assistant throughput limit | About 5 questions per minute | Each question makes 2 gateway calls (embed, chat) and the assistant key allows 10 rpm |
