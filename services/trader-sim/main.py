import json
import os
import random
import signal
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone

URL = os.environ.get("ORDER_API_URL", "http://order-api.tradeflow.svc.cluster.local:8080/orders")
RATE = float(os.environ.get("TRADES_PER_SECOND", "2"))
CLIENTS = [f"C-{1000 + i}" for i in range(int(os.environ.get("CLIENTS", "40")))]
BIG_EVERY = int(os.environ.get("BIG_ORDER_EVERY", "50"))
REF_PRICES = {"ACME": 25.5, "GLOBX": 102.0, "NOVA": 48.2, "ORBIT": 12.75, "ZEN": 310.0}
running = True


def log(msg, **fields):
    print(json.dumps({"time": datetime.now(timezone.utc).isoformat(), "level": "INFO", "msg": msg, **fields}), flush=True)


def stop(*_):
    global running
    running = False


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)


def place(n):
    sym = random.choice(list(REF_PRICES))
    qty = 50000 if BIG_EVERY and n % BIG_EVERY == 0 else random.randint(1, 50)
    body = json.dumps({"client_id": random.choice(CLIENTS), "symbol": sym, "side": random.choice(["buy", "sell"]),
                       "qty": qty, "price": REF_PRICES[sym]}).encode()
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"}, method="POST")
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return str(r.status), time.monotonic() - start
    except urllib.error.HTTPError as e:
        return str(e.code), time.monotonic() - start
    except Exception:
        return "error", time.monotonic() - start


def main():
    log("trader-sim started", rate_per_second=RATE, clients=len(CLIENTS), big_order_every=BIG_EVERY)
    counts, latencies, n, last = Counter(), [], 0, time.monotonic()
    interval = 1.0 / RATE if RATE > 0 else 1.0
    while running:
        n += 1
        status, took = place(n)
        counts[status] += 1
        latencies.append(took)
        if time.monotonic() - last >= 60:
            latencies.sort()
            p95 = latencies[int(len(latencies) * 0.95) - 1] if latencies else 0
            log("last 60s", sent=sum(counts.values()), by_status=dict(counts), p95_ms=round(p95 * 1000, 1))
            counts, latencies, last = Counter(), [], time.monotonic()
        time.sleep(max(0.0, interval - took))


if __name__ == "__main__":
    main()
