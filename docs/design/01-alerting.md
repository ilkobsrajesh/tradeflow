# 01 Alerting pipeline

```mermaid
flowchart LR
  subgraph P[Prometheus: is something wrong?]
    m[Metrics in: scrape 30s or OTLP push] --> r[Recording rules: precompute ratios] --> a[Alert rules: for decides firing]
  end
  subgraph AM[Alertmanager: who, how, how often?]
    d[Dedupe, silence, inhibit] --> ro[Route: first match wins] --> g[Group + timing 30s / 5m / 4h]
  end
  a --> d
  g --> n[ntfy webhook] --> ph[Phone]
```

Files: rules `gitops/platform/slo/*.yaml`; routing and receiver `gitops/platform/monitoring/values.yaml`; ntfy URL secret from `scripts/secrets.sh`.

## Decisions

| Decision | We chose | Alternative | Why / trade-off |
|---|---|---|---|
| Who decides what | Prometheus: is it wrong. Alertmanager: who, when | One tool | Many Prometheus servers feed one Alertmanager without duplicate pages; routing changes without touching rules |
| What pages | Symptoms (SLO burn) plus what SLOs cannot see (stuck orders, missed job, missing metric) | Causes (CPU 90%) | Users feel symptoms; high CPU without impact is not an emergency |
| `for:` | 1-15 min by severity | 0 | Speed vs noise |
| Grouping | `alertname` + `service` | Per alert | 3 related alerts become 1 message |
| Timing | group_wait 30s, group_interval 5m, repeat 4h | Faster | Fewer, batched pages; "resolved" arrives ~5 min late |
| Routing key | Regex of service names | Ownership label (`team:`) | Simple now; a new service is silently unrouted (nearly happened with margin) |
| Unmatched alerts | Root -> `null` | Low-priority channel | Silences defaults; risks silent loss |

## Failures

| What breaks | Effect | How you would know |
|---|---|---|
| Label typo or service missing from regex | Alert dropped silently | `amtool config routes test` |
| ntfy down or rate-limited | Notifications fail | `alertmanager_notifications_failed_total` |
| Cluster or laptop off | Nothing alerts at all | Dead man's switch: route `Watchdog` to an external service that pages when it stops |

Interview line: "I page on SLO burn, not CPU, and use direct alerts only for what an SLO cannot see. Alerting dies with the cluster, so in production Watchdog goes to an external dead man's switch."
