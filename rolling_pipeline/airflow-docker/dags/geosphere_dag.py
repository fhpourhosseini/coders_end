from datetime import datetime, timedelta, timezone
from airflow.decorators import dag, task

# Importiert direkt aus /opt/airflow/plugins/geosphere_sync.py
from geosphere_sync import sync_14_days_raw_data


@dag(
    dag_id="geosphere_14d_wetter_sync",
    description="Synchronisiert täglich die letzten 14 Tage von GeoSphere Austria",
    schedule="30 7 * * *",  # Täglich um 07:30 UTC
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    default_args={
        "owner": "airflow",
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
    },
    tags=["wetter", "geosphere"],
)
def geosphere_wetter_dag():

    @task
    def run_sync():
        sync_14_days_raw_data()

    run_sync()


geosphere_wetter_dag()
