# 03 OTel pipeline

```mermaid
flowchart LR
  apps[Apps: OTLP :4318] --> agent[OTel agent: one per node, adds pod labels]
  logs[Log files: /var/log/pods] --> agent
  subgraph GW[OTel gateway]
    sm[Span metrics: from 100% spans]
    ts[Tail sampling: errors, slow, assistant, 10%]
    lg[Logs: batched]
  end
  agent --> sm
  agent --> ts
  agent --> lg
  sm -- remote write --> prom[Prometheus]
  ts -- disk queue, 1h retry --> tempo[Tempo]
  lg -- disk queue, 1h retry --> loki[Loki]
```

Files: `gitops/platform/otel-collectors/agent.yaml`, `gateway.yaml`, `rbac.yaml`; app endpoints in `gitops/platform/tradeflow-services/*.yaml` and `instrumentation.yaml`.

## Decisions

| Decision | We chose | Alternative | Why / trade-off |
|---|---|---|---|
| Layout | Two tiers: agent per node + central gateway | Apps to backends directly, or gateway only | Agent: cheap, local, pod labels. Gateway: sampling, queues, credentials in one place. Cost: extra hop; gateway is a single point of failure (1 replica) |
| Sampling | Tail, at gateway | Head, in app | Keeps every error and slow trace. Cost: gateway buffers traces in memory; all spans of a trace must reach the same gateway |
| SLIs vs sampling | Span metrics before sampling (`forward` connector) | Metrics after sampling | SLIs count 100% while storing 10% of normal traces |
| Export queue | Disk, 1h retry | Memory (default) | Survives outages and restarts (incident 6: 421 lost -> 0). Cost: 1Gi PVC, burst on recovery |
| Logs | Agent reads files (`filelog`) | Apps send OTLP logs | Any app, no code. Cost: parsing; host file access |
| Protocol | Apps -> agent OTLP HTTP 4318; gateway -> Tempo gRPC 4317 | gRPC everywhere | HTTP simpler for apps; gRPC efficient between collectors |
| Management | Operator + CRs | Helm chart per collector | Operator also injects the Java agent. Cost: extra controller + cert-manager |

## Failures

| What breaks | Effect | How you would know |
|---|---|---|
| Tempo or Loki down | Queued on disk up to 1h, then dropped | `queue_size` up; `send_failed_*` |
| Gateway down | Agents retry briefly from memory, then drop | Agent `otelcol_exporter_send_failed_*`; gateway pod status |
| Gateway out of memory (tail sampling) | OOM, in-flight traces lost | Restarts; fix: `memory_limiter` processor |
| Too many span metric labels | Prometheus overload | Series count growth |
| Looking for one normal request | Trace may be sampled out | Expected; metrics still count it |

At scale: several gateways with a trace-ID load-balancing exporter in the agents; `memory_limiter` everywhere; autoscaling; Kafka between agents and gateways at very large scale.

Interview line: "Agents per node for local collection and pod labels, a gateway for the heavy work: span metrics from 100% of spans, tail sampling that keeps every error and slow trace, and a disk queue that turned a 3-minute backend outage from 421 lost spans into zero."
