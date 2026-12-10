# Abschlussprojekt: two-source ETL and LSTM readiness audit

Project root: `F:\OLga Only\!KursDE&KI-E2026\projects\Abschlussprojekt\new_09-12-2026`

Two deliverables live here:

1. The ETL pipeline (`etl/`, `tests/`): two GET-only APIs with no shared fields,
   merged into one Postgres dimension.
2. The readiness audit (`analysis/`): proof, with charts, that
   `training_db.klima_data_all` can be used for sequence training. Start with
   `analysis/REPORT.md`; the full dashboard is `analysis/out/dashboard.html`.

The ETL part is built in three layers, in this order:

| Layer | File | Contains |
|---|---|---|
| 1. Interfaces | `etl/interfaces.py` | `Extractor`, `Transformer`, `Loader` as runtime-checkable Protocols |
| 2. Abstract stages | `etl/base.py` | pagination + retry, schema assertion, dedupe, merge template, atomic upsert |
| 3. Implementations | `etl/sources.py`, `etl/transformers.py`, `etl/loaders.py` | `SourceAExtractor`, `SourceBExtractor`, `EntityMergeTransformer`, `InMemoryLoader`, `PostgresLoader` |

Wiring lives in `etl/pipeline.py`; the only clock read is in `etl/cli.py`.

## Run

```bash
py -3 -m venv .venv && ./.venv/Scripts/python.exe -m pip install -e ".[dev]"

./.venv/Scripts/python.exe -m pytest          # 13 tests
./.venv/Scripts/python.exe -m etl --demo      # full run twice, no DB needed

export DATABASE_URL="postgresql://user:pass@localhost:5432/analytics"
./.venv/Scripts/python.exe -m etl --date 2026-12-08 --since 2026-12-08T00:00:00+00:00
```

`--demo` runs the pipeline twice and prints both checksums. They must match.

## Database

The analysis scripts read the local container `postgres-db-wb`
(Postgres 17, database `training_db`, published on `localhost:5432`). The DSN
defaults to it and can be overridden:

```bash
export DSN="postgresql://postgres:<password>@localhost:5432/training_db"
```

Nothing is written to the database by the audit: every query is a `SELECT`.

## Analysis

Two audits, each with its own report and dashboard:

| Target | Report | Dashboard |
|---|---|---|
| `klima_data_all` (climate series) | `analysis/REPORT.md` | `analysis/out/dashboard.html` |
| `v_wildfires_mv06_full_14` (labelled sequences) | `analysis/REPORT_WILDFIRE.md` | `analysis/out/dashboard_wildfire.html` |

```bash
./.venv/Scripts/python.exe analysis/lstm_readiness.py        # coverage, ACF, splits  -> out/01..08
./.venv/Scripts/python.exe analysis/lstm_deep_checks.py      # gaps, drift, scorecard -> out/09..12
./.venv/Scripts/python.exe analysis/build_report.py          # out/dashboard.html
./.venv/Scripts/python.exe analysis/wildfire_audit.py        # labels, sentinels      -> out/13..19
./.venv/Scripts/python.exe analysis/build_wildfire_report.py # out/dashboard_wildfire.html
```

Results: `analysis/out/facts.json`, `facts_deep.json`, `facts_wildfire.json`.

## Synchronisation (`etl/sync/`)

Pulls both upstream feeds into `training_db`. Writes nothing unless `--apply`
is passed.

| Source | Endpoint | Lands in |
|---|---|---|
| Fire feed (GeoJSON) | `fire.boku.ac.at/firedb/webgis/GetWaldbrandData` | `wildfires`, then `wildfire_station_dates` (14 days before the fire) |
| Climate (Geosphere) | `dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d` | `klima_data_all` |

```bash
./.venv/Scripts/python.exe -m etl.sync --days 14            # plan only
./.venv/Scripts/python.exe -m etl.sync --days 14 --apply    # write
./.venv/Scripts/python.exe -m etl.sync --all-stations --days 30 --apply
```

Rules built in, not left to the caller:

- **Sentinels become NULL.** `-9999` in the fire feed and `-1` in the climate
  response are missing markers; the climate API returns `rr_iii = -1` exactly
  as the database had it, so the cleaning happens on ingest now.
- **Upsert only.** Fires key on `objid` (the feed only serves the current
  season, so history must never be deleted), windows on
  `(objid, before_date, station_id)`, climate on `(station_id, control_date)`.
- **Nearest station, with a limit.** A fire further than `--max-km` (default
  30) from any active station is rejected and reported, not silently attached.
- **The label is never a feature.** The 14-day window ends the day before
  `brand_date`.
- **Fail loudly.** A renamed field, a missing parameter or a length mismatch
  between timestamps and values raises instead of writing NULLs.

`python -m etl.sync` with no `--apply` prints the full plan, including how many
fires are new, how many windows and how many climate rows would be written.

## The three sources of truth

1. **Contract** — one row per human, key `entity_id`, computed deterministically
   from cluster membership (`etl/matching.py::entity_id`).
2. **Idempotency** — staging `COPY`, then one `INSERT ... ON CONFLICT` plus
   `DELETE ... WHERE NOT (entity_id = ANY(%s))`, inside one transaction.
   Rerunning a date rewrites identical values instead of appending.
3. **Reconciliation** — `BaseLoader.reconcile` compares source rows with rows
   present in the target and aborts the run on any mismatch.

## Entity resolution rules (`etl/matching.py`)

| Signal | Effect |
|---|---|
| Same normalised email | match (1.0) |
| Same normalised phone | match (0.95) |
| Name similarity >= 0.92 (accent-folded, sorted tokens) | 0.8 |
| Otherwise | 0.6 x name similarity + 0.3 x email-local similarity |
| Two *different* email domains | capped at 0.55, so it cannot pass the 0.72 threshold |

Threshold is `matching.THRESHOLD` and is injected into
`EntityMergeTransformer(threshold=...)`. Blocking keys (email domain, media
local part, last 9 phone digits, first/last name token) keep the comparison
count near linear; unions are computed with union-find so A~B and B~C close
into one entity.

## Checks that must stay green

- `test_rerunning_the_same_date_changes_nothing` — idempotency, proven by checksum
- `test_input_order_never_changes_the_result` — the matcher is deterministic
- `test_entity_gone_upstream_is_deleted` — no ghost rows accumulate
- `test_schema_drift_fails_before_anything_is_written` — vendor rename aborts early
- `test_silent_row_loss_is_caught_by_reconciliation` — the only detector of a dropped batch
- `test_the_run_date_is_a_parameter_not_the_clock` — backfills are reproducible

## Known limits, on purpose

- `entity_id` is derived from cluster membership, so a new match changes the id.
  Downstream foreign keys must tolerate that, or add a crosswalk table
  (`(source, source_id) -> entity_id`) with a sequence-backed surrogate.
- A full GET each run means the run time grows with the source, not with the
  change volume. Revisit if either API ever exposes an `updated_since` filter.
- Same-name different-person merges are only prevented by the domain veto.
  Calibrate the threshold against labelled pairs before trusting it.
