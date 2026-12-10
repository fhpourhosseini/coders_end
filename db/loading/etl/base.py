"""Layer 2: abstract stages. Shared machinery lives here exactly once."""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Mapping

import httpx

from .contracts import (
    ContractViolation,
    Dataset,
    PipelineError,
    ReconciliationError,
    RunContext,
)

log = logging.getLogger(__name__)


def normalise_email(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip().lower()
    return cleaned or None


def normalise_phone(value: str | None) -> str | None:
    if not value:
        return None
    digits = "".join(ch for ch in value if ch.isdigit() or ch == "+")
    return digits or None


class BaseExtractor(ABC):
    """Pagination, schema assertion, dedupe and raw landing, written once.

    A subclass supplies two things only: how to walk the pages, and how to map
    one vendor record into the contract.
    """

    source_name: str = "unknown"
    expected_columns: tuple[str, ...] = ("id",)

    def __init__(self, *, raw_dir: Path | str | None = None) -> None:
        self.raw_dir = Path(raw_dir) if raw_dir else None

    # ---- the two seams every source implements -------------------------
    @abstractmethod
    def iter_pages(
        self, ctx: RunContext, since: datetime | None
    ) -> Iterator[tuple[str | None, list[dict[str, Any]]]]: ...

    @abstractmethod
    def map_record(self, raw: dict[str, Any], ctx: RunContext) -> dict[str, Any]: ...

    # ---- the template ---------------------------------------------------
    def extract(self, ctx: RunContext, since: datetime | None = None) -> Dataset:
        raw_pages: list[dict[str, Any]] = []
        rows: list[dict[str, Any]] = []
        for cursor, page in self.iter_pages(ctx, since):
            self.assert_schema(page)
            raw_pages.append({"cursor": cursor, "page": page})
            rows.extend(self.map_record(record, ctx) for record in page)
        # Raw lands only after a complete read, so a half-read key set never
        # looks like a legitimate empty day.
        self.land_raw(ctx, raw_pages)
        return Dataset(name=self.source_name, rows=self.dedupe(rows), key="id")

    def assert_schema(self, page: list[dict[str, Any]]) -> None:
        missing = set(self.expected_columns) - set(page[0]) if page else set()
        if missing:
            raise ContractViolation(
                f"{self.source_name}: missing columns {sorted(missing)} "
                f"(vendor schema drift) columns={sorted(self.expected_columns)}"
            )
        for record in page:
            key = record.get(self.expected_columns[0])
            if key in (None, ""):
                raise ContractViolation(
                    f"{self.source_name}: null/empty primary key in record {record!r}"
                )

    @staticmethod
    def dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        for row in rows:
            key = str(row["id"])
            current = latest.get(key)
            if current is None or str(row.get("updated_at") or "") >= str(
                current.get("updated_at") or ""
            ):
                latest[key] = row
        return list(latest.values())

    def land_raw(self, ctx: RunContext, raw_pages: list[dict[str, Any]]) -> None:
        if not self.raw_dir:
            return
        path = (
            self.raw_dir
            / self.source_name
            / f"{ctx.run_date.isoformat()}__{ctx.run_id}.jsonl"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            for page in raw_pages:
                handle.write(json.dumps(page, default=str) + "\n")


class HttpPagedExtractor(BaseExtractor):
    """Cursor pagination, Retry-After and backoff: identical for every HTTP source."""

    base_url: str = ""
    path: str = ""
    page_size: int = 100
    timeout: float = 20.0
    max_retries: int = 5

    def __init__(self, *, client: httpx.Client | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._client = client

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                base_url=self.base_url, timeout=self.timeout, headers=self.headers()
            )
        return self._client

    def headers(self) -> dict[str, str]:
        return {}

    def build_params(
        self, cursor: str | None, since: datetime | None, ctx: RunContext
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"page_size": self.page_size}
        if cursor:
            params["cursor"] = cursor
        if since:
            params["updated_since"] = since.isoformat()
        return params

    def parse_page(
        self, payload: dict[str, Any]
    ) -> tuple[str | None, list[dict[str, Any]]]:
        return payload.get("next_cursor"), payload.get("data") or []

    def iter_pages(
        self, ctx: RunContext, since: datetime | None
    ) -> Iterator[tuple[str | None, list[dict[str, Any]]]]:
        cursor: str | None = None
        params = self.build_params(cursor, since, ctx)
        while True:
            payload = self.get_json(self.path, params)
            next_cursor, records = self.parse_page(payload)
            yield cursor, records
            if not next_cursor:
                return
            cursor = next_cursor
            params = self.build_params(cursor, since, ctx)

    def get_json(self, path: str, params: Mapping[str, Any]) -> dict[str, Any]:
        delay = 1.0
        for attempt in range(1, self.max_retries + 1):
            response = self.client.get(path, params=dict(params))
            if response.status_code == 429 or response.status_code >= 500:
                wait = float(response.headers.get("Retry-After", delay))
                log.warning(
                    "%s: HTTP %s on attempt %s, sleeping %.1fs",
                    self.source_name,
                    response.status_code,
                    attempt,
                    wait,
                )
                time.sleep(min(wait, 30.0))
                delay = min(delay * 2, 30.0)
                continue
            response.raise_for_status()
            return response.json()
        raise PipelineError(
            f"{self.source_name}: gave up after {self.max_retries} attempts"
        )


class BaseTransformer(ABC):
    """dedupe -> merge -> validate. Order matters: a merge of two dirty sides
    raises or silently picks a row, so dedupe first, always."""

    output_name: str = "merged"
    output_key: str = "id"

    def transform(
        self, inputs: Mapping[str, Dataset], ctx: RunContext
    ) -> Dataset:
        prepared = {name: self.dedupe(ds.rows) for name, ds in inputs.items()}
        rows = self.merge(prepared, ctx)
        dataset = Dataset(name=self.output_name, rows=rows, key=self.output_key)
        self.validate(dataset, ctx)
        return dataset

    @staticmethod
    def dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        for row in rows:
            key = str(row["id"])
            current = latest.get(key)
            if current is None or str(row.get("updated_at") or "") >= str(
                current.get("updated_at") or ""
            ):
                latest[key] = row
        return list(latest.values())

    @abstractmethod
    def merge(
        self, sources: Mapping[str, list[dict[str, Any]]], ctx: RunContext
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def validate(self, dataset: Dataset, ctx: RunContext) -> None: ...


class BaseLoader(ABC):
    """Write must be idempotent; reconcile must compare like with like."""

    def reconcile(self, dataset: Dataset, written: int, ctx: RunContext) -> None:
        expected = len(dataset)
        if written != expected:
            raise ReconciliationError(
                f"{dataset.name}: source rows={expected} target rows={written}"
            )

    @abstractmethod
    def load(self, dataset: Dataset, ctx: RunContext) -> int: ...

    @abstractmethod
    def snapshot(self, ctx: RunContext) -> tuple[int, str]: ...
