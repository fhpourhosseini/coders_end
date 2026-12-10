"""Layer 3: the merge. Two GET-only sources with no shared field means the
join is an entity resolution problem, not a SQL join: normalise, block, score,
cluster, then pick one golden value per field deterministically.
"""

from __future__ import annotations

import logging
from typing import Any, Mapping

from . import matching
from .base import BaseTransformer
from .contracts import ContractViolation, Dataset, RunContext

log = logging.getLogger(__name__)

# Which source wins a field when both have a value. Explicit, so the golden
# record is reproducible and nothing depends on dict ordering.
SOURCE_RANK: Mapping[str, int] = {"source_a": 0, "source_b": 1}
FIELDS = ("name", "email", "phone")


class EntityMergeTransformer(BaseTransformer):
    output_name = "dim_customers"
    output_key = "entity_id"

    def __init__(self, threshold: float = matching.THRESHOLD) -> None:
        self.threshold = threshold

    def merge(
        self, sources: Mapping[str, list[dict[str, Any]]], ctx: RunContext
    ) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for name, rows in sources.items():
            for row in rows:
                records.append({**row, "source": name})

        groups = matching.cluster(records, self.threshold)
        merged = [self._golden(group) for group in groups]
        log.info(
            "merge: %s records -> %s entities (threshold=%s)",
            len(records),
            len(merged),
            self.threshold,
        )
        return merged

    def _golden(self, group: list[dict[str, Any]]) -> dict[str, Any]:
        members = sorted(
            group, key=lambda r: (SOURCE_RANK.get(r["source"], 99), str(r["id"]))
        )
        row: dict[str, Any] = {
            "entity_id": matching.entity_id(group),
            "members": ",".join(f"{r['source']}:{r['id']}" for r in members),
            "sources": ",".join(sorted({r["source"] for r in group})),
        }
        for field in FIELDS:
            candidates = [r[field] for r in members if r.get(field)]
            row[field] = candidates[0] if candidates else None
        row["updated_at"] = max(str(r.get("updated_at") or "") for r in members)
        return row

    def validate(self, dataset: Dataset, ctx: RunContext) -> None:
        keys = [row[dataset.key] for row in dataset.rows]
        if any(not key for key in keys):
            raise ContractViolation("merge produced an empty entity id")
        if len(set(keys)) != len(keys):
            raise ContractViolation("merge produced duplicate entity ids")
        orphans = [
            row["entity_id"] for row in dataset.rows if not (row["email"] or row["phone"])
        ]
        if orphans:
            log.warning(
                "%s: %s entities have neither email nor phone: %s",
                dataset.name,
                len(orphans),
                orphans[:5],
            )
