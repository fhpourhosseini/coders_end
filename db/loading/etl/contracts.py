"""The shapes passed between stages. No logic, only contracts."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from typing import Any


class PipelineError(RuntimeError):
    """Any failure that must abort the run rather than write partial data."""


class ContractViolation(PipelineError):
    """Input does not match the declared contract. Fail before the transform."""


class ReconciliationError(PipelineError):
    """Source and target disagree after load."""


@dataclass(frozen=True, slots=True)
class RunContext:
    """The run date is a parameter. Nothing downstream reads the clock."""

    run_date: date
    run_id: str


@dataclass(slots=True)
class Dataset:
    """Rows plus their declared key. Checksummed, so reruns are provable."""

    name: str
    rows: list[dict[str, Any]]
    key: str = "id"

    def __len__(self) -> int:
        return len(self.rows)

    def checksum(self) -> str:
        digest = hashlib.sha256()
        for row in sorted(self.rows, key=lambda r: str(r.get(self.key))):
            digest.update(json.dumps(row, sort_keys=True, default=str).encode("utf-8"))
            digest.update(b"\n")
        return digest.hexdigest()

    def snapshot(self) -> tuple[int, str]:
        return len(self.rows), self.checksum()
