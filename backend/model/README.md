# Model: Wildfire Risk Prediction (LSTM)

This part of the project trains an LSTM model that calculates a **fire risk index (0–100)**
from the last 14 days of weather data at a weather station.
The code is in `backend/model/ml_pipeline/`.

---

## Overview

```
Training CSV (fires + control days)
        │
        ▼
main.py      ETL pipeline: extract.py → transform.py → load.py
        │    → output/training_data.npz, output/scaler.npz
        ▼
train.py     train the LSTM, compare on validation data, write the log
        │
        ▼
final_model/ chosen model + scaler
        │
        ▼
predict.py   prediction for current weather data (called by the Airflow DAG)
```

---

## Folder structure

| File / folder | Content |
|---|---|
| `exceptions.py` | custom error classes (`PipelineError` and subclasses) |
| `pipeline_config.json` | data preparation settings (paths, features, split years) |
| `extract.py` | loads the training CSV and checks columns and series length |
| `transform.py` | cleans the data, computes features, builds sequences, splits by year, standardizes |
| `load.py` | saves the prepared data as `.npz` |
| `main.py` | runs the ETL pipeline |
| `model_config.json` | model settings (architectures, epochs, batch size, seed) |
| `train.py` | trains and evaluates the LSTM, writes the log |
| `baseline_models.py` | compares the LSTM with simple methods |
| `explore_features.py` | first check of the raw data (distribution, missing values, −1 in `rr_iii`), not needed by the pipeline |
| `predict_config.json` | prediction settings (model path, alarm threshold) |
| `predict.py` | prediction for new weather data |
| `Dockerfile.airflow` | Airflow image with TensorFlow |
| `INTEGRATION.md` | guide for adding the model to the Airflow DAG |
| `experiments/` | results of all experiments (CSV) |
| `final_model/` | final model (`lstm_small.keras`) and scaler (`scaler.npz`) |
| `output/` | intermediate results during training (not on GitHub) |

The data preparation for training (extract/transform/load) is intentionally kept here in `ml_pipeline`
and not in `backend/etl`, because only the model needs it.

---

## Data

**Source:** `db/training/data/v_wildfires_mv06_full_14.zip`
(from the training database: BOKU forest fire database + historical GeoSphere weather data)

- Each **series** is the 14 days before an event at one weather station, one row per day.
- **Label 1:** the 14 days before a forest fire (the fire day itself is not included)
- **Label 0:** 14 days without a fire (control days)
- 4,049 fire series, 97,063 control series (about 1 : 24), after cleaning 88,888 (about 1 : 22)

**Cleaning:** 8,175 control series share at least one day (same station, same day)
with a fire series. They are removed, because otherwise the model sees the same weather
once with label 1 and once with label 0. They are detected by a "fingerprint" made of
station altitude, year and all weather values of the day (`fingerprint_columns`).
Switch: `remove_overlapping_controls` in `pipeline_config.json`.

**Split by year** (not a random split, so that overlapping time windows and
neighbouring days do not end up in training and test at the same time):

| Part | Years | Series (after cleaning) | Purpose |
|---|---|---|---|
| Training | 2002–2018 | 64,224 | learn the model |
| Validation | 2019–2021 | 11,219 | compare variants, early stopping |
| Test | 2022–2026 | 17,494 | one final evaluation |

**Standardization:** mean and standard deviation are calculated from the training data only
and saved in `scaler.npz`, so that validation, test and later predictions are scaled
exactly the same way.

---

## Features (final model)

7 daily values from GeoSphere, each for 14 days:

| Feature | Meaning |
|---|---|
| `tlmax` | daily maximum temperature |
| `tl_mittel` | daily mean temperature |
| `rf_ii` | relative humidity at 13:00 UTC |
| `rf_mittel` | relative humidity, daily mean |
| `rr_iii` | precipitation 06–18 UTC (-1 = no rain → 0) |
| `vv_mittel` | mean wind speed |
| `vvbft_ii` | wind force in Beaufort at 13:00 UTC |

The feature list is saved in `final_model/scaler.npz`, and `predict.py` reads it from there.

---

## Model

`lstm_small`: LSTM(32) → Dropout(0.2) → Dense(1, sigmoid), 5,153 parameters

- Loss: binary crossentropy, optimizer: Adam
- **Class weights** (balanced), because only about 4 % of the series are fires
- **Early stopping** on `val_pr_auc` (patience 5), the best weights are kept
- Batch size 256, at most 50 epochs, seed 42
- Main metric: **PR-AUC** (more meaningful than ROC-AUC or accuracy for rare events)

---

## Results

All values come from `experiments/`. Models were compared on the validation data only,
and the test data was used once at the end.

**Data cleaning** (lstm_small, 8 features, seed 42)

| | val PR-AUC | val ROC-AUC |
|---|---|---|
| without cleaning | 0.175 | 0.830 |
| with cleaning | 0.225 | 0.849 |

**Feature variants** (lstm_small, with cleaning, mean over seeds 42/43/44)

| Variant | Features | val PR-AUC |
|---|---|---|
| A: 8 weather values | 8 | 0.228 |
| B: without `tl_ii` (correlation 0.99 with `tlmax`) | 7 | 0.229 |
| E: humidity only | 2 | 0.222 |
| C: + snow (seed 42 only) | 9 | 0.227 |
| D: + dry day counter (seed 42 only) | 9 | 0.227 |

The variation between seeds is about ±0.007. Snow and dry days bring no improvement.
Humidity alone reaches about 97 % of the performance; the other values add a small
improvement that points in the same direction for every seed. **B** was chosen (as good as A, one feature less).

**Architectures** (variant B, seed 42): lstm_small 0.236 · lstm_stacked 0.231 · lstm_bidirectional 0.236
→ no difference beyond the seed variation, so the smallest model was chosen.

**Baseline models** (variant B, same data, `baseline_models.py`)

| Method | val PR-AUC | val ROC-AUC |
|---|---|---|
| Guessing (fire share) | 0.044 | 0.500 |
| Rule: low mean humidity | 0.182 | 0.813 |
| Gradient boosting | 0.178 | 0.832 |
| Logistic regression | 0.206 | 0.837 |
| **LSTM (lstm_small)** | **0.237** | **0.851** |

Logistic regression and gradient boosting get the same 14 days, but as a flat list
(14 × 7 = 98 values). The LSTM reads the days in order and therefore makes better use of the trend.

**Final model on the test data (2022–2026)**

| PR-AUC | ROC-AUC | Precision | Recall |
|---|---|---|---|
| 0.262 | 0.844 | 0.099 | 0.849 |

Precision and recall are for the threshold 0.5.

---

## How to run

Run all commands from the repo folder `coders_end`.

```
python backend/model/ml_pipeline/main.py              # prepare the data
python backend/model/ml_pipeline/train.py             # train and evaluate
python backend/model/ml_pipeline/baseline_models.py   # compare with simple methods
python backend/model/ml_pipeline/predict.py           # test the prediction with sample data
```

- Choose a feature variant: `active_feature_set` in `pipeline_config.json`, then run `main.py` and `train.py`
- Choose architectures: `run_experiments` in `model_config.json`
- Evaluate on the test data: `run_test` in `model_config.json` (only once, for the final model)
- Every training run is appended to `experiments/results_log.csv`.

Used: Python 3.13, TensorFlow 2.21.0, pandas, numpy, scikit-learn.

---

## Prediction in the app

`predict_for_airflow(weather_data)` in `predict.py` receives the 14-day weather data from
`raw_data_geosphere_tb` and returns for each station:
`station_id`, `station_name`, `latitude`, `longitude`, `risk_percent` (0–100), `alarm` (True/False).

Required columns in `weather_data` (a DataFrame, one row per station and day):
`station_id`, `datum` and the 7 features from the table above. The names of the station and date columns can be set in `predict_config.json`.

- Alarm threshold: `alarm_threshold` in `predict_config.json` (default 0.5)
- Stations without 14 complete days or with missing values are skipped.
- `risk_percent` is a **risk index**, not a real probability (the class weights shift the values). It is useful for comparing stations.
- Integration into Airflow and Docker: see `INTEGRATION.md`
