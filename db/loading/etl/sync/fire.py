"""Fire feed: GET GeoJSON of current-season wildfires.

The endpoint ignores query parameters and only serves the current year, so this
extractor is upsert-only. History is never deleted: an empty feed is an empty
day, not a reason to truncate the table.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from ..contracts import ContractViolation, Dataset, PipelineError, RunContext

FIRE_URL = "https://fire.boku.ac.at/firedb/webgis/GetWaldbrandData"
SENTINELS = {-9999, -999, -99, -9}


def clean(value: Any, sentinels: set[int] = SENTINELS) -> Any:
    """Vendor sentinels are missing data, not measurements."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)) and value in sentinels:
        return None
    return value


def feature_to_row(feature: dict[str, Any], gemeinde_ids: dict[str, int] | None = None):
    props = feature["properties"]
    coordinates = (feature.get("geometry") or {}).get("coordinates") or [None, None]
    lon, lat = (coordinates + [None, None])[:2]

    try:
        brand_date = date(int(props["jahr"]), int(props["monat"]), int(props["tag"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise ContractViolation(f"objid {props.get('objid')}: unusable date ({exc})") from exc

    if lat is None or lon is None or not (46.0 <= lat <= 49.1 and 9.4 <= lon <= 17.2):
        raise ContractViolation(
            f"objid {props.get('objid')}: coordinates outside Austria ({lat}, {lon})"
        )

    gemeinde_name = (props.get("gemeinde_neu") or "").strip()
    return {
        "objid": int(props["objid"]),
        "waldbrandid": clean(props.get("waldbrandid")),
        "brand_date": brand_date.isoformat(),
        "jahr": int(props["jahr"]),
        "monat": int(props["monat"]),
        "tag": int(props["tag"]),
        "gemeinde_id": (gemeinde_ids or {}).get(gemeinde_name),
        "brandart_id": clean(props.get("brandart")),
        "ursache_id": clean(props.get("ursache1")),
        "brandflaeche": clean(props.get("brandflaeche")),
        "brandflaeche_korr": clean(props.get("brandflaeche_korr")),
        "feuerwehren": clean(props.get("feuerwehren")),
        "einsatzkraefte": clean(props.get("einsatzkraefte")),
        "quelle1": props.get("quelle1"),
        "verifiziert": props.get("verifiziert"),
        "schutzwald": clean(props.get("schutzwald")),
        "longitude": float(lon),
        "latitude": float(lat),
    }


class FireFeedExtractor:
    source_name = "fire_feed"

    def __init__(
        self,
        url: str = FIRE_URL,
        *,
        client: httpx.Client | None = None,
        raw_dir: Path | str | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.url = url
        self._client = client
        self.raw_dir = Path(raw_dir) if raw_dir else None
        self.timeout = timeout
        self.last_rejected: list[str] = []

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                timeout=self.timeout, headers={"User-Agent": "abschlussprojekt-etl/0.1"}
            )
        return self._client

    def fetch(self) -> dict[str, Any]:
        response = self.client.get(self.url)
        response.raise_for_status()
        payload = response.json()
        if payload.get("type") != "FeatureCollection":
            raise PipelineError(f"fire feed returned {payload.get('type')!r}, expected GeoJSON")
        return payload

    def land_raw(self, ctx: RunContext, payload: dict[str, Any]) -> None:
        if not self.raw_dir:
            return
        target = self.raw_dir / self.source_name / f"{ctx.run_date.isoformat()}__{ctx.run_id}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def extract(
        self, ctx: RunContext, since=None, *, gemeinde_ids: dict[str, int] | None = None
    ) -> Dataset:
        payload = self.fetch()
        self.land_raw(ctx, payload)

        rows, rejected = [], []
        for feature in payload.get("features", []):
            try:
                rows.append(feature_to_row(feature, gemeinde_ids))
            except ContractViolation as exc:
                rejected.append(str(exc))
        self.last_rejected = rejected

        # Key on objid: a fire is one row, whatever the season.
        unique = {row["objid"]: row for row in rows}
        return Dataset(name="wildfires", rows=list(unique.values()), key="objid")
