"""Обновление снимка DeFi и проверка аналитических витрин."""
import subprocess
from datetime import timedelta

from pendulum import datetime

from airflow.sdk import dag, task

WORKDIR = "/opt/defi"
PYTHON = f"{WORKDIR}/.venv/bin/python"


@dag(
    dag_id="defi_ingest_daily",
    schedule="0 3 * * *",
    start_date=datetime(2025, 1, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    tags=["defi", "ingestion"],
    default_args={"retries": 2, "retry_delay": timedelta(minutes=15)},
)
def defi_ingest_daily():
    @task(execution_timeout=timedelta(minutes=20))
    def publish_snapshot():
        subprocess.run([PYTHON, "pipeline.py", "--once"], check=True, cwd=WORKDIR)

    @task(execution_timeout=timedelta(minutes=5))
    def validate_warehouse():
        subprocess.run(
            [f"{WORKDIR}/.venv/bin/dbt", "test", "--project-dir", "dbt_project", "--profiles-dir", "dbt_project"],
            check=True,
            cwd=WORKDIR,
        )

    publish_snapshot() >> validate_warehouse()


defi_ingest_daily()
