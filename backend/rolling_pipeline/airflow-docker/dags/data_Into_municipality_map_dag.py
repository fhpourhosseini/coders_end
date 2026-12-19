
from datetime import datetime, timezone
import os
import csv
from io import StringIO

from airflow.sdk import dag, task
import psycopg2
import requests


# GeoSphere Austria historical climate station metadata
META_URL = ("https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d/metadata/stations")



# Begriffe und Namen, die auf reine Berg-/Gletscher-/Pass-Stationen hinweisen
NON_MUNICIPALITY_KEYWORDS = (
    "gletscher",
    "gipfel",
    "hütte",
    "alm",
    "alpe",
    "kogel",
    "spitz",
    "horn",
    "höhe",
    "berg",
    "joch",
    "sattel",
    "pass",
    "tunnel",
    "sperre",
    "sonnblick",
    "patscherkofel",
    "schmittenhöhe",
    "feuerkogel",
    "schöckl",
    "jauerling",
    "semmering",
    "präbichl",
    "obertauern",
    "katschberg",
    "brenner",
    "hochobir",
    "valluga",
    "galzig",
    "idalpe",
    "kühtai",
    "nassfeld",
    "hochserfaus",
    "flattnitz",
)

# Ausnahmen: Echte Gemeinden, die ein Keyword wie '-berg' oder '-kirchen' enthalten
REAL_MUNICIPALITY_EXCEPTIONS = (
    "mönichkirchen",
    "leiser berge",
    "bregenz",
    "deutschlandsberg",
    "sulzberg",
    "bernstein",
    "kirchberg",
    "waizenkirchen",
    "neukirchen",
    "pabneukirchen",
    "weizenkirchen",
)


def classify_gemeinde(station_name: str) -> str:
    """Gibt 'Sonstiges' für Nicht-Gemeinden zurück, ansonsten den unveränderten Stationsnamen."""
    if not station_name:
        return "Sonstiges"

    name_clean = station_name.strip()
    name_lower = name_clean.lower()

    # Prüfen, ob es eine echte Gemeinde trotz Keyword ist
    if any(exc in name_lower for exc in REAL_MUNICIPALITY_EXCEPTIONS):
        return name_clean

    # Ausländische Stationen oder reine Berg-/Gletscher-/Pass-Stationen als Sonstiges einstufen
    if "passau" in name_lower or any(kw in name_lower for kw in NON_MUNICIPALITY_KEYWORDS):
        return "Sonstiges"

    # Ansonsten den exakten Namen inkl. aller Ortsteile/Zusätze unverändert übernehmen
    return name_clean


def get_db_connection():
    return psycopg2.connect(
        host=(
            os.environ.get("PIPELINE_DB_HOST")
            or os.environ.get("DB_HOST", "db-container")
        ),
        port=os.environ.get(
            "STREAMLIT_CONNECTIONS_POSTGRESQL_PORT", "5432"
        ),
        database=os.environ.get(
            "PIPELINE_DB_NAME", "application_pipeline"
        ),
        user=os.environ.get("POSTGRES_USER", "postgres"),
        password=os.environ["POSTGRES_PASSWORD"],
    )


def normalize_columns(row):
    """Normalize CSV column names."""
    return {
        key.strip().lower().replace(" ", "_"): value
        for key, value in row.items()
        if key is not None
    }


def get_value(row, *possible_names):
    """Find a field using alternative column names."""
    for name in possible_names:
        value = row.get(name)

        if value is not None and str(value).strip():
            return str(value).strip()

    return None


@dag(
    dag_id="data_Into_municipality_map_dag",
    description="Import all GeoSphere Austria climate stations into PostgreSQL",
    schedule=None,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    tags=["setup", "geosphere", "stations", "austria"],
)
def sync_stations_pipeline():

    @task
    def fetch_and_upsert_stations():

        # 1. Fetch station metadata
        response = requests.get(
            META_URL,
            timeout=60,
            headers={"Accept": "text/csv"},
        )

        response.raise_for_status()

        if not response.text.strip():
            raise ValueError("GeoSphere returned an empty response")

        print("HTTP Status:", response.status_code)
        print(
            "Content-Type:",
            response.headers.get("Content-Type"),
        )

        # 2. Parse CSV
        sample = response.text[:4096]
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")

        reader = csv.DictReader(
            StringIO(response.text),
            dialect=dialect,
        )

        print("GeoSphere CSV columns:", reader.fieldnames)

        if not reader.fieldnames:
            raise ValueError("No CSV columns found")

        stations = [
            normalize_columns(row)
            for row in reader
        ]

        print("Total stations retrieved:", len(stations))

        if not stations:
            raise ValueError("No stations returned by GeoSphere")

        print("First station:", stations[0])

        # 3. Prepare UPSERT
        upsert_sql = """
            INSERT INTO "station_municipality_map_tb" (
                station_id,
                station_name,
                bundesland,
                gemeinde,
                latitude,
                longitude
            )
            VALUES (%s, %s, %s, %s, %s, %s)

            ON CONFLICT (station_id)
            DO UPDATE SET
                station_name = EXCLUDED.station_name,
                bundesland = EXCLUDED.bundesland,
                gemeinde = EXCLUDED.gemeinde,
                latitude = EXCLUDED.latitude,
                longitude = EXCLUDED.longitude;
        """

        conn = get_db_connection()

        inserted = 0
        skipped = 0

        try:
            with conn.cursor() as cur:

                for s in stations:

                    station_id = get_value(
                        s, "station_id", "id"
                    )

                    station_name = get_value(
                        s, "stationsname", "station_name", "name"
                    )

                    bundesland = get_value(
                        s, "bundesland", "state"
                    ) or "Unbekannt"

                    # Nicht-Gemeinden -> "Sonstiges", sonst voller Stationsname
                    gemeinde = classify_gemeinde(station_name)

                    lat = get_value(
                        s, "breite_[°n]", "lat", "latitude"
                    )

                    lon = get_value(
                        s, "länge_[°e]", "lon", "longitude", "long"
                    )

                    if not all(
                        [station_id, station_name, lat, lon]
                    ):
                        skipped += 1
                        continue

                    # Coordinates must be numeric.
                    try:
                        latitude = float(lat)
                        longitude = float(lon)
                        station_id = int(station_id)
                    except (ValueError, TypeError):
                        skipped += 1
                        continue

                    if not (
                        -90 <= latitude <= 90
                        and -180 <= longitude <= 180
                    ):
                        skipped += 1
                        continue

                    cur.execute(
                        upsert_sql,
                        (
                            station_id,
                            station_name,
                            bundesland,
                            gemeinde,
                            latitude,
                            longitude,
                        ),
                    )

                    inserted += 1

            conn.commit()

            print(
                f"Successfully processed {inserted} stations."
            )
            print(f"Skipped stations: {skipped}")

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    fetch_and_upsert_stations()


sync_stations_pipeline()

