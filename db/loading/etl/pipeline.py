"""Wiring. The pipeline knows interfaces only, so swapping Postgres for a test
double changes one argument, not the code."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Mapping

from .contracts import RunContext
from .interfaces import Extractor, Loader, Transformer

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RunReport:
    run_id: str
    run_date: date
    extracted: dict[str, int]
    merged: int
    written: int
    snapshot: tuple[int, str]

    def as_dict(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "run_date": self.run_date.isoformat(),
            "extracted": self.extracted,
            "merged": self.merged,
            "written": self.written,
            "rows_in_target": self.snapshot[0],
            "checksum": self.snapshot[1][:12],
        }


class Pipeline:
    def __init__(
        self,
        extractors: Mapping[str, Extractor],
        transformer: Transformer,
        loader: Loader,
    ) -> None:
        if not extractors:
            raise ValueError("pipeline needs at least one extractor")
        self.extractors = dict(extractors)
        self.transformer = transformer
        self.loader = loader

    def run(self, ctx: RunContext, since: datetime | None = None) -> RunReport:
        log.info("run=%s date=%s start", ctx.run_id, ctx.run_date)

        inputs = {}
        for name, extractor in self.extractors.items():
            dataset = extractor.extract(ctx, since=since)
            inputs[name] = dataset
            log.info(
                "run=%s source=%s rows=%s", ctx.run_id, name, len(dataset)
            )

        merged = self.transformer.transform(inputs, ctx)
        log.info("run=%s merged=%s", ctx.run_id, len(merged))

        written = self.loader.load(merged, ctx)
        self.loader.reconcile(merged, written, ctx)
        snapshot = self.loader.snapshot(ctx)
        log.info("run=%s written=%s target_rows=%s", ctx.run_id, written, snapshot[0])

        return RunReport(
            run_id=ctx.run_id,
            run_date=ctx.run_date,
            extracted={name: len(ds) for name, ds in inputs.items()},
            merged=len(merged),
            written=written,
            snapshot=snapshot,
        )
