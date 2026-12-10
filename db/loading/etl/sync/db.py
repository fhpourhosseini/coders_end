"""Writers for training_db. Every statement is an upsert on the natural key.

`dry_run=True` builds the same statements and counts the rows without touching
the database, so a plan can be inspected before anything changes.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Iterable, Mapping, Sequence

import psycopg

FIRE_COLUMNS = (
    "objid", "waldbrandid", "brand_date", "jahr", "monat", "tag", "gemeinde_id",
    "brandart_id", "ursache_id", "brandflaeche", "brandflaeche_korr", "feuerwehren",
    "einsatzkraefte", "quelle1", "verifiziert", "schutzwald", "longitude", "latitude",
)
WINDOW_COLUMNS = ("objid", "before_date", "station_id", "status", "api_request")
CLIMATE_COLUMNS = (
    "station_id", "control_date", "tl_ii", "tlmax", "tl_mittel", "vvbft_ii",
    "vv_mittel", "rf_ii", "rf_mittel", "rr_iii", "sh", "p_mittel",
)


class TrainingDbWriter:
    def __init__(self, dsn: str, *, dry_run: bool = True) -> None:
        self.dsn = dsn
        self.dry_run = dry_run
        self.connection = psycopg.connect(dsn)

    # ---- reads ----------------------------------------------------------
    def active_stations(self) -> dict[int, tuple[float, float]]:
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT station_id, lat, lon FROM klima_stations
                WHERE is_active AND lat IS NOT NULL AND lon IS NOT NULL
                """
            )
            return {int(sid): (float(lat), float(lon)) for sid, lat, lon in cur.fetchall()}

    def gemeinde_ids(self) -> dict[str, int]:
        with self.connection.cursor() as cur:
            cur.execute("SELECT gemeinde_id, name FROM gemeinde")
            return {name: int(gid) for gid, name in cur.fetchall()}

    def existing_fire_ids(self, objids: Sequence[int]) -> set[int]:
        if not objids:
            return set()
        with self.connection.cursor() as cur:
            cur.execute("SELECT objid FROM wildfires WHERE objid = ANY(%s)", (list(objids),))
            return {int(row[0]) for row in cur.fetchall()}

    # ---- writes ---------------------------------------------------------
    def _upsert(self, sql: str, rows: Sequence[Mapping[str, Any]], label: str) -> int:
        if not rows:
            return 0
        if self.dry_run:
            return len(rows)
        with self.connection.transaction():
            with self.connection.cursor() as cur:
                cur.executemany(sql, rows)
        return len(rows)

    def write_fires(self, rows: Sequence[Mapping[str, Any]]) -> int:
        columns = ", ".join(FIRE_COLUMNS)
        placeholders = ", ".join(f"%({c})s" for c in FIRE_COLUMNS)
        updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in FIRE_COLUMNS if c != "objid")
        sql = (
            f"INSERT INTO wildfires ({columns}) VALUES ({placeholders}) "
            f"ON CONFLICT (objid) DO UPDATE SET {updates}"
        )
        payload = [self._project(row, FIRE_COLUMNS) for row in rows]
        return self._upsert(sql, payload, "wildfires")

    def write_windows(self, rows: Sequence[Mapping[str, Any]]) -> int:
        columns = ", ".join(WINDOW_COLUMNS)
        placeholders = ", ".join(f"%({c})s" for c in WINDOW_COLUMNS)
        sql = (
            f"INSERT INTO wildfire_station_dates ({columns}) VALUES ({placeholders}) "
            f"ON CONFLICT (objid, before_date, station_id) DO NOTHING"
        )
        payload = [self._project(row, WINDOW_COLUMNS) for row in rows]
        return self._upsert(sql, payload, "wildfire_station_dates")

    def write_climate(self, rows: Sequence[Mapping[str, Any]]) -> int:
        if not rows:
            return 0
        columns = [c for c in CLIMATE_COLUMNS if any(c in row for row in rows)]
        names = ", ".join(columns)
        placeholders = ", ".join(f"%({c})s" for c in columns)
        updates = ", ".join(
            f"{c} = COALESCE(EXCLUDED.{c}, klima_data_all.{c})"
            for c in columns
            if c not in ("station_id", "control_date")
        )
        sql = (
            f"INSERT INTO klima_data_all ({names}) VALUES ({placeholders}) "
            f"ON CONFLICT (station_id, control_date) DO UPDATE SET {updates}"
        )
        payload = [self._project(row, columns) for row in rows]
        return self._upsert(sql, payload, "klima_data_all")

    @staticmethod
    def _project(row: Mapping[str, Any], columns: Iterable[str]) -> dict[str, Any]:
        return {c: row.get(c) for c in columns}

    # ---- lifecycle ------------------------------------------------------
    def close(self) -> None:
        self.connection.close()
