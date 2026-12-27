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

TOPIC = os.environ.get("TOPIC_IN", "orders.new")
SCHEMA = """CREATE TABLE IF NOT EXISTS settlements (
  order_id uuid PRIMARY KEY, amount numeric(18,4) NOT NULL, status text NOT NULL,
  settled_at timestamptz NOT NULL DEFAULT now())"""

# Tracing: service name and endpoint come from OTEL_SERVICE_NAME and OTEL_EXPORTER_OTLP_ENDPOINT.
provider = TracerProvider(resource=Resource.create())
provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
trace.set_tracer_provider(provider)
tracer = trace.get_tracer("tradeflow/settlement")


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
            cur = conn.execute("UPDATE orders SET status = 'SETTLED', updated_at = now() WHERE id = %s AND status = 'FILLED'",
                               (order["order_id"],))
            if cur.rowcount == 0:
                return None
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


if __name__ == "__main__":
    main()
