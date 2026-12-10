"""Layer 3: the two real sources. Each is ~15 lines, because the machinery
already lives in HttpPagedExtractor."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .base import HttpPagedExtractor, normalise_email, normalise_phone
from .contracts import RunContext


class SourceAExtractor(HttpPagedExtractor):
    """CRM: envelope is {"data": [...], "next_cursor": "..."}."""

    source_name = "source_a"
    base_url = "https://api.crm-a.example"
    path = "/v2/customers"
    expected_columns = ("id", "email", "name", "phone", "updated_at")

    def headers(self) -> dict[str, str]:
        return {"Authorization": "Bearer ${SOURCE_A_TOKEN}"}

    def build_params(
        self, cursor: str | None, since: datetime | None, ctx: RunContext
    ) -> dict[str, Any]:
        params = super().build_params(cursor, since, ctx)
        params["include"] = "contact_details"
        return params

    def map_record(self, raw: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
        return {
            "id": str(raw["id"]).strip(),
            "email": normalise_email(raw.get("email")),
            "name": (raw.get("name") or "").strip() or None,
            "phone": normalise_phone(raw.get("phone")),
            "updated_at": raw["updated_at"],
            "source": self.source_name,
        }


class SourceBExtractor(HttpPagedExtractor):
    """Billing: different envelope {"results": [...], "meta": {"next": ...}}
    and different field names. That is the entire reason this class exists."""

    source_name = "source_b"
    base_url = "https://api.billing-b.example"
    path = "/v1/contacts"
    expected_columns = ("contact_id", "mail", "full_name", "mobile", "modified")

    def headers(self) -> dict[str, str]:
        return {"X-Api-Key": "${SOURCE_B_TOKEN}"}

    def build_params(
        self, cursor: str | None, since: datetime | None, ctx: RunContext
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": self.page_size}
        if cursor:
            params["starting_after"] = cursor
        if since:
            params["modified_after"] = int(since.timestamp())
        return params

    def parse_page(
        self, payload: dict[str, Any]
    ) -> tuple[str | None, list[dict[str, Any]]]:
        meta = payload.get("meta") or {}
        return meta.get("next"), payload.get("results") or []

    def map_record(self, raw: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
        return {
            "id": str(raw["contact_id"]).strip(),
            "email": normalise_email(raw.get("mail")),
            "name": (raw.get("full_name") or "").strip() or None,
            "phone": normalise_phone(raw.get("mobile")),
            "updated_at": raw["modified"],
            "source": self.source_name,
        }
