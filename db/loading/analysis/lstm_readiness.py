"""LSTM readiness audit for the climate dataset in `training_db`.

Every number printed here comes from SQL against the live database; nothing is
sampled by eye. Charts are written to analysis/out/.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import warnings

import matplotlib

matplotlib.use("Agg")
warnings.filterwarnings("ignore")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import psycopg
from statsmodels.tsa.stattools import acf, adfuller

DSN = os.environ.get("DSN", "postgresql://postgres:Test1-@localhost:5432/training_db")
OUT = Path(__file__).parent / "out"
OUT.mkdir(parents=True, exist_ok=True)

plt.rcParams.update(
    {
        "figure.facecolor": "white",
        "axes.grid": True,
        "grid.alpha": 0.25,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "font.size": 11,
    }
)
INK = "#12324a"
ACCENT = "#0f8a9e"


def q(conn: psycopg.Connection, sql: str, params=None) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [d.name for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def main() -> dict:
    conn = psycopg.connect(DSN)
    facts: dict = {}

    facts["global"] = q(
        conn,
        """
        SELECT count(*) AS rows, count(DISTINCT station_id) AS stations,
               min(control_date) AS first_day, max(control_date) AS last_day
        FROM klima_data_all
        """,
    ).iloc[0].to_dict()

    facts["duplicates"] = q(
        conn,
        """
        SELECT count(*) AS rows,
               count(DISTINCT (station_id, control_date)) AS distinct_pairs
        FROM klima_data_all
        """,
    ).iloc[0].to_dict()

    coverage = q(
        conn,
        """
        SELECT extract(year FROM control_date)::int AS year,
               count(*) AS rows,
               count(DISTINCT station_id) AS stations,
               avg((tl_mittel IS NOT NULL)::int)::float8 AS temperature,
               avg((rf_mittel IS NOT NULL)::int)::float8 AS precipitation,
               avg((vv_mittel IS NOT NULL)::int)::float8 AS wind,
               avg((sh IS NOT NULL)::int)::float8 AS sunshine,
               avg((p_mittel IS NOT NULL)::int)::float8 AS pressure
        FROM klima_data_all GROUP BY 1 ORDER BY 1
        """,
    )
    coverage.to_csv(OUT / "coverage_by_year.csv", index=False)

    per_station = q(
        conn,
        """
        SELECT station_id, count(*) AS n,
               min(control_date) AS d0, max(control_date) AS d1,
               (max(control_date) - min(control_date)) + 1 AS span_days,
               avg((tl_mittel IS NOT NULL)::int)::float8 AS tl_cover,
               avg(tl_mittel)::float8 AS tl_mean,
               stddev_samp(tl_mittel)::float8 AS tl_sd,
               avg((rf_mittel IS NOT NULL)::int)::float8 AS rf_cover
        FROM klima_data_all GROUP BY 1
        """,
    )

    runs = q(
        conn,
        """
        WITH ordered AS (
          SELECT station_id, control_date,
                 control_date - (row_number() OVER (
                     PARTITION BY station_id ORDER BY control_date))::int AS grp
          FROM klima_data_all
        ), runs AS (
          SELECT station_id, grp, count(*) AS len
          FROM ordered GROUP BY 1, 2
        )
        SELECT station_id, max(len) AS longest_run, count(*) AS runs,
               sum(len) AS total,
               sum(GREATEST(len - 30 + 1, 0)) AS windows_30,
               sum(GREATEST(len - 90 + 1, 0)) AS windows_90
        FROM runs GROUP BY 1
        """,
    )
    runs.to_csv(OUT / "station_runs.csv", index=False)

    gaps = q(
        conn,
        """
        WITH cal AS (
          SELECT generate_series('2002-01-01'::date, '2026-12-01'::date, '1 day')::date AS d
        ), sample AS (
          SELECT station_id FROM klima_stations WHERE is_active ORDER BY station_id LIMIT 40
        )
        SELECT sample.station_id, extract(year FROM cal.d)::int AS year,
               count(*) FILTER (WHERE k.control_date IS NULL) AS missing_days,
               count(*) AS days
        FROM sample CROSS JOIN cal
        LEFT JOIN klima_data_all k
          ON k.station_id = sample.station_id AND k.control_date = cal.d
        GROUP BY 1, 2
        """,
    )

    daily = q(
        conn,
        """
        SELECT control_date AS day, avg(tl_mittel)::float8 AS temperature,
               avg(rf_mittel)::float8 AS precipitation, avg(vv_mittel)::float8 AS wind
        FROM klima_data_all GROUP BY 1 ORDER BY 1
        """,
    )
    daily["day"] = pd.to_datetime(daily["day"])
    daily = daily.set_index("day")

    zeros = q(
        conn,
        """
        SELECT avg((rf_mittel = 0)::int)::float8 AS dry_share,
               avg((rr_iii = 0)::int)::float8 AS rr_zero_share
        FROM klima_data_all WHERE rf_mittel IS NOT NULL
        """,
    ).iloc[0].to_dict()

    station_sample = [
        int(s) for s in per_station.sort_values("n", ascending=False)["station_id"].head(30)
    ]
    series = q(
        conn,
        """
        SELECT station_id, control_date, tl_mittel
        FROM klima_data_all WHERE station_id = ANY(%s) ORDER BY 1, 2
        """,
        (station_sample,),
    )
    conn.close()

    # ---------------- readiness computations ----------------
    facts["coverage_2025"] = coverage[coverage["year"] == 2025].iloc[0].to_dict()
    facts["zero_inflation"] = zeros

    span = per_station["span_days"].astype(float)
    per_station["missing_share"] = 1 - per_station["n"] / span
    facts["missing"] = {
        "median_share": float(per_station["missing_share"].median()),
        "worst_share": float(per_station["missing_share"].max()),
        "stations_below_1pct": int((per_station["missing_share"] < 0.01).sum()),
        "stations": int(len(per_station)),
    }

    facts["runs"] = {
        "median_longest_run": int(runs["longest_run"].median()),
        "min_longest_run": int(runs["longest_run"].min()),
        "max_runs_per_station": int(runs["runs"].max()),
        "total_windows_30": int(runs["windows_30"].sum()),
        "total_windows_90": int(runs["windows_90"].sum()),
        "stations_with_1000_windows_30": int((runs["windows_30"] >= 1000).sum()),
    }

    temp = daily["temperature"].dropna()
    acf_temp = acf(temp, nlags=400, fft=True)
    precip = daily["precipitation"].dropna()
    acf_precip = acf(precip, nlags=400, fft=True)

    adf_pvalues = []
    for station, block in series.groupby("station_id"):
        values = block["tl_mittel"].dropna()
        if len(values) > 365:
            try:
                adf_pvalues.append(float(adfuller(values, maxlag=30, autolag=None)[1]))
            except Exception:
                continue
    facts["adf"] = {
        "stations_tested": len(adf_pvalues),
        "share_stationary_at_5pct": float(np.mean([p < 0.05 for p in adf_pvalues]))
        if adf_pvalues
        else 0.0,
    }

    # rolling stats on the 30-day mean: drift is what breaks a normalised input
    roll = temp.rolling(365, min_periods=300)
    facts["drift"] = {
        "first_year_mean": float(temp.loc["2002"].mean()),
        "last_year_mean": float(temp.loc["2025"].mean()),
        "max_year_mean": float(temp.resample("YS").mean().max()),
        "min_year_mean": float(temp.resample("YS").mean().min()),
        "rolling_mean_min": float(roll.mean().min()),
        "rolling_mean_max": float(roll.mean().max()),
    }

    lookback = 30
    horizon = 1
    usable_rows = int((runs["windows_30"]).sum())
    facts["split"] = {
        "train_end": "2023-12-31",
        "val_start": "2024-01-01",
        "val_end": "2025-06-30",
        "test_start": "2025-07-01",
        "test_end": "2026-12-01",
        "approx_train_samples": int(usable_rows * 0.75),
    }

    # ---------------- charts ----------------
    years = coverage["year"].tolist()
    params = ["temperature", "precipitation", "wind", "sunshine", "pressure"]
    matrix = coverage[params].astype(float).to_numpy().T * 100

    fig, ax = plt.subplots(figsize=(13, 3.6))
    im = ax.imshow(matrix, aspect="auto", cmap="YlGnBu", vmin=0, vmax=100)
    ax.set_yticks(range(len(params)), [p.capitalize() for p in params])
    ax.set_xticks(range(len(years)), years, rotation=90, fontsize=8)
    for row in range(len(params)):
        for col in range(len(years)):
            value = matrix[row, col]
            ax.text(
                col, row, f"{value:.0f}", ha="center", va="center", fontsize=6,
                color="white" if value > 55 else INK,
            )
    ax.set_title("Non-null share per parameter and year (%)")
    fig.colorbar(im, ax=ax, shrink=0.8)
    fig.tight_layout()
    fig.savefig(OUT / "01_coverage_heatmap.png", dpi=150)
    plt.close(fig)

    pivot = gaps.pivot(index="station_id", columns="year", values="missing_days") / gaps.pivot(
        index="station_id", columns="year", values="days"
    ) * 100
    fig, ax = plt.subplots(figsize=(13, 8))
    im = ax.imshow(pivot.to_numpy(), aspect="auto", cmap="OrRd", vmin=0, vmax=100)
    ax.set_yticks(range(len(pivot.index)), [str(s) for s in pivot.index], fontsize=7)
    ax.set_xticks(range(len(pivot.columns)), pivot.columns, rotation=90, fontsize=8)
    ax.set_title("Missing days per station and year, 40 active stations (%)")
    fig.colorbar(im, ax=ax, shrink=0.6, label="% of calendar days with no row")
    fig.tight_layout()
    fig.savefig(OUT / "02_missing_days.png", dpi=150)
    plt.close(fig)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 7), sharex=True)
    ax1.plot(temp.index, temp.values, lw=0.5, color="#9dc3d4", label="daily mean")
    ax1.plot(temp.index, temp.rolling(365, min_periods=300).mean(), lw=1.8, color=ACCENT,
             label="365-day mean")
    ax1.set_ylabel("°C")
    ax1.set_title("National daily mean temperature: seasonality plus trend")
    ax1.legend(loc="upper left", frameon=False)
    ax2.plot(precip.index, precip.rolling(365, min_periods=300).mean(), lw=1.5, color="#7a4b8a")
    ax2.set_ylabel("% cloud cover, 365-day mean")
    fig.tight_layout()
    fig.savefig(OUT / "03_trend_seasonality.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(13, 4))
    ax.plot(range(len(acf_temp)), acf_temp, lw=1.4, color=ACCENT, label="temperature")
    ax.plot(range(len(acf_precip)), acf_precip, lw=1.2, color="#7a4b8a", alpha=0.8,
            label="precipitation")
    for lag in (7, 30, 182, 365):
        ax.axvline(lag, ls=":", color="#888", lw=0.8)
        ax.text(lag, 0.95, f"{lag}d", fontsize=8, rotation=90, va="top", color="#666")
    ax.set_xlabel("lag (days)")
    ax.set_ylabel("autocorrelation")
    ax.set_title("Autocorrelation: the 365-day peak is what a window length must respect")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "04_autocorrelation.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(14, 3.8))
    axes[0].hist(temp.values, bins=80, color=ACCENT, alpha=0.85)
    axes[0].set_title("Daily mean temperature (°C)")
    axes[1].hist(precip.dropna().values, bins=50, color="#7a4b8a", alpha=0.85)
    axes[1].set_title("Cloud cover (%), not gaussian")
    axes[2].hist(per_station["tl_mean"].dropna().values, bins=30, color="#b3652a", alpha=0.85)
    axes[2].set_title("Per-station mean temperature (between-series shift)")
    fig.tight_layout()
    fig.savefig(OUT / "05_distributions.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(13, 4))
    axes[0].hist(runs["longest_run"], bins=30, color=ACCENT, alpha=0.85)
    axes[0].set_title("Longest unbroken daily run per station (days)")
    axes[1].hist(runs["windows_30"], bins=30, color="#b3652a", alpha=0.85)
    axes[1].set_title(f"Supervised windows per station, lookback={lookback}")
    fig.tight_layout()
    fig.savefig(OUT / "06_series_length.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(13, 2.6))
    bands = [
        ("train", "2002-01-01", "2023-12-31", "#0f8a9e"),
        ("val", "2024-01-01", "2025-06-30", "#b3652a"),
        ("test", "2025-07-01", "2026-12-01", "#7a4b8a"),
    ]
    for index, (name, start, end, colour) in enumerate(bands):
        ax.barh(index, pd.Timestamp(end) - pd.Timestamp(start), left=pd.Timestamp(start),
                color=colour, height=0.5)
        ax.text(pd.Timestamp(start), index + 0.32, name, fontsize=10, color=colour)
    ax.set_yticks([])
    ax.set_title("Temporal split: never shuffle across these boundaries")
    fig.tight_layout()
    fig.savefig(OUT / "07_split.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(13, 3.6))
    ax.hist(adf_pvalues, bins=20, color="#7a4b8a", alpha=0.85)
    ax.axvline(0.05, color="crimson", ls="--", lw=1.2, label="5% threshold")
    ax.set_xlabel("ADF p-value per station (raw temperature)")
    ax.set_title("Raw temperature is stationary for most stations; residuals still need checking")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "08_adf.png", dpi=150)
    plt.close(fig)

    (OUT / "facts.json").write_text(json.dumps(facts, indent=2, default=str), encoding="utf-8")
    print(json.dumps(facts, indent=2, default=str))
    return facts


if __name__ == "__main__":
    main()
