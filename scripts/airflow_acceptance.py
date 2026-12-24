"""Trigger real scheduled tasks and report only fixture data and selected evidence."""

import json
import sqlite3
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

DAG = "order_revenue"
SEED = Path("dbt_project/seeds/raw_orders.csv")
READ = "read_and_validate"
TOTAL = "daily_revenue"
TARGET = {"2026-01-01": 15000, "2026-01-02": 7500, "2026-01-03": 2500}


def report(**fields):
    print(json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(), **fields}))


def wait_ready(db):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            with urlopen("http://127.0.0.1:8080/api/v2/monitor/health", timeout=3) as r:
                status = json.load(r)
        except (OSError, ValueError):
            time.sleep(2)
            continue
        services = ("metadatabase", "scheduler", "dag_processor")
        health = {key: status[key]["status"] for key in services}
        parsed = db.execute(
            "SELECT 1 FROM serialized_dag WHERE dag_id = ?", (DAG,)
        ).fetchone()
        if parsed and all(state == "healthy" for state in health.values()):
            report(health=health, dag=DAG, executor="LocalExecutor")
            return
        time.sleep(2)
    raise TimeoutError("Airflow services or serialized DAG unavailable")


def run(db, case):
    run_id = f"manual__{case}_{uuid.uuid4().hex}"
    report(trigger=run_id)
    with open("trigger.log", "a") as log:
        subprocess.run(
            ["airflow", "dags", "trigger", "-r", run_id, DAG],
            stdout=log,
            stderr=log,
            check=True,
            timeout=45,
        )
    previous = None
    deadline = time.monotonic() + 210
    while time.monotonic() < deadline:
        state, start, end = db.execute(
            "SELECT state, start_date, end_date FROM dag_run "
            "WHERE dag_id=? AND run_id=?",
            (DAG, run_id),
        ).fetchone()
        tasks = dict(
            db.execute(
                "SELECT task_id, state FROM task_instance WHERE dag_id=? AND run_id=? "
                "ORDER BY try_number",
                (DAG, run_id),
            )
        )
        if previous != (state, tasks):
            report(run=run_id, state=state, tasks=tasks, start=start, end=end)
            previous = state, tasks
        if state in {"success", "failed"}:
            break
        time.sleep(2)
    else:
        raise TimeoutError(run_id)

    folder = Path("logs") / f"dag_id={DAG}" / f"run_id={run_id}"
    logs = sorted(folder.rglob("*.log"))
    report(run=run_id, task_logs=[str(path) for path in logs])
    if not logs:
        raise RuntimeError("Missing task logs")
    if case == "invalid":
        if state != "failed" or tasks != {READ: "failed", TOTAL: "upstream_failed"}:
            raise RuntimeError("Expected failed validation and blocked downstream")
        message = "Expected nonnegative INT64 cents"
        for attempt in (1, 2):
            path = folder / f"task_id={READ}" / f"attempt={attempt}.log"
            if not path.is_file() or message not in path.read_text(errors="replace"):
                raise RuntimeError(f"Negative amount error missing from {path}")
            report(run=run_id, task=READ, log=str(path), matched_error=message)
        return

    if state != "success" or tasks != {READ: "success", TOTAL: "success"}:
        raise RuntimeError("Expected successful validation and aggregation")
    marker = "Done. Returned value was:"
    for task in (READ, TOTAL):
        for path in logs:
            if path.parent.name != f"task_id={task}":
                continue
            if marker in path.read_text(errors="replace"):
                report(run=run_id, task=task, log=str(path), matched_success=marker)
                break
        else:
            raise RuntimeError(f"No return marker for {task}")
    rows = db.execute(
        "SELECT ti.task_id, x.value FROM xcom_v2 x "
        "JOIN task_instance ti ON ti.id=x.task_instance_id "
        "WHERE ti.dag_id=? AND ti.run_id=? AND x.key=? AND ti.state='success'",
        (DAG, run_id, "return_value"),
    )
    payload = {task: json.loads(value) for task, value in rows}
    report(run=run_id, xcom=payload)
    orders = payload[READ]
    cents = sorted(o["cents"] for o in orders if o["status"] == "completed")
    if len(orders) != 6 or cents != [0, 2500, 5000, 7500, 10000]:
        raise ValueError("Unexpected completed orders")
    if payload[TOTAL] != TARGET:
        raise ValueError("Unexpected daily revenue")


def main():
    db = sqlite3.connect("file:airflow.db?mode=ro", uri=True)
    wait_ready(db)
    original = SEED.read_bytes()
    zero = b"O005,C002,2026-01-03,completed,0"
    if original.count(zero) != 1:
        raise ValueError("Expected exactly one zero-value order O005")
    run(db, "baseline")
    try:
        SEED.write_bytes(original.replace(zero, zero[:-1] + b"-1"))
        run(db, "invalid")
    finally:
        SEED.write_bytes(original)
    run(db, "restored")
    report(result="PASS")


if __name__ == "__main__":
    main()
