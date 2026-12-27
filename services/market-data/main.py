import json
import math
import os
import random
import signal
import sys
import time
from datetime import datetime, timezone

import psycopg
from confluent_kafka import Producer
from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.metrics import Observation
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource

last_update = {"t": 0.0}
meter_provider = MeterProvider(resource=Resource.create(),
                               metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=15000)])
metrics.set_meter_provider(meter_provider)
metrics.get_meter("tradeflow/market-data").create_observable_gauge(
    "tradeflow.marketdata.last_update", unit="s", description="Unix time of the last successful price update",
    callbacks=[lambda options: [Observation(last_update["t"])]])

SYMBOLS = {"ACME": 25.5, "GLOBX": 102.0, "NOVA": 48.2, "ORBIT": 12.75, "ZEN": 310.0}
TOPIC = os.environ.get("TOPIC_OUT", "market.prices")
TICK = float(os.environ.get("MD_TICK_SECONDS", "1"))
SCHEMA = """CREATE TABLE IF NOT EXISTS prices (
  symbol text PRIMARY KEY, price numeric(18,4) NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())"""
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


def log(level, msg, **fields):
    print(json.dumps({"time": datetime.now(timezone.utc).isoformat(), "level": level, "msg": msg, **fields}), flush=True)


def stop(*_):
    global running
    running = False


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)


def connect_db():
    for _ in range(60):
        try:
            conn = psycopg.connect("", autocommit=True)
            conn.execute(SCHEMA)
            return conn
        except psycopg.OperationalError as e:
            log("INFO", "waiting for database", error=str(e))
            time.sleep(2)
    sys.exit("database not reachable")


def main():
    conn = connect_db()
    producer = Producer({"bootstrap.servers": os.environ["KAFKA_BROKERS"], "linger.ms": 20})
    prices = dict(SYMBOLS)
    ticks = 0
    log("INFO", "market data started", symbols=list(prices), tick_seconds=TICK)
    while running:
        if flag("market-data-frozen", False):
            time.sleep(TICK)
            continue
        with conn.transaction():
            for sym in prices:
                prices[sym] = round(prices[sym] * math.exp(random.gauss(0, 0.001)), 4)
                conn.execute("INSERT INTO prices (symbol, price, updated_at) VALUES (%s, %s, now()) "
                             "ON CONFLICT (symbol) DO UPDATE SET price = EXCLUDED.price, updated_at = now()", (sym, prices[sym]))
                producer.produce(TOPIC, key=sym, value=json.dumps({"symbol": sym, "price": prices[sym], "ts": time.time()}))
        last_update["t"] = time.time()
        producer.poll(0)
        ticks += 1
        if ticks % 30 == 0:
            log("INFO", "prices published", ticks=ticks, prices=prices)
        time.sleep(TICK)
    producer.flush(5)
    meter_provider.shutdown()
    conn.close()


if __name__ == "__main__":
    main()
