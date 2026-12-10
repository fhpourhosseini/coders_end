"""Tests for the sync layer. No network, no database: fixtures only."""

from __future__ import annotations

from datetime import date

import pytest

from etl.sync.climate import GeosphereExtractor, parse_day, unwrap
from etl.sync.fire import clean, feature_to_row
from etl.sync.geo import assign_stations, haversine_km, nearest_station, window_rows

FEATURE = {
    "type": "Feature",
    "geometry": {"type": "Point", "coordinates": [15.439, 46.969]},
    "properties": {
        "objid": 69281,
        "waldbrandid": 2026040602,
        "jahr": 2026,
        "monat": 4,
        "tag": 6,
        "bundesland": "STMK",
        "gemeinde_neu": "Premstätten",
        "brandart": 0,
        "brandflaeche": 3460,
        "brandflaeche_korr": 3460,
        "ursache1": 1,
        "feuerwehren": 2,
        "einsatzkraefte": -9999,
        "verifiziert": True,
        "schutzwald": 0,
    },
}


def test_sentinels_become_none() -> None:
    assert clean(-9999) is None
    assert clean(-999) is None
    assert clean(0) == 0
    assert clean(False) is False
    assert unwrap(-1) is None
    assert unwrap(0.0) == 0.0


def test_feature_maps_to_database_columns() -> None:
    row = feature_to_row(FEATURE, {"Premstätten": 42})
    assert row["objid"] == 69281
    assert row["brand_date"] == "2026-04-06"
    assert row["gemeinde_id"] == 42
    assert row["brandart_id"] == 0
    assert row["ursache_id"] == 1
    assert row["einsatzkraefte"] is None
    assert row["longitude"] == 15.439 and row["latitude"] == 46.969


def test_feature_outside_austria_is_rejected() -> None:
    broken = {**FEATURE, "geometry": {"type": "Point", "coordinates": [2.35, 48.85]}}
    with pytest.raises(Exception):
        feature_to_row(broken)


def test_unusable_date_is_rejected() -> None:
    broken = {**FEATURE, "properties": {**FEATURE["properties"], "monat": 13}}
    with pytest.raises(Exception):
        feature_to_row(broken)


def test_nearest_station_and_distance() -> None:
    stations = {1: (47.54594, 15.24069), 12: (48.011391, 16.235556)}
    station_id, km = nearest_station(46.969, 15.439, stations)
    assert station_id == 1
    assert 60 < km < 70  # 0.58 deg of latitude is about 64 km
    assert haversine_km(47.0, 15.0, 47.0, 15.0) == 0


def test_far_fires_are_rejected() -> None:
    stations = {1: (47.54594, 15.24069)}
    matched, rejected = assign_stations(
        [{**feature_to_row(FEATURE), "latitude": 46.0, "longitude": 9.0}], stations, max_km=30
    )
    assert matched == [] and len(rejected) == 1


def test_window_is_fourteen_days_ending_the_day_before_the_fire() -> None:
    fire = {"objid": 69281, "brand_date": "2026-04-06", "distance_km": 12.0}
    rows = window_rows(fire, 1)
    assert len(rows) == 14
    assert rows[0]["before_date"] == "2026-03-23"
    assert rows[-1]["before_date"] == "2026-04-05"
    assert all(row["objid"] == 69281 and row["station_id"] == 1 for row in rows)
    assert "2026-04-06" not in {row["before_date"] for row in rows}


def test_window_rows_are_stable_under_repeat() -> None:
    fire = {"objid": 1, "brand_date": "2026-04-06", "distance_km": 1.0}
    first = window_rows(fire, 7)
    second = window_rows(fire, 7)
    assert first == second


def test_geosphere_wide_to_long_with_sentinels() -> None:
    payload = {
        "timestamps": ["2026-04-01T00:00+00:00", "2026-04-02T00:00+00:00"],
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "station": 1,
                    "parameters": {
                        "tl_mittel": {"data": [4.4, -1]},
                        "rr_iii": {"data": [-1, 3.2]},
                    },
                },
            }
        ],
    }
    extractor = GeosphereExtractor([1], date(2026, 4, 1), date(2026, 4, 2),
                                   parameters=("tl_mittel", "rr_iii"))
    rows = extractor.rows_from_batch(payload, [1])
    assert len(rows) == 2
    assert rows[0]["tl_mittel"] == 4.4 and rows[0]["rr_iii"] is None
    assert rows[1]["tl_mittel"] is None and rows[1]["rr_iii"] == 3.2
    assert rows[0]["control_date"] == "2026-04-01"
    assert rows[0]["station_date"] == "1:2026-04-01"


def test_geosphere_missing_parameter_fails_loudly() -> None:
    payload = {
        "timestamps": ["2026-04-01T00:00+00:00"],
        "features": [{"type": "Feature", "properties": {"station": 1,
                                                        "parameters": {"tl_mittel": {"data": [1.0]}}}}],
    }
    extractor = GeosphereExtractor([1], date(2026, 4, 1), date(2026, 4, 1),
                                   parameters=("tl_mittel", "rr_iii"))
    with pytest.raises(Exception):
        extractor.rows_from_batch(payload, [1])


def test_timestamp_parsing_handles_offset() -> None:
    assert parse_day("2026-04-01T00:00+00:00") == date(2026, 4, 1)
