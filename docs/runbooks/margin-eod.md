# Runbook: margin end-of-day job (margin-eod)

What it does: daily at 18:00 IST (CronJob `margin-eod`, namespace `tradeflow`) it computes initial and variation margin per client from settled orders and end-of-day prices, writes `margin_results`, and publishes calls to Kafka `margin.calls`.
Code: `services/margin/main.py`. Deployment: `gitops/platform/tradeflow-services/margin.yaml`. Alerts: `gitops/platform/slo/margin-eod-rules.yaml`.

## Alerts
- MarginJobMissed: no successful run in 26 h. Usual causes: laptop or cluster off at 18:00 (startingDeadlineSeconds 3600 means no catch-up), CronJob suspended, image missing.
- MarginJobFailed: a margin job ended Failed after 3 attempts (backoffLimit 2).

## Check
```
kubectl -n tradeflow get cronjob margin-eod
kubectl -n tradeflow get jobs -l app=margin
kubectl -n tradeflow logs job/<job-name>
kubectl -n tradeflow describe job <job-name>
```
Last result in Postgres: `select business_date, count(*), sum(shortfall) from margin_results group by 1 order by 1 desc limit 3;`

## Fix
- Rerunning is safe: the same day gives the same result (fixed cutoff in `margin_runs`, first price snapshot kept, results upserted).
  `kubectl -n tradeflow create job margin-manual-$(date +%s) --from=cronjob/margin-eod`
- Duplicate margin call messages are expected after a rerun; consumers dedupe on `call_id` (date:client).
- MarginJobFailed keeps firing while the failed job exists: after fixing the cause and a successful rerun, delete it with `kubectl -n tradeflow delete job <job-name>`.
- A missed day cannot be recomputed as of that day (prices and positions have moved on); record it and let the next run proceed.
