# 05 Tracing across services and Kafka

```mermaid
sequenceDiagram
  participant API as order-api (Go, manual)
  participant K as Kafka
  participant R as risk (Java, auto agent)
  participant M as matching (Go, manual)
  participant S as settlement (Python, manual)
  API->>K: orders.new + traceparent header
  K->>R: consume, extract traceparent, child span
  R->>K: orders.checked + new traceparent
  K->>M: consume, extract, child span
  M->>K: trades.executed + new traceparent
  K->>S: consume, extract, child span
```

traceparent = `00-<trace id, 32 hex>-<parent span id, 16 hex>-01`. Same trace ID for the whole order; each hop sets itself as parent.
Files: inject/extract in `services/order-api`, `services/matching` (Go), `services/settlement`, `services/margin` (Python); Java via `gitops/platform/tradeflow-services/instrumentation.yaml` + annotation in `risk.yaml`.

## Decisions

| Decision | We chose | Alternative | Why / trade-off |
|---|---|---|---|
| Context over Kafka | W3C traceparent in message headers | In body; no propagation | Standard, any language. Cost: manual inject/extract in Go and Python |
| Instrumentation | Manual SDK (Go, Python); auto agent (Java) | All auto or all manual | Auto: zero code, covers Kafka/JDBC; less control, slower start. Manual: exact names; more code |
| Messaging spans | Parent-child, one trace | New trace per consumer + span links | One waterfall per order. Cost: huge traces for batch or fan-out (use links there) |
| SLIs | Span metrics in gateway | App code metrics | No code. Only as good as span names and status |
| Resource attributes | service.name, service.namespace, deployment.environment + pod labels | None | Filtering; keep values bounded |
| Margin calls | Trace context in margin.calls headers | None | Future consumers join the trace |

## Failures

| What breaks | Effect | How you would know |
|---|---|---|
| A service does not propagate | Trace splits in two | Two root traces for one order |
| Kafka wait longer than tail sampling decision window (~30 s) | Partial traces | Traces missing services, during heavy lag |
| Java agent not injected | Gap where risk should be | No auto-instrumentation init container on risk |
| IDs in span names | Span metrics series explode | Series count growth |
| Clock skew across nodes | Odd gaps or overlaps | (single node here) |

At scale: messaging semantic conventions, span links for batch consumers, decision window above normal lag, checks that new services propagate context.

Interview line: "One order is one trace across Go, Java and Python: context rides in Kafka headers as W3C traceparent; Java is auto-instrumented by an injected agent, Go and Python by hand. If Kafka lag exceeds tail sampling's decision window you get partial traces."
