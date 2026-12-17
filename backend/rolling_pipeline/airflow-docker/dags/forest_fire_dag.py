from datetime import datetime, timedelta, timezone
import os
import random
import json
from airflow.sdk import Param, dag, get_current_context, task
import pandas as pd
import psycopg2

BUNDESLAENDER = [
    "Burgenland",
    "Kärnten",
    "Niederösterreich",
    "Oberösterreich",
    "Salzburg",
    "Steiermark",
    "Tirol",
    "Vorarlberg",
    "Wien",
]


def get_db_connection():
  """Verbindet sich mit der Pipeline-Datenbank."""
  return psycopg2.connect(
      host=os.environ.get("PIPELINE_DB_HOST")
      or os.environ.get("DB_HOST", "db-container"),
      port=os.environ.get("STREAMLIT_CONNECTIONS_POSTGRESQL_PORT", "5432"),
      database=os.environ.get("PIPELINE_DB_NAME", "application_pipeline"),
      user=os.environ.get("POSTGRES_USER", "postgres"),
      password=os.environ["POSTGRES_PASSWORD"],
  )


def run_ki_model_dummy(df_bundesland: pd.DataFrame, conf: dict) -> int:
  """Platzhalter für das spätere KI-Modell."""
  if df_bundesland.empty:
    return random.randint(10, 45)

  tmax = df_bundesland["tlmax"].dropna()
  rf = df_bundesland["rf_mittel"].dropna()

  avg_tmax = tmax.mean() if not tmax.empty else 20.0
  avg_rf = rf.mean() if not rf.empty else 60.0

  score = int(
      min(
          95,
          max(
              5,
              (avg_tmax * 2.2) + ((100 - avg_rf) * 0.4) + random.randint(-5, 5),
          ),
      )
  )
  return score


@dag(
    dag_id="forest_fire_dag",
    description=(
        "Filtert 14-Tage-Wetterdaten, führt das KI-Modell aus und speichert das"
        " Ergebnis."
    ),
    schedule=None,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    params={
        "bundesland": Param(
            default="Wien",
            type="string",
            enum=BUNDESLAENDER,
            description="Ausgewähltes Bundesland",
        ),
        "user_id": Param(
            default=1,
            type="integer",
            minimum=1,
            description="ID des anfragenden Benutzers",
        ),
        "username": Param(
            default="manual_test",
            type=["null", "string"],
            description="Benutzername (optional)",
        ),
        "gemeinde": Param(
            default=None,
            type=["null", "string"],
            description="Gemeindename (optional)",
        ),
        "latitude": Param(
            default=None,
            type=["null", "number"],
            description="Breitengrad (optional)",
        ),
        "longitude": Param(
            default=None,
            type=["null", "number"],
            description="Längengrad (optional)",
        ),
    },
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
    # Enthält automatisch die Defaults aus @dag + alle per API/UI übergebenen conf-Werte
    conf = dict(context["params"])

    bundesland = conf.get("bundesland")
    if not bundesland:
      raise ValueError("Kein 'bundesland' übergeben!")

    conn = get_db_connection()
    try:
      query = """
                SELECT
                    station_id,
                    station_name,
                    bundesland,
                    datum,
                    tl_ii,
                    tlmax,
                    tl_mittel,
                    vvbft_ii,
                    vv_mittel,
                    rfb_ii,
                    rf_ii,
                    rf_mittel,
                    rr_iii,
                    (
                        SELECT AVG(wert)
                        FROM unnest(ARRAY[sh, sh_manu, shneu_manu]) AS werte(wert)
                    ) AS schneewert,
                    p_mittel
                FROM raw_data_geosphere_tb
                WHERE bundesland = %s
                ORDER BY datum ASC, station_id ASC;
            """
      df = pd.read_sql_query(query, conn, params=(bundesland,))

      print(
          f"{len(df)} Rohdaten-Zeilen für Bundesland '{bundesland}' geladen."
      )

      df["datum"] = df["datum"].astype(str)
      
     # Wandelt jedes NaN / NaT zuverlässig in echtes Python-None um:
      records = json.loads(df.to_json(orient="records"))
      return {
          "conf": conf,
          "records": records,
      }
    finally:
      conn.close()

  @task
  def predict_and_save(payload: dict):
    conf = payload["conf"]
    df_bundesland = pd.DataFrame(payload["records"])

    user_id = conf.get("user_id")
    if user_id is None:
      raise ValueError("Keine user_id vorhanden!")

    user_id = int(user_id)
    wahrscheinlichkeit = run_ki_model_dummy(df_bundesland, conf)

    conn = get_db_connection()
    try:
      with conn.cursor() as cur:
        cur.execute(
            """
                    INSERT INTO forest_fire_results_tb (
                        user_id,
                        username,
                        bundesland,
                        gemeinde,
                        latitude,
                        longitude,
                        wahrscheinlichkeit_prozent
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s);
                    """,
            (
                user_id,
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
          f"Ergebnis ({wahrscheinlichkeit}%) für "
          f"{conf.get('gemeinde')} ({conf.get('bundesland')}) "
          f"für Benutzer-ID {user_id} gespeichert."
      )
    finally:
      conn.close()

  daten = load_bundesland_weather()
  predict_and_save(daten)


waldbrand_pipeline()

