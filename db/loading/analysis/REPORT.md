# LSTM readiness report: `training_db.klima_data_all`

Audited 2026-12-09 against the live Postgres 17 container, full table, no sampling.

## Verdict

Ready for sequence training with two exclusions and one feature decision.

| Check | Evidence | Verdict |
|---|---|---|
| Row grain unique | `UNIQUE(station_id, control_date)` | pass |
| Calendar dense | 216 stations x 9,101 days = 1,965,816 rows, no missing dates | pass |
| No duplicate keys | 1,965,816 rows = 1,965,816 distinct pairs | pass |
| Series long enough | 9,101 steps per station | pass |
| Sample supply | 1,955,952 windows at lookback 30 | pass |
| Target continuity | 73 stations have an outage > 30 d, 13 have no temperature at all | attention |
| Channels | temperature / precipitation / wind >= 86% non-null | pass |
| Sunshine | 94% null, empty before 2019 | attention |
| Stationarity | ADF rejects a unit root for 30/30 sampled stations | pass |
| Seasonality | 22.4 C amplitude, peak day 201, trough day 366 | document |
| Split | temporal: train <= 2023, val 2024..2025H1, test 2025H2..2026 | pass |
| Drift | KS(train, test) = 0.099; means 9.00 / 9.79 / 10.85 C | watch |
| Labels (wildfire) | 4.8% of station-days positive | imbalanced |

## Numbers that drive the design

- Station mean temperature spans -4.0 C to 12.1 C; within-station sd 6.9 to 8.8.
- Autocorrelation of temperature is 0.85 at 365 days, -0.78 at 183: the annual
  cycle dominates everything.
- Weekday effect is flat; there is no weekly seasonality.
- All rows were loaded on one day (2026-12-01), so ingestion time carries no
  information and cannot be used as a feature or a split key.
- 12.6% of temperature values are null overall; holes are mostly single days,
  with 13 completely empty stations and 73 long outages.

## Before training

1. Exclude the 13 stations with no temperature; censor rather than impute gaps
   longer than 30 days.
2. Features: temperature, precipitation, wind. Add station metadata
   (lat, lon, altitude) instead of encoding station id.
3. Scale per station using training years only.
4. Add sin/cos day-of-year, or the model cannot express the annual amplitude.
5. Build windows from unbroken runs only; no window may straddle an imputed gap.

## During training

- `shuffle=False` for the final fit; never mix splits.
- Overlapping windows inflate effective sample size ~30x; regularise accordingly.
- Always report skill against a seasonal-naive baseline, not raw error.
- Gradient clipping 1.0, warmup, and per-season evaluation.
- Test set is 1.8 C warmer than train: expect summer error to dominate.
- For wildfire labels use PR-AUC and class weights, not accuracy.

## Reproduce

```bash
./.venv/Scripts/python.exe analysis/lstm_readiness.py
./.venv/Scripts/python.exe analysis/lstm_deep_checks.py
./.venv/Scripts/python.exe analysis/build_report.py
```

Outputs land in `analysis/out/`: 12 charts, `facts.json`, `facts_deep.json`,
`dashboard.html`.
