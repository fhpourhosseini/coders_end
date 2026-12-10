"""Entry point. The one place allowed to read the clock: it decides which run
date to request, then passes it down as data."""

from __future__ import annotations

import argparse
import json
import logging
import os
import uuid
from datetime import date, datetime
from pathlib import Path

from .contracts import RunContext
from .fakes import DEMO_SOURCE_A, DEMO_SOURCE_B, FakeExtractor
from .loaders import InMemoryLoader, PostgresLoader
from .pipeline import Pipeline
from .sources import SourceAExtractor, SourceBExtractor
from .transformers import EntityMergeTransformer


def build_demo() -> tuple[Pipeline, InMemoryLoader]:
    loader = InMemoryLoader()
    pipeline = Pipeline(
        {
            "source_a": FakeExtractor("source_a", DEMO_SOURCE_A),
            "source_b": FakeExtractor("source_b", DEMO_SOURCE_B),
        },
        EntityMergeTransformer(),
        loader,
    )
    return pipeline, loader


def build_production(dsn: str, raw_dir: Path) -> tuple[Pipeline, PostgresLoader]:
    loader = PostgresLoader(dsn)
    pipeline = Pipeline(
        {
            "source_a": SourceAExtractor(raw_dir=raw_dir),
            "source_b": SourceBExtractor(raw_dir=raw_dir),
        },
        EntityMergeTransformer(),
        loader,
    )
    return pipeline, loader


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Two-source customer ETL")
    parser.add_argument("--date", help="run date, YYYY-MM-DD (default: today)")
    parser.add_argument("--since", help="watermark override, ISO timestamp")
    parser.add_argument("--demo", action="store_true", help="run against fixed fixtures")
    parser.add_argument("--raw-dir", default="raw")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    run_date = date.fromisoformat(args.date) if args.date else date.today()
    since = datetime.fromisoformat(args.since) if args.since else None

    if args.demo:
        pipeline, loader = build_demo()
    else:
        dsn = os.environ.get("DATABASE_URL")
        if not dsn:
            parser.error("DATABASE_URL is not set (or use --demo)")
        pipeline, loader = build_production(dsn, Path(args.raw_dir))

    try:
        for attempt in (1, 2) if args.demo else (1,):
            ctx = RunContext(run_date=run_date, run_id=f"{run_date}-{uuid.uuid4().hex[:8]}")
            report = pipeline.run(ctx, since=since)
            print(json.dumps({"attempt": attempt, **report.as_dict()}, indent=2))
    finally:
        if isinstance(loader, PostgresLoader):
            loader.close()
    return 0
