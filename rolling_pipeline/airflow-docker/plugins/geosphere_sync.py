import os
import io
import time
import requests
import pandas as pd
import psycopg2
from psycopg2.extras import execute_values
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

BASE_URL = "https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d"
PARAMETERS = [
    "tl_ii", "tlmax", "tl_mittel",
    "vvbft_ii", "vv_mittel",
    "rfb_ii", "rf_ii", "rf_mittel",
    "rr_iii", "sh", "p_mittel"
]
TABLE_NAME = "raw_data_geosphere_tb"


def get_db_connection():
    return psycopg2.connect(
        host=os.environ.get("PIPELINE_DB_HOST") or os.environ.get("DB_HOST", "db-container"),
        port=os.environ.get("PIPELINE_DB_PORT", "5432"),
        database=os.environ.get("PIPELINE_DB_NAME", "application_pipeline"),
        user=os.environ.get("PIPELINE_DB_USER") or os.environ.get("STREAMLIT_CONNECTIONS_POSTGRESQL_USERNAME") or os.environ["POSTGRES_USER"],
        password=os.environ.get("PIPELINE_DB_PASSWORD") or os.environ.get("STREAMLIT_CONNECTIONS_POSTGRESQL_PASSWORD") or os.environ["POSTGRES_PASSWORD"]
    )


def request_with_backoff(url: str, params: dict = None, max_retries: int = 3) -> requests.Response:
    for attempt in range(max_retries):
        resp = requests.get(url, params=params, timeout=60)
        if resp.status_code == 429:
            wait_sec = int(resp.headers.get("Retry-After", 15 * (attempt + 1)))
            time.sleep(wait_sec)
            continue
        resp.raise_for_status()
        return resp
    raise RuntimeError("GeoSphere API Rate Limit (429) erreicht.")


def sync_14_days_raw_data():
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f"""
                CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
                    station_id INT,
                    station_name VARCHAR(100),
                    bundesland VARCHAR(50),
                    datum DATE,
                    tl_ii FLOAT,
                    tlmax FLOAT,
                    tl_mittel FLOAT,
                    vvbft_ii FLOAT,
                    vv_mittel FLOAT,
                    rfb_ii FLOAT,
                    rf_ii FLOAT,
                    rf_mittel FLOAT,
                    rr_iii FLOAT,
                    sh FLOAT,
                    p_mittel FLOAT,
                    updated_at TIMESTAMPTZ DEFAULT NOW(),
                    PRIMARY KEY (station_id, datum)
                );
            """)
            conn.commit()

            # Wiener Lokalzeit verwenden
            gestern = datetime.now(ZoneInfo("Europe/Vienna")).date() - timedelta(days=1)
            ziel_tage = [gestern - timedelta(days=i) for i in range(14)]
            min_tag, max_tag = min(ziel_tage), max(ziel_tage)

            # Aktive COMBINED-Messstellen & Bundesländer holen
            meta = request_with_backoff(f"{BASE_URL}/metadata").json()
            station_map = {
                int(st["id"]): {"name": st["name"], "state": st["state"]}
                for st in meta.get("stations", [])
                if st.get("is_active") is True and st.get("type") == "COMBINED"
            }

            if not station_map:
                raise RuntimeError("Keine aktiven COMBINED-Stationen in den Metadaten gefunden.")

            # Alle 14 Tage abrufen (ca. 3.500 Zeilen -> sehr schnell & fängt Nachmeldungen ab)
            params = {
                "parameters": PARAMETERS,
                "start": min_tag.strftime("%Y-%m-%dT00:00:00"),
                "end": max_tag.strftime("%Y-%m-%dT23:59:59"),
                "station_ids": list(station_map.keys()),
                "output_format": "csv"
            }
            csv_resp = request_with_backoff(BASE_URL, params=params)
            df = pd.read_csv(io.StringIO(csv_resp.text))

            if df.empty:
                print("Warnung: Leere CSV-Antwort von GeoSphere erhalten.")
                return

            df["datum"] = pd.to_datetime(df["time"]).dt.date
            df["station"] = df["station"].astype(int)
            df = df[df["datum"].isin(ziel_tage)].copy()

            # Fehlende Parameter-Spalten sicherheitshalber ergänzen (verhindert KeyError)
            for col in PARAMETERS:
                if col not in df.columns:
                    df[col] = None

            # Leere Zeilen (alle Messwerte NaN/None) herausfiltern
            df = df.dropna(subset=PARAMETERS, how="all")

            # NaN sauber in SQL-kompatibles None umwandeln
            df = df.astype(object).where(pd.notnull(df), None)

            rows = []
            for _, r in df.iterrows():
                info = station_map.get(r["station"], {"name": "Unbekannt", "state": "Unbekannt"})
                rows.append((
                    r["station"], info["name"], info["state"], r["datum"],
                    r["tl_ii"], r["tlmax"], r["tl_mittel"],
                    r["vvbft_ii"], r["vv_mittel"],
                    r["rfb_ii"], r["rf_ii"], r["rf_mittel"],
                    r["rr_iii"], r["sh"], r["p_mittel"]
                ))

            # UPSERT: Aktualisiert auch verspätet gemeldete Messwerte!
            insert_sql = f"""
                INSERT INTO {TABLE_NAME} (
                    station_id, station_name, bundesland, datum,
                    tl_ii, tlmax, tl_mittel, vvbft_ii, vv_mittel,
                    rfb_ii, rf_ii, rf_mittel, rr_iii, sh, p_mittel
                ) VALUES %s
                ON CONFLICT (station_id, datum) DO UPDATE SET
                    station_name = EXCLUDED.station_name,
                    bundesland   = EXCLUDED.bundesland,
                    tl_ii        = EXCLUDED.tl_ii,
                    tlmax        = EXCLUDED.tlmax,
                    tl_mittel    = EXCLUDED.tl_mittel,
                    vvbft_ii     = EXCLUDED.vvbft_ii,
                    vv_mittel    = EXCLUDED.vv_mittel,
                    rfb_ii       = EXCLUDED.rfb_ii,
                    rf_ii        = EXCLUDED.rf_ii,
                    rf_mittel    = EXCLUDED.rf_mittel,
                    rr_iii       = EXCLUDED.rr_iii,
                    sh           = EXCLUDED.sh,
                    p_mittel     = EXCLUDED.p_mittel,
                    updated_at   = NOW();
            """
            execute_values(cur, insert_sql, rows)
            print(f"{len(rows)} Messzeilen in {TABLE_NAME} synchronisiert (Insert/Update).")

            # Tag 15 (und älter) löschen
            cur.execute(f"DELETE FROM {TABLE_NAME} WHERE datum < %s;", (min_tag,))
            conn.commit()
    finally:
        conn.close()
