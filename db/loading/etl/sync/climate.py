"""Geosphere climate extractor (klima-v2-1d).

The API returns wide arrays: one feature per station, parameters keyed by name,
each with a `data` list aligned to a shared `timestamps` list. Missing values
arrive as -1, which is the sentinel that polluted the database; here it becomes
NULL before it can reach a table.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

import httpx

from ..contracts import ContractViolation, Dataset, PipelineError, RunContext

BASE = "https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d"

# API parameter -> column in klima_data_all. Same names, kept explicit so a
# rename upstream fails loudly instead of silently writing the wrong column.
PARAM_MAP: dict[str, str] = {
    "tl_ii": "tl_ii",
    "tlmax": "tlmax",
    "tl_mittel": "tl_mittel",
    "vvbft_ii": "vvbft_ii",
    "vv_mittel": "vv_mittel",
    "rf_ii": "rf_ii",
    "rf_mittel": "rf_mittel",
    "rr_iii": "rr_iii",
    "sh": "sh",
    "p_mittel": "p_mittel",
}

MISSING = {-1, -1.0}


def unwrap(value: Any) -> Any:
    """-1 is the vendor's missing marker, never a measurement."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)) and value in MISSING:
        return None
    return value


def parse_day(stamp: str) -> date:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).date()


class GeosphereExtractor:
    source_name = "geosphere_klima"

    def __init__(
        self,
        station_ids: Iterable[int],
        start: date,
        end: date,
        *,
        parameters: Iterable[str] = tuple(PARAM_MAP),
        batch_size: int = 25,
        client: httpx.Client | None = None,
        raw_dir: Path | str | None = None,
        timeout: float = 120.0,
    ) -> None:
        self.station_ids = sorted({int(s) for s in station_ids})
        self.start = start
        self.end = end
        self.parameters = [p for p in parameters if p in PARAM_MAP]
        unknown = set(parameters) - set(PARAM_MAP)
        if unknown:
            raise ValueError(f"unknown parameters: {sorted(unknown)}")
        self.batch_size = batch_size
        self._client = client
        self.raw_dir = Path(raw_dir) if raw_dir else None
        self.timeout = timeout

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                timeout=self.timeout, headers={"User-Agent": "abschlussprojekt-etl/0.1"}
            )
        return self._client

    def batches(self) -> Iterator[list[int]]:
        for start in range(0, len(self.station_ids), self.batch_size):
            yield self.station_ids[start : start + self.batch_size]

    def fetch_batch(self, station_ids: list[int]) -> dict[str, Any]:
        response = self.client.get(
            BASE,
            params={
                "parameters": ",".join(self.parameters),
                "start": self.start.isoformat(),
                "end": self.end.isoformat(),
                "station_ids": ",".join(str(s) for s in station_ids),
            },
        )
        if response.status_code >= 400:
            raise PipelineError(
                f"geosphere {response.status_code}: {response.text[:300]}"
            )
        payload = response.json()
        if "features" not in payload or "timestamps" not in payload:
            raise PipelineError("geosphere payload missing features/timestamps")
        return payload

    def rows_from_batch(
        self, payload: dict[str, Any], requested: list[int]
    ) -> list[dict[str, Any]]:
        stamps = [parse_day(s) for s in payload["timestamps"]]
        rows: list[dict[str, Any]] = []
        for feature in payload["features"]:
            props = feature.get("properties") or {}
            station = props.get("station")
            if station is None:
                raise ContractViolation("geosphere feature without station id")
            if station not in requested:
                continue
            params = props.get("parameters") or {}
            missing = [p for p in self.parameters if p not in params]
            if missing:
                raise ContractViolation(
                    f"station {station}: parameters missing from response {missing}"
                )
            series = {p: params[p]["data"] for p in self.parameters}
            for p, values in series.items():
                if len(values) != len(stamps):
                    raise ContractViolation(
                        f"station {station}: {p} has {len(values)} values for {len(stamps)} days"
                    )
            for index, day in enumerate(stamps):
                row: dict[str, Any] = {"station_id": int(station), "control_date": day.isoformat()}
                for p in self.parameters:
                    row[PARAM_MAP[p]] = unwrap(series[p][index])
                row["station_date"] = f"{station}:{day.isoformat()}"
                rows.append(row)
        return rows

    def extract(self, ctx: RunContext, since=None) -> Dataset:
        rows: list[dict[str, Any]] = []
        for batch in self.batches():
            payload = self.fetch_batch(batch)
            if self.raw_dir:
                target = (
                    self.raw_dir
                    / self.source_name
                    / f"{ctx.run_date.isoformat()}__{ctx.run_id}__{batch[0]}.json"
                )
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps(payload), encoding="utf-8")
            rows.extend(self.rows_from_batch(payload, batch))
        return Dataset(name="klima_data_all", rows=rows, key="station_date")
