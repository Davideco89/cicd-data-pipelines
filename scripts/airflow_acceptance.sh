#!/usr/bin/env bash
# Run inside apache/airflow:slim-3.4.1 with /checks and /source mounted read-only.
set -euo pipefail
umask 077
export AIRFLOW_HOME
AIRFLOW_HOME=$(mktemp -d)
cd "$AIRFLOW_HOME"
mkdir dags dbt_project dbt_project/seeds
cp /source/dags/order_revenue.py dags/
cp /source/seeds/raw_orders.csv dbt_project/seeds/

export AIRFLOW__CORE__DAGS_FOLDER="$AIRFLOW_HOME/dags"
export AIRFLOW__DATABASE__SQL_ALCHEMY_CONN="sqlite:///$AIRFLOW_HOME/airflow.db"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export AIRFLOW__CORE__DAGS_ARE_PAUSED_AT_CREATION=False
export AIRFLOW__CORE__EXECUTOR=LocalExecutor
export AIRFLOW__CORE__PARALLELISM=2
export AIRFLOW__CORE__EXECUTION_API_SERVER_URL=http://127.0.0.1:8080/execution/
export AIRFLOW__API_AUTH__JWT_SECRET
AIRFLOW__API_AUTH__JWT_SECRET=$(python -c 'import secrets; print(secrets.token_hex(32))')

# Keep raw service output, credentials and metadata in this disposable container.
services=()
cleanup() {
    if (( ${#services[@]} )); then
        kill "${services[@]}" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 1' INT TERM
if ! timeout 90 airflow db migrate >migration.log 2>&1; then
    echo "Airflow metadata migration failed" >&2
    exit 1
fi
airflow api-server --host 127.0.0.1 --port 8080 --workers 1 >api.log 2>&1 &
services+=("$!")
airflow dag-processor >processor.log 2>&1 &
services+=("$!")
airflow scheduler >scheduler.log 2>&1 &
services+=("$!")
timeout 15m python -u /checks/airflow_acceptance.py
