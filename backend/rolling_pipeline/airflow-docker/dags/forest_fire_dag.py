from datetime import datetime, timedelta, timezone
import json
import os
import random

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

def load_station_metadata(bundesland):#koordinaten

    conn = get_db_connection()

    try:
        query = """
            SELECT
                station_id,
                station_name,
                bundesland,
                gemeinde,
                latitude,
                longitude

            FROM station_municipality_map_tb

            WHERE bundesland = %s;
        """

        metadata = pd.read_sql_query(
            query,
            conn,
            params=(bundesland,)
        )

        return metadata

    finally:
        conn.close()


#dummy-ai
def run_ki_model_dummy(df_station: pd.DataFrame, station_name: str) -> int:
  """Platzhalter für das spätere KI-Modell (bekommt NUR Stationsdaten & Wetterwerte)."""
  if df_station.empty:
    return random.randint(10, 45)

  tmax = df_station["tlmax"].dropna()
  rf = df_station["rf_mittel"].dropna()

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
#general ai-interface
def predict_fire_probability(
    df_station,
    station_name
):

    return run_ki_model_dummy(
        df_station,
        station_name
    )



@dag(
    dag_id="forest_fire_dag",
    description=(
        "Filtert 14-Tage-Wetterdaten, führt das KI-Modell pro Station aus und"
        " speichert das Ergebnis."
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
    },
    default_args={
        "owner": "airflow",
        "retries": 1,
        "retry_delay": timedelta(minutes=1),
    },
    tags=["waldbrand", "ki", "bundesland"],
)
def forest_fire_pipeline():

  @task
  def load_bundesland_weather() -> dict:
    context = get_current_context()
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
      records = json.loads(df.to_json(orient="records"))

      return {
          "conf": conf,
          "records": records,
      }
    finally:
      conn.close()

  @task
  def predict_and_save(payload: dict):
    context = get_current_context()
    dag_run_id = context["dag_run"].run_id
    conf = payload["conf"]
    df_bundesland = pd.DataFrame(payload["records"])

    user_id = conf.get("user_id")
    if user_id is None:
      raise ValueError("Keine user_id vorhanden!")

    user_id = int(user_id)
    bundesland = conf["bundesland"]

    # Geografische Daten laden
    metadata = load_station_metadata(bundesland)

    print(metadata.head())

    if df_bundesland.empty:
      print(f"Keine Wetterdaten für Bundesland '{bundesland}' gefunden.")
      return

    df_bundesland = df_bundesland.merge(
    metadata[
        [
            "station_id",
            "gemeinde",
            "latitude",
            "longitude"
        ]
    ],
    on="station_id",
    how="left"
)

    conn = get_db_connection()
    try:
      with conn.cursor() as cur:
        # Jede Messstation des Bundeslands einzeln durch die KI schicken
        for (station_id, station_name), df_station in df_bundesland.groupby(
            ["station_id", "station_name"]
        ):
          # KI erhält ausschließlich Stationsdaten & Wetterwerte (ohne Gemeinde/Lat/Lon)
          probability = predict_fire_probability(
                df_station.drop(
                  columns=[
                    "gemeinde",
                    "latitude",
                    "longitude"
                  ]
                ),
                station_name
        )
        last_date = df_station["datum"].max()
        station_info = df_station.iloc[-1]
        gemeinde = station_info["gemeinde"]
        latitude = station_info["latitude"]
        longitude = station_info["longitude"]

        cur.execute(
              """
                        INSERT INTO forest_fire_results_tb (
                            dag_run_id,
                            user_id,
                            username,
                            bundesland,
                            gemeinde,
                            latitude,
                            longitude,
                            station_id,
                            station_name,
                            measurement_date,
                            probability_percentage
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                        """,
              (
                  dag_run_id,
                  user_id,
                  conf.get("username"),
                  bundesland,
                  gemeinde,
                  float(latitude),
                  float(longitude),
                  int(station_id),
                  station_name,
                  last_date,
                  probability,
              ),
          )
      conn.commit()
      print(
          f"Alle Stations-Ergebnisse für '{bundesland}' (Run {dag_run_id})"
          " gespeichert."
      )
    finally:
      conn.close()

  daten = load_bundesland_weather()
  predict_and_save(daten)


forest_fire_pipeline()
