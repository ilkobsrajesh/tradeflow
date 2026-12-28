# 04 Kafka

```mermaid
flowchart LR
  sim[trader-sim] --> api[order-api]
  api -- "orders.new (key client_id)" --> risk
  risk -- orders.checked --> matching
  matching -- trades.executed --> settlement
  md[market-data] -- market.prices --> later1[(future consumers)]
  margin[margin-eod job] -- "margin.calls (call_id = date:client)" --> later2[(future consumers)]
```

Each topic has 3 partitions. Each service is its own consumer group. Lag = newest offset - group position, per partition.
Files: `gitops/platform/tradeflow-data/kafka.yaml`; topics via `TOPIC_IN` / `TOPIC_OUT` in `gitops/platform/tradeflow-services/*.yaml`.

## Decisions

| Decision | We chose | Alternative | Why / trade-off |
|---|---|---|---|
| Between services | Kafka | Direct HTTP chain | Stages can be down and catch up; replayable. Cost: latency (172 ms of 225 ms end to end), ops, eventual consistency |
| Partitions | 3 | More | Max one consumer per partition per group; more = parallelism but more rebalancing |
| Key | `client_id` | None | Per-client ordering for exposure checks. Cost: hot keys |
| Delivery | At least once (commit after processing) | At most once; exactly once | Nothing lost. Cost: duplicates -> idempotent consumers (status guards, incident 5) |
| New group start | `earliest` | `latest` | Misses nothing. Cost: replays history (incident 5) |
| Topic per stage | Yes | One shared topic | Independent, observable lag per stage, replayable |
| Producer idempotence | On (margin) | Off | Stops producer retry duplicates; not whole reruns -> `call_id` |
| Brokers | 1 broker, replication 1 (lab) | 3 brokers, RF 3, acks=all, min ISR 2 | Laptop memory. Production: single point of failure |

## Failures

| What breaks | Effect | How you would know |
|---|---|---|
| Consumer down | Lag grows; no loss within retention | Lag; settlement-overdue alert |
| Crash after processing, before commit | Reprocessed duplicate | Guard log "duplicate or replayed message skipped" |
| New group or offset reset | History replayed | Incident 5 |
| Hot partition | One consumer saturated | Per-partition lag |
| Broker down (single) | Everything stops | order-api errors -> SLO burn |
| Retention expires before catch-up | Messages lost | Lag near retention |
| Stale group offsets on an old topic | False lag | Settlement false lag of 1271 |

At scale: 3+ brokers, RF 3, acks=all, min ISR 2; schema registry; dead-letter topic; lag exporter and alerts; partitions sized for peak consumers.

Interview line: "Kafka decouples the stages so any one can be down and catch up; keys keep each client's orders in sequence; delivery is at least once, so every consumer is idempotent via status guards. I proved it with a replay after a new consumer group re-read all history."
