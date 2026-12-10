"""Layer-2 and layer-3 tests: wiring, idempotency, drift, reconciliation.
These are the four checks that catch what unit tests cannot."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from etl.contracts import ContractViolation, Dataset, ReconciliationError, RunContext
from etl.fakes import DEMO_SOURCE_A, DEMO_SOURCE_B, FakeExtractor
from etl.interfaces import Extractor, Loader, Transformer
from etl.loaders import InMemoryLoader
from etl.pipeline import Pipeline
from etl.sources import SourceAExtractor, SourceBExtractor
from etl.transformers import EntityMergeTransformer

RUN_DATE = date(2026, 12, 8)


def build(loader: Loader | None = None, *, a=None, b=None) -> tuple[Pipeline, InMemoryLoader]:
    loader = loader or InMemoryLoader()
    pipeline = Pipeline(
        {
            "source_a": FakeExtractor("source_a", a or DEMO_SOURCE_A),
            "source_b": FakeExtractor("source_b", b or DEMO_SOURCE_B),
        },
        EntityMergeTransformer(),
        loader,
    )
    return pipeline, loader  # type: ignore[return-value]


def test_every_stage_satisfies_its_interface() -> None:
    assert isinstance(FakeExtractor("source_a", DEMO_SOURCE_A), Extractor)
    assert isinstance(SourceAExtractor(), Extractor)
    assert isinstance(SourceBExtractor(), Extractor)
    assert isinstance(EntityMergeTransformer(), Transformer)
    assert isinstance(InMemoryLoader(), Loader)


def test_two_sources_merge_into_one_entity_with_all_fields() -> None:
    pipeline, loader = build()
    report = pipeline.run(RunContext(RUN_DATE, "run-1"))

    assert report.merged == 4  # 3 in A + 3 in B, 2 pairs matched
    by_name = {row["name"]: row for row in loader.rows.values()}

    ada = by_name["Ada Lovelace"]
    assert ada["email"] == "ada@analytical.example"
    assert ada["phone"] == "+44 20 7946 0000"  # only source_b had it
    assert ada["sources"] == "source_a,source_b"

    # duplicate key inside source_a: the later record must win
    assert by_name["Grace Hopper"]["email"] == "grace.b@navy.example"


def test_rerunning_the_same_date_changes_nothing() -> None:
    pipeline, _ = build()
    first = pipeline.run(RunContext(RUN_DATE, "run-1")).snapshot
    second = pipeline.run(RunContext(RUN_DATE, "run-2")).snapshot
    assert first == second


def test_entity_gone_upstream_is_deleted() -> None:
    loader = InMemoryLoader()
    pipeline, _ = build(loader)
    pipeline.run(RunContext(RUN_DATE, "run-1"))
    assert len(loader.rows) == 4

    smaller, _ = build(loader, b=DEMO_SOURCE_B[:2])
    report = smaller.run(RunContext(RUN_DATE, "run-2"))
    assert report.snapshot[0] == 3
    assert "Katherine Johnson" not in {row["name"] for row in loader.rows.values()}


def test_schema_drift_fails_before_anything_is_written() -> None:
    drifted = FakeExtractor(
        "source_a",
        DEMO_SOURCE_A,
        expected_columns=("id", "name", "email", "phone", "updated_at"),
    )
    loader = InMemoryLoader()
    pipeline = Pipeline(
        {"source_a": drifted, "source_b": FakeExtractor("source_b", DEMO_SOURCE_B)},
        EntityMergeTransformer(),
        loader,
    )
    with pytest.raises(ContractViolation):
        pipeline.run(RunContext(RUN_DATE, "run-1"))
    assert loader.rows == {}


def test_silent_row_loss_is_caught_by_reconciliation() -> None:
    class LossyLoader(InMemoryLoader):
        def load(self, dataset: Dataset, ctx: RunContext) -> int:
            super().load(dataset, ctx)
            return len(dataset) - 1  # pretend one row never made it

    pipeline, _ = build(LossyLoader())
    with pytest.raises(ReconciliationError):
        pipeline.run(RunContext(RUN_DATE, "run-1"))


def test_the_run_date_is_a_parameter_not_the_clock() -> None:
    pipeline, _ = build()
    since = datetime.fromisoformat("2026-12-08T09:20:00+00:00")
    report = pipeline.run(RunContext(RUN_DATE, "run-backfill"), since=since)
    assert report.extracted == {"source_a": 2, "source_b": 3}
