"""Fire to station matching and the 14-day window the ML view consumes."""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Iterable, Mapping

EARTH_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(a))


def nearest_station(
    lat: float, lon: float, stations: Mapping[int, tuple[float, float]]
) -> tuple[int, float]:
    """Stations as {station_id: (lat, lon)}. Returns (station_id, distance_km)."""
    if not stations:
        raise ValueError("no stations to match against")
    best_id, best_km = -1, float("inf")
    for station_id, (station_lat, station_lon) in stations.items():
        distance = haversine_km(lat, lon, station_lat, station_lon)
        if distance < best_km:
            best_id, best_km = station_id, distance
    return best_id, best_km


def window_rows(
    fire: Mapping[str, Any], station_id: int, *, days: int = 14, max_km: float = 30.0
) -> list[dict[str, object]]:
    """The `days` dates before the fire, one row each, for wildfire_station_dates.

    The fire day itself is excluded: that is the label, not a feature.
    """
    distance = fire.get("distance_km")
    if distance is not None and float(distance) > max_km:
        return []
    brand_date = date.fromisoformat(str(fire["brand_date"]))
    return [
        {
            "objid": int(fire["objid"]),
            "station_id": int(station_id),
            "before_date": (brand_date - timedelta(days=offset)).isoformat(),
            "status": "synced",
            "api_request": None,
        }
        for offset in range(days, 0, -1)
    ]


def assign_stations(
    fires: Iterable[Mapping[str, Any]],
    stations: Mapping[int, tuple[float, float]],
    *,
    max_km: float = 30.0,
) -> tuple[list[dict[str, object]], list[str]]:
    """Attach the nearest station to each fire; reject the ones too far away."""
    matched, rejected = [], []
    for fire in fires:
        station_id, distance = nearest_station(
            float(fire["latitude"]), float(fire["longitude"]), stations
        )
        if distance > max_km:
            rejected.append(
                f"objid {fire['objid']}: nearest station {station_id} is {distance:.1f} km away"
            )
            continue
        matched.append({**fire, "station_id": station_id, "distance_km": round(distance, 2)})
    return matched, rejected
