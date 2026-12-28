# 06 SLOs and burn rates

Error budget = what the SLO allows to fail. Burn rate = how fast it is being used (1x = exactly 30 days).

| Burn rate | Budget gone in | Budget used in 1 h |
|---|---|---|
| 1x | 30 days | 0.14% |
| 6x (slow alert) | 5 days | 0.83% |
| 14.4x (fast alert) | ~2 days | 2% |

## Our SLOs (2 req/s = 5,184,000 requests / 30 days)

| SLO | Target | Budget / 30 days | Source |
|---|---|---|---|
| Order API success | 99.5% | 25,920 failed requests (3.6 h total outage) | Span metrics, good/total |
| Order API latency | 99% < 300 ms | 51,840 slow requests | Span metrics histogram (300 ms bucket) |
| Settlement | 99% within 5 s | 51,840 late | Settlement order-to-settled histogram |

| Alert | Burn | Error ratio trigger | Windows | Meaning |
|---|---|---|---|---|
| Fast (critical) | 14.4x | 7.2% | 1h AND 5m | 2% of budget in 1 h; gone in ~2 days |
| Slow (warning) | 6x | 3% | 6h AND 30m | 5% of budget in 6 h; gone in 5 days |

Long window = significant, not a blip. Short window = still happening, so the alert clears soon after a fix.
Files: `gitops/platform/slo/tradeflow-slos.yaml` (12 recording rules, alerts).

## Decisions

| Decision | We chose | Alternative | Why / trade-off |
|---|---|---|---|
| Alert style | Multi-window multi-burn-rate | Error rate > X% | Catches sudden and slow burns with few false alarms; rules harder to read -> recording rules |
| SLI formula | good / total | errors / total with `or vector(0)` | Old form showed 0% errors at zero traffic and hid outages |
| Latency SLI | Share under 300 ms | p99 | Ratio is exact (with a 300 ms bucket) and aggregatable; percentiles are estimates |
| SLI source | Server side (span metrics) | Client side, synthetic probes | No code; misses failures before the server (DNS, load balancer) |
| Settlement SLI | End to end (created -> settled) | Per-service latency | What clients feel; stuck orders need the overdue gauge |
| Targets | 99.5 / 99 / 99 | 99.99 | Each extra nine = 10x less budget |
| Window | Rolling 30 days | Calendar month | No reset cliff |

## Pitfalls

| Pitfall | Effect | Guard |
|---|---|---|
| No traffic | Ratio undefined, no alert | No-traffic alert |
| Very low traffic | 1 error in 10 = 10% false fast burn | Fine at 2 req/s; production: minimum request count |
| No bucket at threshold | Inexact SLI | Finer buckets |
| Work that never completes | Invisible to latency SLI | Overdue gauge |
| Target too strict | Constant alerts, ignored | Review against budget use |

At scale: SLOs per user journey, error budget policy (pause risky releases when spent), generators like Sloth or Pyrra, monthly review.

Interview line: "Good-over-total SLIs, because errors-over-total hid a zero-traffic outage. 14.4x over 1h and 5m spends 2% of the monthly budget in an hour; 6x over 6h and 30m. Stuck orders get their own gauge because a latency SLI cannot see work that never finishes."
