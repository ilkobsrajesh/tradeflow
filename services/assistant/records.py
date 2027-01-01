"""Reads one client's records. Every query filters on client_id, which comes only from the request header."""
import re

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# PGHOST, PGDATABASE, PGUSER (assistant_ro) and PGPASSWORD come from the environment.
pool = ConnectionPool("", min_size=1, max_size=4, open=False, timeout=5, kwargs={"row_factory": dict_row, "autocommit": True})

UUID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I)

ORDERS = """
select o.id, o.symbol, o.side, o.qty, o.price as limit_price, o.exec_price, o.status, o.risk_reason, o.created_at,
       s.amount as settled_amount, s.settled_at
from orders o left join settlements s on s.order_id = o.id
where o.client_id = %(client)s {extra} order by o.created_at desc limit 10"""
COUNTS = "select status, count(*) as n from orders where client_id = %(client)s group by status"
MARGIN = "select * from margin_results where client_id = %(client)s order by business_date desc limit 1"


def clean(row):
    return {k: str(v) for k, v in row.items() if v is not None}


def read(client_id, question):
    """Returns a list of records, each with an "id" that the model can cite."""
    mentioned = UUID.findall(question)[:5]
    args = {"client": client_id, "ids": mentioned}
    with pool.connection() as conn:
        orders = conn.execute(ORDERS.format(extra=""), args).fetchall()
        if mentioned:
            orders += conn.execute(ORDERS.format(extra="and o.id = any(%(ids)s::uuid[])"), args).fetchall()
        counts = conn.execute(COUNTS, args).fetchall()
        margin = conn.execute(MARGIN, args).fetchone()
    records = {}
    records["order-totals"] = {"id": "order-totals", "note": "all orders of this client, by status",
                               **{r["status"]: r["n"] for r in counts}}
    if margin:
        rid = f"margin:{margin['business_date']}"
        records[rid] = {**clean(margin), "id": rid, "note": "latest end-of-day margin result; shortfall above 0 is a margin call"}
    for o in orders:
        rid = f"order:{o['id']}"
        records[rid] = {**clean(o), "id": rid}
    return list(records.values())
