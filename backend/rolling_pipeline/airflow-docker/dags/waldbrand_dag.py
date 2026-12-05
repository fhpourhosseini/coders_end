import os
import random
from datetime import datetime, timedelta, timezone
import pandas as pd
import psycopg2
from airflow.decorators import dag, task
from airflow.operators.python import get_current_context


def get_db_connection():
        """Verbindet sich über app_network mit db-container (application_pipeline)."""
        return psycopg2.connect(
        host=os.environ.get("DB_HOST", "db-container"),
        port=os.environ.get("STREAMLIT_CONNECTIONS_POSTGRESQL_PORT", "5432"),
        database=os.environ.get("PIPELINE_DB_NAME", "application_pipeline"),
        user=os.environ.get("POSTGRES_USER", "postgres"),
        password=os.environ["POSTGRES_PASSWORD"],
    )


def run_ki_model_dummy(df_bundesland: pd.DataFrame, conf: dict) -> int:
    """
    Platzhalter für das spätere KI-Modell.
    Erwartet den DataFrame mit den 14-Tage-Rohdaten des Bundeslandes
    und gibt die Waldbrandwahrscheinlichkeit (0 bis 100) zurück.
    """
    if df_bundesland.empty:
        # Fallback, falls für das Bundesland noch keine Wetterdaten geladen wurden
        return random.randint(10, 45)

    # Einfache Dummy-Logik auf Basis echter Messwerte (damit der Wert plausibel schwankt):
    # Höhere Maximaltemperatur und geringere Luftfeuchte erhöhen den Dummy-Wert
    avg_tmax = df_bundesland["tlmax"].dropna().mean() if not df_bundesland["tlmax"].dropna().empty else 20.0
    avg_rf = df_bundesland["rf_mittel"].dropna().mean() if not df_bundesland["rf_mittel"].dropna().empty else 60.0

    score = int(min(95, max(5, (avg_tmax * 2.2) + ((100 - avg_rf) * 0.4) + random.randint(-5, 5))))
    return score


@dag(
    dag_id="waldbrand_14d_pipeline",
    description="Filtert 14-Tage-Wetterdaten nach Bundesland, führt das KI-Modell aus und speichert in forest_fire_results_tb",
    schedule=None,  # Wird ausschließlich manuell über FastAPI (/start) getriggert
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    default_args={
        "owner": "airflow",
        "retries": 1,
        "retry_delay": timedelta(minutes=1),
    },
    tags=["waldbrand", "ki", "bundesland"],
)
def waldbrand_pipeline():

    @task
    def load_bundesland_weather() -> dict:
        context = get_current_context()
        conf = context["dag_run"].conf or {}

        bundesland = conf.get("bundesland")
        if not bundesland:
            raise ValueError("Kein 'bundesland' in dag_run.conf übergeben!")

        conn = get_db_connection()
        try:
            query = """
                SELECT *
                FROM raw_data_geosphere_tb
                WHERE bundesland = %s
                ORDER BY datum ASC, station_id ASC;
            """
            df = pd.read_sql_query(query, conn, params=(bundesland,))
            print(f"{len(df)} Rohdaten-Zeilen für Bundesland '{bundesland}' geladen.")

            # Für XCom (JSON-serialisierbar) umwandeln
            df["datum"] = df["datum"].astype(str)
            return {
                "conf": conf,
                "records": df.to_dict(orient="records"),
            }
        finally:
            conn.close()

    @task
    def predict_and_save(payload: dict):
        conf = payload["conf"]
        df_bundesland = pd.DataFrame(payload["records"])

        # 1. KI-Modell (aktuell Dummy) aufrufen
        wahrscheinlichkeit = run_ki_model_dummy(df_bundesland, conf)

        # 2. Ergebnis in forest_fire_results_tb speichern (exakt wie in FastAPI definiert)
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO forest_fire_results_tb (
                        username, bundesland, gemeinde, latitude, longitude, wahrscheinlichkeit_prozent
                    )
                    VALUES (%s, %s, %s, %s, %s, %s);
                    """,
                    (
                        conf.get("username"),
                        conf.get("bundesland"),
                        conf.get("gemeinde"),
                        conf.get("latitude"),
                        conf.get("longitude"),
                        wahrscheinlichkeit,
                    ),
                )
                conn.commit()
            print(
                f"Dummy-Ergebnis ({wahrscheinlichkeit}%) für {conf.get('gemeinde')} "
                f"({conf.get('bundesland')}) gespeichert."
            )
        finally:
            conn.close()

    daten = load_bundesland_weather()
    predict_and_save(daten)


waldbrand_pipeline()
