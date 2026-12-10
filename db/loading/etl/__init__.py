"""Two GET-only sources, no shared field, one Postgres dimension.

Layer 1  etl/interfaces.py   structural Protocols: Extractor, Transformer, Loader
Layer 2  etl/base.py         abstract stages: pagination, schema assert, dedupe,
                             merge template, atomic upsert
Layer 3  etl/sources.py      SourceAExtractor, SourceBExtractor  (HTTP, 15 lines each)
         etl/transformers.py EntityMergeTransformer
         etl/loaders.py      InMemoryLoader (tests), PostgresLoader (prod)
"""

from .contracts import (
    ContractViolation,
    Dataset,
    PipelineError,
    ReconciliationError,
    RunContext,
)
from .loaders import InMemoryLoader, PostgresLoader
from .pipeline import Pipeline, RunReport
from .sources import SourceAExtractor, SourceBExtractor
from .transformers import EntityMergeTransformer

__all__ = [
    "ContractViolation",
    "Dataset",
    "EntityMergeTransformer",
    "InMemoryLoader",
    "Pipeline",
    "PipelineError",
    "PostgresLoader",
    "ReconciliationError",
    "RunContext",
    "RunReport",
    "SourceAExtractor",
    "SourceBExtractor",
]
