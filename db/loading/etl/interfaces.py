"""Layer 1: the interfaces.

Structural protocols, so every stage can be swapped and every stage can be
faked in a test without inheritance tricks. `runtime_checkable` lets us assert
conformance in CI: no implementation is allowed to drift from the interface.
"""

from __future__ import annotations

from datetime import datetime
from typing import Mapping, Protocol, runtime_checkable

from .contracts import Dataset, RunContext


@runtime_checkable
class Extractor(Protocol):
    """Pulls one source for one run date and returns raw-mapped, deduped rows."""

    source_name: str

    def extract(self, ctx: RunContext, since: datetime | None = None) -> Dataset: ...


@runtime_checkable
class Transformer(Protocol):
    """Takes named inputs and returns one dataset that satisfies its contract."""

    def transform(self, inputs: Mapping[str, Dataset], ctx: RunContext) -> Dataset: ...


@runtime_checkable
class Loader(Protocol):
    """Writes idempotently, proves what it wrote, and reconciles against source."""

    def load(self, dataset: Dataset, ctx: RunContext) -> int: ...

    def snapshot(self, ctx: RunContext) -> tuple[int, str]: ...

    def reconcile(self, dataset: Dataset, written: int, ctx: RunContext) -> None: ...
