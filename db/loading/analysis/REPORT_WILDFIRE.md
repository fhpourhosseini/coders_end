# LSTM readiness report: `v_wildfires_mv06_full_14`

Audited 2026-12-09 against the live view and the four tables behind it
(`wildfires`, `wildfire_station_dates`, `nowildfire_station_dates`,
`v_nowildfire_intervals`).

## Verdict

The sequence shape is sound; the labels and the features are not. Do not train
on this view as it stands.

## Scorecard

| Check | Evidence | Verdict |
|---|---|---|
| Grain unique | 1,415,568 distinct `(serie_id, num)` | pass |
| Fixed sequence length | 101,112 series x 14 rows | pass |
| Consecutive days | 6,675 of 6,675 fire series span 14 consecutive dates | pass |
| Window ends before the fire | 0 series include the fire day | pass |
| No NULLs | not-null views applied at build time | pass |
| Class balance | 4,049 positive (4.0%), 24:1 | attention |
| Label contradiction | 77,893 station-days in both classes (99.6% of fire days) | attention |
| Season confounded | controls uniform, fires in Mar-Jul | attention |
| Coverage | 4,049 of 6,675 fires survive the join (39% lost) | attention |
| Time recoverable | view keeps `num` and `y_r`, not the date | attention |
| Sentinels | `rr_iii = -1` on 72% of fire rows, 63% of controls | attention |

## The five problems, in order of severity

1. **Labels contradict each other, and the windows are cut far too densely.**
   Measured at the source tables: 77,893 of 78,243 distinct fire station-days
   also sit in `nowildfire_station_dates`, and 46,294 of 46,565 positive
   station-days that survive into the view do too (99.4%). Measured inside the
   view, window by window (which is what the model actually sees):
   392 of 4,049 positives (9.7%) are byte-identical to a control window,
   1,181 (29%) share 13 of 14 days with one, and 3,642 (90%) share at least
   10 of 14. The view hides the evidence because it keeps neither station nor
   date; `serie_id` has to be joined back (`wildfires.objid` for positives,
   `control_date_station_pairs_2.id + 1,100,000` for controls).
2. **Sentinels passed as measurements.** `rr_iii = -1` means "no measurement",
   and it is on 63% of control rows against 72% of fire rows, so the sentinel
   itself is predictive. `sh_combined = -1` on 88% and 95%. Convert to NULL,
   then drop or impute, and keep missingness out of the feature set.
3. **Season is almost a label.** Controls are spread evenly across months
   (~8.3% each); fires peak in April (18%), July (17%) and March (16%). A model
   fed month or day-of-year will score well without learning any fire weather.
   Sample controls stratified by station, year and month.
4. **Selection on missing data.** The join to `v_klima_data_all_not_null`
   removes 2,626 of 6,675 fires and 75,686 of 172,749 controls. The remaining
   positives are whichever fires happened where the sensor grid is dense,
   which biases the recall you will measure.
5. **Time was dropped.** `num` is a row index and `y_r` is a year. Without the
   window end date you cannot build a temporal split or detect leakage, and
   adjacent windows (same station, one day apart) share 13 of 14 steps.

## What is genuinely good

- One row per series step, no duplicates.
- Every series exactly 14 consecutive days; the fire day itself is never
  inside the window, so there is no direct target leakage.
- Positives and negatives use the same climate columns, so shapes line up.
- Altitude is present (`st_alt`, 117 to 3,109 m) and gives the model at least
  one static regional signal.

## Fix order

1. Rebuild negatives: exclude every station-day within plus or minus 14 days
   of any fire station-day, then re-check the overlap equals zero.
2. Convert `-1` sentinels to NULL; drop `rr_iii` and `sh_combined` unless a
   measured-missingness flag survives the new sampling.
3. Stratify control sampling by station, year and month.
4. Carry `window_end_date` and `station_id` into the view.
5. Drop the three fire series that span two stations, or split them into one
   series per station.

## Additional measurements

- **Class means are not usable as described.** Mean `rr_iii` reads 0.65 mm for
  controls and 0.02 mm for fires, but 63% of those values are the -1 sentinel.
  The fire figure is the artifact of averaging sentinels, not evidence of dry
  weather. Any summary statistic over `rr_iii` must exclude -1 first.
- **Controls are reused across windows.** The negative path produces 2,418,246
  day-rows over only 1,728,122 distinct station-days, a 1.4x re-use factor.
  Combined with adjacent fire windows sharing 13 of 14 steps, a random split by
  `serie_id` puts the same weather day on both sides of the split roughly every
  time.

## Training notes (once the fixes land)

- Split by year and station, never randomly by `serie_id`.
- 14 steps is short: one LSTM layer, 32 to 64 units, dropout 0.2 to 0.4, or
  aggregate and use gradient boosting as the baseline.
- PR-AUC, recall at fixed precision; accuracy is meaningless at 4% positive.
- Class weights or focal loss, otherwise the network predicts 0 everywhere.
- `y_r` is for splitting, never a feature.
- Beat a month-plus-precipitation baseline before crediting the architecture.

## Reproduce

```bash
./.venv/Scripts/python.exe analysis/wildfire_audit.py
./.venv/Scripts/python.exe analysis/build_wildfire_report.py
```

Outputs: `analysis/out/13..19_wildfire_*.png`, `facts_wildfire.json`,
`dashboard_wildfire.html`.
