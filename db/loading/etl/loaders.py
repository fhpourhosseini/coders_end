"""Layer 3: writers. Same contract, two implementations: one for tests and a
demo run, one for Postgres. Both must be idempotent for the same run date."""

from __future__ import annotations

from typing import Any, Sequence

import psycopg

from .base import BaseLoader
from .contracts import Dataset, RunContext


class InMemoryLoader(BaseLoader):
    """Upsert into a dict, with the same semantics as the SQL below."""

    def __init__(self, table: str = "dim_customers") -> None:
        self.table = table
        self.rows: dict[str, dict[str, Any]] = {}

    def load(self, dataset: Dataset, ctx: RunContext) -> int:
        for row in dataset.rows:
            key = str(row[dataset.key])
            current = self.rows.get(key)
            if current is not None and str(current.get("updated_at") or "") > str(
                row.get("updated_at") or ""
            ):
                continue
            self.rows[key] = dict(row)
        # Snapshot semantics: an entity that no longer exists upstream is gone
        # here too, so the target never accumulates ghosts.
        current_keys = {str(r[dataset.key]) for r in dataset.rows}
        for stale in [k for k in self.rows if k not in current_keys]:
            del self.rows[stale]
        return len(current_keys & set(self.rows))

    def snapshot(self, ctx: RunContext) -> tuple[int, str]:
        snapshot = Dataset(
            name="snapshot", rows=list(self.rows.values()), key="entity_id"
        )
        return len(snapshot), snapshot.checksum()


class PostgresLoader(BaseLoader):
    """COPY into a stage table, then one upsert inside one transaction.

    Rerunning the same run date rewrites identical values instead of appending
    a second copy, which is what makes retries safe.
    """

    def __init__(
        self,
        dsn: str,
        *,
        table: str = "public.dim_customers",
        stage: str = "stg.customers_load",
        columns: Sequence[str] = (
            "entity_id",
            "name",
            "email",
            "phone",
            "sources",
            "members",
            "updated_at",
        ),
        key: str = "entity_id",
        updated_at: str = "updated_at",
    ) -> None:
        self.dsn = dsn
        self.table = table
        self.stage = stage
        self.columns = tuple(columns)
        self.key = key
        self.updated_at = updated_at
        self.connection = psycopg.connect(dsn)

    # ---- schema ---------------------------------------------------------
    def ensure_schema(self, cur: psycopg.Cursor) -> None:
        stage_cols = ", ".join(f"{c} text" for c in self.columns)
        cur.execute("CREATE SCHEMA IF NOT EXISTS stg")
        cur.execute(f"CREATE TABLE IF NOT EXISTS {self.stage} ({stage_cols})")

        dim_cols = ", ".join(
            f"{c} text"
            for c in self.columns
            if c not in (self.key, self.updated_at)
        )
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {self.table} (
              {self.key} text PRIMARY KEY,
              {dim_cols},
              {self.updated_at} timestamptz NOT NULL,
              run_id text NOT NULL,
              ingested_at timestamptz NOT NULL DEFAULT now()
            )
            """
        )

    def _upsert_sql(self) -> str:
        selected = ", ".join(
            f"{c}::{('timestamptz' if c == self.updated_at else 'text')}"
            for c in self.columns
        )
        assignments = ", ".join(
            f"{c} = EXCLUDED.{c}" for c in self.columns if c != self.key
        )
        return f"""
            INSERT INTO {self.table} AS target ({", ".join(self.columns)}, run_id)
            SELECT DISTINCT ON ({self.key}) {selected}, %s
            FROM {self.stage}
            ORDER BY {self.key}, {self.updated_at}::timestamptz DESC
            ON CONFLICT ({self.key}) DO UPDATE
              SET {assignments}
            WHERE EXCLUDED.{self.updated_at} >= target.{self.updated_at}
        """

    # ---- contract -------------------------------------------------------
    def load(self, dataset: Dataset, ctx: RunContext) -> int:
        with self.connection.transaction():
            with self.connection.cursor() as cur:
                self.ensure_schema(cur)
                cur.execute(f"TRUNCATE {self.stage}")
                with cur.copy(
                    f"COPY {self.stage} ({', '.join(self.columns)}) FROM STDIN"
                ) as copy:
                    for row in dataset.rows:
                        copy.write_row(
                            [None if row.get(c) is None else str(row.get(c)) for c in self.columns]
                        )
                cur.execute(self._upsert_sql(), (ctx.run_id,))
                keys = [str(row[dataset.key]) for row in dataset.rows]
                # Snapshot semantics: entities that disappeared upstream are
                # removed in the same transaction, so the table never drifts.
                cur.execute(
                    f"DELETE FROM {self.table} WHERE NOT ({self.key} = ANY(%s))",
                    (keys,),
                )
        return len(set(keys))

    def snapshot(self, ctx: RunContext) -> tuple[int, str]:
        with self.connection.cursor() as cur:
            cur.execute(f"SELECT {', '.join(self.columns)} FROM {self.table}")
            rows = [dict(zip(self.columns, record)) for record in cur.fetchall()]
        snapshot = Dataset(name="snapshot", rows=rows, key=self.key)
        return len(snapshot), snapshot.checksum()

    def close(self) -> None:
        self.connection.close()
