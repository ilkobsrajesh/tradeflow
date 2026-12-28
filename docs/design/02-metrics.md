# 02 Metrics collection: pull and push

```mermaid
flowchart LR
  e[Exporters: kube-state-metrics, cAdvisor, node-exporter] -- pull every 30s --> p[Prometheus]
  apps[Apps: OTLP push] --> c[OTel agent + gateway] -- remote write --> p
```

Files: remote write receiver `gitops/platform/monitoring/values.yaml` (`enableRemoteWriteReceiver`); gateway exporter `gitops/platform/otel-collectors/gateway.yaml`.

## Pull vs push

| | Pull (infrastructure, exporters) | Push (our apps, OTLP) |
|---|---|---|
| Is the target dead? | Known: `up = 0` | Unknown: silence = quiet or dead |
| Short-lived jobs | Missed if they exit before a scrape | Work: push before exit |
| One pipeline for traces, logs, metrics | No | Yes; span metrics for free |
| Stale data | Marked stale at once | Lingers ~5 min, then vanishes |
| Network | Prometheus must reach every target | Apps only reach the collector |

## Costs of push, all seen

| Cost | Seen in | Compensation |
|---|---|---|
| No `up` per app | - | No-traffic and metric-missing alerts |
| Series vanish after ~5 min | Margin metrics | `max_over_time(...[26h])` |
| One series per pod | Margin metrics appearing twice | `max(...)` in the rule |
| Out-of-order samples during restarts | HTTP 400s, incident 6 | A few lost points |

## Exporters and metric types

Exporter rules: no state (compute on scrape), raw counters (Prometheus does `rate()`), bounded labels (`client_id` fine, `order_id` breaks Prometheus).

| Type | Use | Ours |
|---|---|---|
| Counter | Only goes up; `rate()` | Span call counts |
| Gauge | Current level | Queue size, price age, last success |
| Histogram | Distribution; aggregatable; precise only to buckets | Settlement latency (300 ms bucket) |
| Summary | Percentiles in the app; not aggregatable across pods | Not used |

Short-lived jobs: Pushgateway (last value forever; stale data, extra part), OTLP push (ours, consistent), textfile collector.

Interview line: "Pull for infrastructure because `up` tells me what is dead; push for apps so traces, logs and metrics share one pipeline. Push loses `up` and staleness, so I compensate with absence alerts and lookback windows."
