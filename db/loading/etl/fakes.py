"""Test doubles. Also power `python -m etl --demo`, so a full run is
demonstrable without credentials or a database."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterator

from .base import BaseExtractor
from .contracts import RunContext


class FakeExtractor(BaseExtractor):
    """Yields fixed records, filtered by `since`, in one page."""

    def __init__(
        self,
        source_name: str,
        rows: list[dict[str, Any]],
        expected_columns: tuple[str, ...] | None = None,
        page_size: int = 2,
    ) -> None:
        super().__init__()
        self.source_name = source_name
        self.rows = rows
        self.expected_columns = expected_columns or tuple(rows[0].keys())
        self.page_size = page_size

    def iter_pages(
        self, ctx: RunContext, since: datetime | None
    ) -> Iterator[tuple[str | None, list[dict[str, Any]]]]:
        rows = self.rows
        if since is not None:
            rows = [
                r for r in rows if str(r.get("updated_at") or "") >= since.isoformat()
            ]
        for start in range(0, len(rows), self.page_size):
            yield str(start), rows[start : start + self.page_size]

    def map_record(self, raw: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
        return {**raw, "source": self.source_name}


DEMO_SOURCE_A = [
    {
        "id": "c-1",
        "name": "Ada Lovelace",
        "email": "ada@analytical.example",
        "updated_at": "2026-12-08T09:00:00+00:00",
    },
    {
        "id": "c-2",
        "name": "Grace Hopper",
        "email": "grace@navy.example",
        "updated_at": "2026-12-08T09:05:00+00:00",
    },
    {  # duplicate key inside one source: the later record must win
        "id": "c-2",
        "name": "Grace Hopper",
        "email": "grace.b@navy.example",
        "updated_at": "2026-12-08T10:00:00+00:00",
    },
    {
        "id": "c-3",
        "name": "Alan Turing",
        "email": "alan@bletchley.example",
        "updated_at": "2026-12-08T09:30:00+00:00",
    },
]

DEMO_SOURCE_B = [
    {  # same human as c-1: different casing, double space, no email
        "id": "x-9",
        "name": "ada   LOVELACE",
        "phone": "+44 20 7946 0000",
        "updated_at": "2026-12-08T11:00:00+00:00",
    },
    {
        "id": "x-8",
        "name": "Grace Hopper",
        "phone": "+1 202 555 0143",
        "updated_at": "2026-12-08T11:05:00+00:00",
    },
    {  # exists in billing only
        "id": "x-7",
        "name": "Katherine Johnson",
        "phone": "+1 202 555 0199",
        "updated_at": "2026-12-08T11:10:00+00:00",
    },
]
