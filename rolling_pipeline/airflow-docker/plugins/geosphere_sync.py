import os
import io
import time
import requests
import pandas as pd
import psycopg2
from psycopg2 import sql
from psycopg2.extras import execute_values
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

BASE_URL = "https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d"
PARAMETERS = [
    "tl_ii", "tlmax", "tl_mittel",
    "vvbft_ii", "vv_mittel",
    "rfb_ii", "rf_ii", "rf_mittel",
    "rr_iii", "sh", "sh_manu", "shneu_manu", "p_mittel"
]
TABLE_NAME = "raw_data_geosphere_tb"


def get_db_connection():
    return psycopg2.connect(
        host=os.environ.get("PIPELINE_DB_HOST") or os.environ.get("DB_HOST", "db-container"),
        port=os.environ.get("PIPELINE_DB_PORT", "5432"),
        database=os.environ.get("PIPELINE_DB_NAME", "application_pipeline"),
        user=(
            os.environ.get("PIPELINE_DB_USER")
            or os.environ.get("STREAMLIT_CONNECTIONS_POSTGRESQL_USERNAME")
            or os.environ["POSTGRES_USER"]
        ),
        password=(
            os.environ.get("PIPELINE_DB_PASSWORD")
            or os.environ.get("STREAMLIT_CONNECTIONS_POSTGRESQL_PASSWORD")
            or os.environ["POSTGRES_PASSWORD"]
        ),
    )


def request_with_backoff(url: str, params: dict = None, max_retries: int = 3) -> requests.Response:
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, params=params, timeout=60)
            if resp.status_code in (429, 502, 503, 504):
                retry_after = resp.headers.get("Retry-After", "")
                wait_sec = int(retry_after) if retry_after.isdigit() else 15 * (attempt + 1)
                time.sleep(wait_sec)
                continue
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            if attempt == max_retries - 1:
                raise RuntimeError(f"GeoSphere API Anfrage fehlgeschlagen nach {max_retries} Versuchen.") from exc
            time.sleep(15 * (attempt + 1))


def sync_14_days_raw_data():
    table_ident = sql.Identifier(TABLE_NAME)
    idx_ident = sql.Identifier(f"idx_{TABLE_NAME}_datum")

    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql.SQL("""
                CREATE TABLE IF NOT EXISTS {table} (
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
                    sh_manu FLOAT,
                    shneu_manu FLOAT,
                    p_mittel FLOAT,
                    updated_at TIMESTAMPTZ DEFAULT NOW(),
                    PRIMARY KEY (station_id, datum)
                );
                CREATE INDEX IF NOT EXISTS {idx} ON {table} (datum);
            """).format(table=table_ident, idx=idx_ident))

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

            params = {
                "parameters": PARAMETERS,
                "start": min_tag.strftime("%Y-%m-%dT00:00:00"),
                "end": max_tag.strftime("%Y-%m-%dT23:59:59"),
                "station_ids": list(station_map.keys()),
                "output_format": "csv",
            }
            csv_resp = request_with_backoff(BASE_URL, params=params)
            df = pd.read_csv(io.StringIO(csv_resp.text))

            if df.empty:
                print("Warnung: Leere CSV-Antwort von GeoSphere erhalten.")
                return

            df["datum"] = pd.to_datetime(df["time"]).dt.date
            df["station"] = df["station"].astype(int)
            df = df[df["datum"].isin(ziel_tage)].copy()

            for col in PARAMETERS:
                if col not in df.columns:
                    df[col] = None

            df = df.dropna(subset=PARAMETERS, how="all")
            if df.empty:
                print("Warnung: Keine gültigen Messwerte im Zeitraum gefunden.")
                return

            df["station_name"] = df["station"].map(lambda s: station_map.get(s, {}).get("name", "Unbekannt"))
            df["bundesland"] = df["station"].map(lambda s: station_map.get(s, {}).get("state", "Unbekannt"))

            ordered_cols = ["station", "station_name", "bundesland", "datum"] + PARAMETERS
            df = df[ordered_cols].astype(object).where(pd.notnull(df[ordered_cols]), None)
            rows = list(df.itertuples(index=False, name=None))

            insert_sql = sql.SQL("""
                INSERT INTO {table} (
                    station_id, station_name, bundesland, datum,
                    tl_ii, tlmax, tl_mittel, vvbft_ii, vv_mittel,
                    rfb_ii, rf_ii, rf_mittel, rr_iii, sh, sh_manu, shneu_manu, p_mittel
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
                    sh_manu      = EXCLUDED.sh_manu,
                    shneu_manu   = EXCLUDED.shneu_manu,
                    p_mittel     = EXCLUDED.p_mittel,
                    updated_at   = NOW()
                WHERE (
                    {table}.station_name, {table}.bundesland,
                    {table}.tl_ii, {table}.tlmax, {table}.tl_mittel,
                    {table}.vvbft_ii, {table}.vv_mittel,
                    {table}.rfb_ii, {table}.rf_ii, {table}.rf_mittel,
                    {table}.rr_iii, {table}.sh, {table}.sh_manu, {table}.shneu_manu, {table}.p_mittel
                ) IS DISTINCT FROM (
                    EXCLUDED.station_name, EXCLUDED.bundesland,
                    EXCLUDED.tl_ii, EXCLUDED.tlmax, EXCLUDED.tl_mittel,
                    EXCLUDED.vvbft_ii, EXCLUDED.vv_mittel,
                    EXCLUDED.rfb_ii, EXCLUDED.rf_ii, EXCLUDED.rf_mittel,
                    EXCLUDED.rr_iii, EXCLUDED.sh, EXCLUDED.sh_manu, EXCLUDED.shneu_manu, EXCLUDED.p_mittel
                );
            """).format(table=table_ident)

            execute_values(cur, insert_sql, rows)
            print(f"{cur.rowcount} von {len(rows)} Messzeilen in {TABLE_NAME} eingefügt/aktualisiert.")

            cur.execute(sql.SQL("DELETE FROM {table} WHERE datum < %s;").format(table=table_ident), (min_tag,))
    finally:
        conn.close()


if __name__ == "__main__":
    sync_14_days_raw_data()
