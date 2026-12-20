"""Reconcile the small, versioned orders fixture without external services."""

import csv
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from airflow.sdk import dag, task

HEADER = ["order_id", "customer_id", "order_date", "status", "amount_cents"]


def validate_orders(lines):
    reader = csv.reader(lines, strict=True)
    if next(reader, None) != HEADER:
        raise ValueError("Unexpected orders header")

    seen = set()
    orders = []
    for order_id, customer_id, day, status, amount in reader:
        if not order_id.strip() or order_id in seen:
            raise ValueError("Expected a unique, nonempty order ID")
        seen.add(order_id)
        if not customer_id.strip() or date.fromisoformat(day).isoformat() != day:
            raise ValueError("Invalid customer ID or order date")
        if status not in {"completed", "cancelled"}:
            raise ValueError("Invalid order status")
        if not re.fullmatch("[0-9]+", amount) or int(amount) > 2**63 - 1:
            raise ValueError("Expected nonnegative INT64 cents")
        orders.append({"day": day, "status": status, "cents": int(amount)})
    if not orders:
        raise ValueError("Empty orders fixture")
    return orders


def daily_revenue(orders):
    totals = {}
    for order in orders:
        if order["status"] == "completed":
            day = order["day"]
            totals[day] = totals.get(day, 0) + order["cents"]
    return totals


@dag(
    schedule=None,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    default_args={
        "retries": 1,
        "retry_delay": timedelta(seconds=30),
        "execution_timeout": timedelta(minutes=2),
    },
)
def order_revenue():
    @task
    def read_and_validate():
        seed = Path(__file__).resolve().parents[1] / "dbt_project/seeds/raw_orders.csv"
        with seed.open(encoding="utf-8", newline="") as stream:
            return validate_orders(stream)

    task(daily_revenue)(read_and_validate())


revenue_dag = order_revenue()
