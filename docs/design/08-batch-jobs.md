# 08 Batch jobs (margin end of day)

```mermaid
flowchart LR
  cj[CronJob: daily 18:00 IST] --> job[Job: 2 retries, 600 s cap] --> pod[Pod: runs then exits]
  pod --> s1[Fix cutoff: margin_runs] --> s2[Compute + upsert: margin_results] --> s3[Publish: margin.calls] --> s4[Push metrics, exit 0 or 1]
  ksm[kube-state-metrics: job status] --> fa[MarginJobFailed, for 1m]
  ls[Last success gauge, pushed] --> ma[MarginJobMissed, 26h lookback]
```

Files: `services/margin/main.py`, `gitops/platform/tradeflow-services/margin.yaml`, `gitops/platform/slo/margin-eod-rules.yaml`, `docs/runbooks/margin-eod.md`.

## Decisions

| Decision | We chose | Alternative | Why / trade-off |
|---|---|---|---|
| Scheduler | Kubernetes CronJob | Airflow, Argo Workflows, Temporal | Built in. Cost: no job dependencies, no backfill, minimal UI |
| Schedule | Daily 18:00, timeZone Asia/Kolkata | Weekdays | Simple missed alert. Cost: not a business calendar |
| Overlap | concurrencyPolicy Forbid | Allow, Replace | Never two runs on the same day at once |
| Late start | startingDeadlineSeconds 3600 | None | No surprise catch-up hours later. Cost: skipped days must be noticed (alert) |
| Retries, hangs | backoffLimit 2, activeDeadlineSeconds 600 | Defaults | Retry blips, kill hung runs |
| Rerun safety | Fixed cutoff, first price snapshot, upsert | Delete+insert, append | Same day, same result (md5 proven). Cost: two extra tables |
| Collateral | Roll forward from previous day's end | Mutate a balance | Never reads its own same-day output, so reruns are safe |
| Publish order | After DB commit | Before; transactional outbox | DB is truth. Cost: crash between commit and publish -> calls unsent until rerun (duplicates via call_id). Prod: outbox |
| Metrics | OTLP push, flush at exit | Pushgateway | Consistent. Cost: 26h lookback |
| Failure signal | Exit code 1 | Log only | Kubernetes and kube-state-metrics see it -> alert |

## Failures

| What breaks | Effect | How you would know |
|---|---|---|
| Cluster or laptop off at 18:00 | Run skipped | MarginJobMissed next day |
| Database unreachable | 3 tries, Failed | MarginJobFailed (tested to phone) |
| Kafka down after commit | Results saved, calls not sent, job fails | MarginJobFailed; rerun publishes |
| Rerun | Same results, duplicate messages | call_id dedupe |
| Hung run | Killed at 600 s | MarginJobFailed |
| Agent down at job exit | Metrics lost: false MarginJobMissed | Check job status first |

At scale: business-day calendar, backfill (needs as-of prices and positions), workflow engine ordering end-of-day jobs, SLO "finished by 18:30".

Interview line: "For a batch job the SLO is 'ran on time and succeeded', and the classic failure is silence. I alert on missing success (pushed timestamp, 26h lookback) and on Kubernetes job failure, tested to my phone. Reruns give the same answer via fixed cutoff, price snapshot and upserts; duplicate messages are absorbed by a call ID."
