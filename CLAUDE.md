# TradeFlow
6-month learn-by-doing AI platform project. Goal: an AI platform, LLMOps or AI SRE role.
Full plan: docs/PLAN.md (read only when I ask). Progress: docs/PROGRESS.md.

## The system
- TradeFlow: a small fictional trading platform. Order API (Go) -> Kafka -> Risk (Java) -> Matching (Go) -> Kafka -> Settlement (Python) -> Postgres, an end-of-day Margin job (CronJob), plus a market-data simulator and a trader load generator. Faults switched on with flagd.
- Client service assistant: clients ask about their orders, settlements and fees (RAG, tools, guardrails). Main LLMOps and AgentOps depth.
- OpsDesk: AI SRE assistant for the on-call team (alert investigation, RCA, fix PRs with approval). Main AI SRE and AIOps depth.
- Later: a trade-surveillance model in the risk check (MLOps).

## Me and machine
Senior DevOps engineer, new to AI concepts. Skip Kubernetes basics; explain AI concepts with an analogy and the end-to-end flow.
Personal Mac, M4 Pro, 24 GB, zsh. Docker Desktop: 6 CPUs, 14 GB. Ollama runs natively on macOS.

## Stack
kind (1 node, context kind-tradeflow), Argo CD, Prometheus, Grafana, Alertmanager, OTel Operator and Collector, Tempo, Loki, Kafka, Postgres, flagd, LiteLLM, Ollama.
Models: Gemini free tier (primary), Groq free tier (fallback), one small local model.
Pin every version in versions.lock.yaml and verify it online. LiteLLM: official image with a fixed tag.

## How we work (token budget matters)
- My mentor in claude.ai chat gives me files and commands, and I run them in my terminal.
- Use Claude Code mainly to debug an error, generate service boilerplate from a spec, or edit many files at once.
- Do only what I ask. Don't explore the repo. Don't read docs/PLAN.md unless I ask.
- Keep answers short. Show diffs and wait for my approval before changing anything.
- Always pass --context kind-tradeflow to kubectl.
- With long command output, show only the relevant lines (tail, grep).
- Never print, echo or commit secrets.
- Textbook trading concepts, fictional names and synthetic data only. Nothing from any real employer or client.
- Label work Designed, Built or Measured. Numbers go in LEARNINGS.md.

## Current status
- Month 1 built: platform, full order flow, SLOs with ntfy alerts, gateway resilience (Tempo outage retest passed, incident 6 closed), Milestone 1 write-up.
- Month 2 started: margin-eod CronJob, Ollama qwen3:8b baseline (40.2 tokens/s), LLM gateway design note 09. Decision 2026-12-29 (PLAN.md): Docker stays at 14 GB; LiteLLM sends keep_alive 2m; re-measure memory under gateway traffic.
- Next: deploy LiteLLM, then assistant v1. Still open: margin-eod missed its 18:00 run on 2026-12-28 (Mac asleep, 1 h start deadline); consumer scaling experiment (risk 1 to 4 pods).

## "Stop for the day"
1. Update Current status (3 lines at most) and the node states in docs/PROGRESS.md.
2. Commit if I approve.
3. Run scripts/reset.sh 1 (unloads models, stops the cluster, quits Docker).

## "Start the day"
1. Run scripts/up.sh.
2. Check pods and Argo CD sync; report only problems.
3. Tell me where we left off in 3 lines.

## Map
- docs/MAP.md shows what runs where and which file controls it. Update it whenever a component is added or moved.

## Sprint mode
When I say "run sprint <file>", these rules replace "How we work" until the sprint ends or I say "stop".
- Work through docs/sprints/<file> step by step without waiting for approval between steps. Read only the files a step needs.
- After each step: run its acceptance check, record numbers in LEARNINGS.md (with date, method, sample size), commit with a message naming the step, push.
- After every push: refresh the Argo CD app and confirm .status.sync.revision equals git rev-parse HEAD before testing.
- Stop and wait for me at every gate:
  - SECRET: any new credential. Print the exact command for me to run with hidden prompts (read -rs). Never read, print or pipe a secret value into your own context.
  - DESTRUCTIVE: deleting a cluster, namespace, PVC, database or Git history; force-push; scripts/reset.sh 2 or 3.
  - DECISION: a step marked DECISION. Give options, a recommendation and the trade-off in 5 lines.
  - END: the end of the sprint. Give a summary: what was built, the numbers, open issues, and which Python files need a walkthrough.
- Tests that need an API key run inside a pod that mounts the secret with envFrom. Never load a key into the shell.
- In zsh always write ${VAR}, never $VAR, especially before a colon.
- Verify every new version online before pinning it; add it to versions.lock.yaml. Check that images have a linux/arm64 build.
- Test network policies from a pod that has been running for at least 15 seconds.
- A step that fails twice with the same error: stop, show the error and the two attempts, and wait.
- Label each result Built or Measured. Never report a number you did not measure.
