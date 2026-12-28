"""Margin end-of-day job: initial and variation margin per client; publishes margin calls."""
import hashlib
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

import psycopg
from confluent_kafka import Producer
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.propagate import inject
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("margin")

IM_RATE = Decimal(os.environ.get("IM_RATE", "0.10"))
COLL_MIN = Decimal(os.environ.get("COLLATERAL_MIN", "0.08"))
COLL_MAX = Decimal(os.environ.get("COLLATERAL_MAX", "0.20"))
TOPIC_OUT = os.environ.get("TOPIC_OUT", "margin.calls")
LOCAL_TZ = timezone(timedelta(minutes=int(os.environ.get("TZ_OFFSET_MINUTES", "330"))))
CENT = Decimal("0.01")

tracer_provider = TracerProvider()
tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
trace.set_tracer_provider(tracer_provider)
tracer = trace.get_tracer("tradeflow/margin")

meter_provider = MeterProvider(metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=60000)])
metrics.set_meter_provider(meter_provider)
meter = metrics.get_meter("tradeflow/margin")
g_clients = meter.create_gauge("tradeflow_margin_clients", description="Clients processed in the last run")
g_calls = meter.create_gauge("tradeflow_margin_calls", description="Margin calls in the last run")
g_shortfall = meter.create_gauge("tradeflow_margin_shortfall", description="Total shortfall in the last run")
g_duration = meter.create_gauge("tradeflow_margin_run_duration_seconds", description="Duration of the last run")
g_success = meter.create_gauge("tradeflow_margin_last_success_timestamp_seconds", description="Unix time of the last successful run")

DDL = """
create table if not exists margin_runs (business_date date primary key, cutoff timestamptz not null default now());
create table if not exists eod_prices (business_date date not null, symbol text not null, close numeric(18,4) not null, primary key (business_date, symbol));
create table if not exists margin_collateral (client_id text primary key, initial_amount numeric(18,2) not null, created_at timestamptz not null default now());
create table if not exists margin_results (business_date date not null, client_id text not null, position_value numeric(18,2) not null,
  initial_margin numeric(18,2) not null, variation_margin numeric(18,2) not null, collateral_start numeric(18,2) not null,
  collateral_end numeric(18,2) not null, shortfall numeric(18,2) not null, computed_at timestamptz not null default now(),
  primary key (business_date, client_id));
"""

POSITIONS = """
select client_id, symbol, sum(case when lower(side) = 'buy' then qty else -qty end) as net_qty
from orders where status = 'SETTLED' and updated_at < %s group by 1, 2
"""

UPSERT = """
insert into margin_results (business_date, client_id, position_value, initial_margin, variation_margin, collateral_start, collateral_end, shortfall)
values (%s, %s, %s, %s, %s, %s, %s, %s)
on conflict (business_date, client_id) do update set
  position_value = excluded.position_value, initial_margin = excluded.initial_margin, variation_margin = excluded.variation_margin,
  collateral_start = excluded.collateral_start, collateral_end = excluded.collateral_end, shortfall = excluded.shortfall, computed_at = now()
"""


def collateral_share(client_id):
    """Fixed per client: a number between COLL_MIN and COLL_MAX derived from the client ID."""
    h = int.from_bytes(hashlib.sha256(client_id.encode()).digest()[:8], "big") / 2**64
    return COLL_MIN + (COLL_MAX - COLL_MIN) * Decimal(str(round(h, 6)))


def q(x):
    return Decimal(x).quantize(CENT, ROUND_HALF_UP)


def compute(bdate):
    calls, clients, total_shortfall = [], 0, Decimal(0)
    with psycopg.connect() as conn:
        cur = conn.cursor()
        cur.execute(DDL)
        cur.execute("insert into margin_runs (business_date) values (%s) on conflict do nothing", (bdate,))
        cutoff = cur.execute("select cutoff from margin_runs where business_date = %s", (bdate,)).fetchone()[0]
        cur.execute("insert into eod_prices (business_date, symbol, close) select %s, symbol, price from prices on conflict do nothing", (bdate,))
        closes = dict(cur.execute("select symbol, close from eod_prices where business_date = %s", (bdate,)).fetchall())
        prev = dict(cur.execute("select distinct on (symbol) symbol, close from eod_prices where business_date < %s "
                                "order by symbol, business_date desc", (bdate,)).fetchall())
        prev_coll = dict(cur.execute("select distinct on (client_id) client_id, collateral_end from margin_results "
                                     "where business_date < %s order by client_id, business_date desc", (bdate,)).fetchall())
        seeded = dict(cur.execute("select client_id, initial_amount from margin_collateral").fetchall())
        positions = {}
        for client, symbol, qty in cur.execute(POSITIONS, (cutoff,)).fetchall():
            positions.setdefault(client, []).append((symbol, qty))
        for client, legs in sorted(positions.items()):
            value, vm = Decimal(0), Decimal(0)
            for symbol, qty in legs:
                close = closes.get(symbol)
                if close is None:
                    log.warning("no close price for %s; leg skipped", symbol)
                    continue
                value += abs(qty) * close
                if symbol in prev:
                    vm += qty * (close - prev[symbol])
            value, vm = q(value), q(vm)
            im = q(value * IM_RATE)
            if client in prev_coll:
                start = prev_coll[client]
            else:
                if client not in seeded:
                    seeded[client] = q(value * collateral_share(client))
                    cur.execute("insert into margin_collateral (client_id, initial_amount) values (%s, %s) on conflict do nothing",
                                (client, seeded[client]))
                start = seeded[client]
            end = start + vm
            shortfall = max(Decimal(0), im - end)
            cur.execute(UPSERT, (bdate, client, value, im, vm, start, end, shortfall))
            clients += 1
            if shortfall > 0:
                total_shortfall += shortfall
                calls.append({"call_id": f"{bdate}:{client}", "business_date": bdate, "client_id": client,
                              "shortfall": str(shortfall), "initial_margin": str(im), "collateral": str(end)})
    return clients, calls, total_shortfall


def publish(calls):
    errors = []
    producer = Producer({"bootstrap.servers": os.environ["KAFKA_BROKERS"], "enable.idempotence": True})

    def done(err, msg):
        if err is not None:
            errors.append(str(err))

    for call in calls:
        headers = {}
        inject(headers)
        producer.produce(TOPIC_OUT, key=call["client_id"], value=json.dumps(call), headers=list(headers.items()), on_delivery=done)
    remaining = producer.flush(15)
    if remaining or errors:
        raise RuntimeError(f"publish failed: {len(errors)} errors, {remaining} undelivered, first: {errors[:1]}")


def run():
    started = time.time()
    bdate = os.environ.get("BUSINESS_DATE") or datetime.now(LOCAL_TZ).date().isoformat()
    with tracer.start_as_current_span("margin-eod") as span:
        span.set_attribute("margin.business_date", bdate)
        with tracer.start_as_current_span("compute"):
            clients, calls, total_shortfall = compute(bdate)
        with tracer.start_as_current_span("publish") as pspan:
            pspan.set_attribute("margin.calls", len(calls))
            publish(calls)
        span.set_attribute("margin.clients", clients)
        span.set_attribute("margin.calls", len(calls))
    duration = time.time() - started
    g_clients.set(clients)
    g_calls.set(len(calls))
    g_shortfall.set(float(total_shortfall))
    g_duration.set(duration)
    g_success.set(time.time())
    log.info("business_date=%s clients=%d calls=%d shortfall=%s duration_s=%.2f", bdate, clients, len(calls), total_shortfall, duration)


if __name__ == "__main__":
    code = 0
    try:
        run()
    except Exception:
        log.exception("margin run failed")
        code = 1
    finally:
        tracer_provider.shutdown()
        meter_provider.shutdown()
    sys.exit(code)
