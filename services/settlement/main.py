import json
import logging
import os
import random
import signal
import sys
import time

import psycopg
from confluent_kafka import Consumer
from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind, Status, StatusCode
from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View

TOPIC = os.environ.get("TOPIC_IN", "orders.new")
SCHEMA = """CREATE TABLE IF NOT EXISTS settlements (
  order_id uuid PRIMARY KEY, amount numeric(18,4) NOT NULL, status text NOT NULL,
  settled_at timestamptz NOT NULL DEFAULT now())"""

# Tracing: service name and endpoint come from OTEL_SERVICE_NAME and OTEL_EXPORTER_OTLP_ENDPOINT.
provider = TracerProvider(resource=Resource.create())
provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
trace.set_tracer_provider(provider)
tracer = trace.get_tracer("tradeflow/settlement")

meter_provider = MeterProvider(
    resource=Resource.create(),
    metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=15000)],
    views=[View(instrument_name="tradeflow.settlement.latency",
                aggregation=ExplicitBucketHistogramAggregation([0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120, 300]))])
metrics.set_meter_provider(meter_provider)
settle_latency = metrics.get_meter("tradeflow/settlement").create_histogram(
    "tradeflow.settlement.latency", unit="s", description="Seconds from order creation to settlement")


def _overdue(options):
    """Filled orders not settled within 5 seconds. Queried at each export, even while consumption is paused."""
    try:
        with psycopg.connect("", autocommit=True, connect_timeout=3) as c:
            n = c.execute("SELECT count(*) FROM orders WHERE status = 'FILLED' AND updated_at < now() - interval '5 seconds'").fetchone()[0]
        return [metrics.Observation(n)]
    except Exception:
        return []


metrics.get_meter("tradeflow/settlement").create_observable_gauge(
    "tradeflow.settlement.overdue", callbacks=[_overdue], description="Filled orders not settled within 5 seconds")


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {"time": self.formatTime(record), "level": record.levelname, "msg": record.getMessage()}
        ctx = trace.get_current_span().get_span_context()
        if ctx.is_valid:
            entry["trace_id"] = format(ctx.trace_id, "032x")
            entry["span_id"] = format(ctx.span_id, "016x")
        entry.update(getattr(record, "fields", {}))
        return json.dumps(entry)


handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
log = logging.getLogger("settlement")
log.addHandler(handler)
log.setLevel(logging.INFO)


def info(msg, **fields):
    log.info(msg, extra={"fields": fields})


def error(msg, **fields):
    log.error(msg, extra={"fields": fields})


running = True

FLAGD = os.environ.get("FLAGD_URL", "http://flagd.tradeflow.svc.cluster.local:8016")
_flag_cache = {}


def flag(key, default):
    """Fault flag from flagd (OFREP), cached for 5 seconds. Any error means "no fault"."""
    import urllib.request
    hit = _flag_cache.get(key)
    if hit and time.time() - hit[1] < 5:
        return hit[0]
    value = default
    try:
        req = urllib.request.Request(f"{FLAGD}/ofrep/v1/evaluate/flags/{key}", data=b'{"context":{}}',
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=1) as r:
            value = json.loads(r.read()).get("value", default)
    except Exception:
        value = default
    _flag_cache[key] = (value, time.time())
    return value


def stop(*_):
    global running
    running = False


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)


def connect_db():
    for _ in range(30):
        try:
            conn = psycopg.connect("", autocommit=True)  # PGHOST, PGUSER, PGPASSWORD, PGDATABASE
            conn.execute(SCHEMA)
            return conn
        except psycopg.OperationalError as e:
            info("waiting for database", error=str(e))
            time.sleep(2)
    raise SystemExit("database not reachable")


def settle(conn, order):
    with tracer.start_as_current_span("settle order", kind=SpanKind.CLIENT, attributes={
        "db.system": "postgresql", "db.operation": "INSERT/UPDATE", "order.id": order["order_id"]}):
        time.sleep(random.uniform(0.02, 0.1))  # simulated clearing work
        amount = round(order["qty"] * order["price"], 4)
        with conn.transaction():
            cur = conn.execute("UPDATE orders SET status = 'SETTLED', updated_at = now() WHERE id = %s AND status = 'FILLED' "
                               "RETURNING EXTRACT(EPOCH FROM now() - created_at)::float8", (order["order_id"],))
            row = cur.fetchone()
            if row is None:
                return None
            settle_latency.record(row[0])
            conn.execute("INSERT INTO settlements (order_id, amount, status) VALUES (%s, %s, 'SETTLED') "
                         "ON CONFLICT (order_id) DO NOTHING", (order["order_id"], amount))
        return amount


def main():
    conn = connect_db()
    consumer = Consumer({"bootstrap.servers": os.environ["KAFKA_BROKERS"], "group.id": "settlement",
                         "auto.offset.reset": "earliest", "enable.auto.commit": False})
    consumer.subscribe([TOPIC])
    info("settlement consuming", topic=TOPIC)
    try:
        while running:
            if flag("settlement-paused", False):
                time.sleep(1)
                continue
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                error("kafka error", error=str(msg.error()))
                continue
            carrier = {k: v.decode() for k, v in (msg.headers() or []) if v is not None}
            parent = propagate.extract(carrier)  # continue the trace started in order-api
            with tracer.start_as_current_span(f"{TOPIC} process", context=parent, kind=SpanKind.CONSUMER, attributes={
                "messaging.system": "kafka", "messaging.destination.name": TOPIC, "messaging.operation": "process",
                "messaging.kafka.partition": msg.partition(), "messaging.kafka.offset": msg.offset()}) as span:
                try:
                    order = json.loads(msg.value())
                    span.set_attribute("order.id", order["order_id"])
                    span.set_attribute("client.id", order["client_id"])
                    amount = settle(conn, order)
                    if amount is None:
                        span.set_attribute("settlement.decision", "SKIPPED_NOT_FILLED")
                        info("duplicate or replayed message skipped", order_id=order["order_id"])
                    else:
                        info("order settled", order_id=order["order_id"], amount=amount)
                except Exception as e:
                    span.record_exception(e)
                    span.set_status(Status(StatusCode.ERROR, str(e)))
                    error("settlement failed, message skipped", error=str(e))
            consumer.commit(message=msg, asynchronous=False)
    finally:
        consumer.close()
        conn.close()
        provider.shutdown()
        meter_provider.shutdown()


if __name__ == "__main__":
    main()
