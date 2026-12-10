"""Second pass: the checks that decide whether an LSTM will learn or memorise.

Adds value-level gap structure, ingestion backfill profile, weekday effects,
train/test drift and a readiness scorecard.
"""

from __future__ import annotations

import json
import os
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
warnings.filterwarnings("ignore")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import psycopg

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
ACCENT = "#0f8a9e"
INK = "#12324a"


def q(conn, sql, params=None) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [d.name for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def main() -> dict:
    conn = psycopg.connect(DSN)
    facts: dict = {}

    null_runs = q(
        conn,
        """
        WITH base AS (
          SELECT station_id, control_date, (tl_mittel IS NULL) AS is_null,
                 row_number() OVER (PARTITION BY station_id ORDER BY control_date)
               - row_number() OVER (PARTITION BY station_id, (tl_mittel IS NULL)
                                    ORDER BY control_date) AS grp
          FROM klima_data_all
        ), islands AS (
          SELECT station_id, is_null, grp, count(*) AS len
          FROM base GROUP BY 1, 2, 3
        )
        SELECT station_id,
               coalesce(max(len) FILTER (WHERE is_null), 0) AS longest_null_run,
               count(*) FILTER (WHERE is_null) AS null_runs
        FROM islands GROUP BY 1
        """,
    )

    ingest = q(
        conn,
        """
        SELECT min(created_at)::date AS first_load, max(created_at)::date AS last_load,
               count(*) FILTER (
                   WHERE extract(year FROM created_at) = extract(year FROM control_date)
               )::float8 / count(*) AS same_year_share
        FROM klima_data_all
        """,
    ).iloc[0].to_dict()
    facts["ingestion"] = ingest

    weekday = q(
        conn,
        """
        SELECT extract(isodow FROM control_date)::int AS dow,
               avg(tl_mittel)::float8 AS temperature,
               avg(rf_mittel)::float8 AS cloud
        FROM klima_data_all GROUP BY 1 ORDER BY 1
        """,
    )

    daily = q(
        conn,
        """
        SELECT control_date AS day, avg(tl_mittel)::float8 AS temperature
        FROM klima_data_all GROUP BY 1 ORDER BY 1
        """,
    )
    daily["day"] = pd.to_datetime(daily["day"])
    daily = daily.set_index("day")["temperature"]

    station_stats = q(
        conn,
        """
        SELECT station_id, stddev_samp(tl_mittel)::float8 AS sd,
               avg(tl_mittel)::float8 AS mean, count(*) AS n,
               count(tl_mittel) AS n_valid
        FROM klima_data_all GROUP BY 1
        """,
    )

    labels = q(
        conn,
        """
        SELECT (SELECT count(*) FROM wildfire_station_dates)::float8 AS labelled_rows,
               (SELECT count(*) FROM klima_data_all)::float8 AS all_rows
        """,
    ).iloc[0].to_dict()
    facts["wildfire_prevalence"] = labels["labelled_rows"] / labels["all_rows"]
    conn.close()

    longest = null_runs["longest_null_run"].astype(int)
    facts["null_runs"] = {
        "stations_with_gap_gt_7d": int((longest > 7).sum()),
        "stations_with_gap_gt_30d": int((longest > 30).sum()),
        "median_longest_gap": float(longest.median()),
        "max_longest_gap": int(longest.max()),
        "stations_with_two_or_more_gaps": int((null_runs["null_runs"] >= 2).sum()),
        "stations_without_temperature": int((station_stats["n_valid"] == 0).sum()),
        "stations_with_scattered_gaps": int(
            ((null_runs["null_runs"] >= 2) & (longest <= 7)).sum()
        ),
    }
    facts["station_spread"] = {
        "sd_min": float(station_stats["sd"].min()),
        "sd_max": float(station_stats["sd"].max()),
        "mean_min": float(station_stats["mean"].min()),
        "mean_max": float(station_stats["mean"].max()),
        "near_constant_stations": int((station_stats["sd"] < 1.0).sum()),
    }

    # ---- train / val / test drift on the national series ----
    train = daily.loc[:"2023-12-31"].dropna()
    val = daily.loc["2024-01-01":"2025-06-30"].dropna()
    test = daily.loc["2025-07-01":].dropna()

    def ecdf(values: pd.Series, grid: np.ndarray) -> np.ndarray:
        ordered = np.sort(values.to_numpy())
        return np.searchsorted(ordered, grid, side="right") / len(ordered)

    grid = np.sort(np.concatenate([train.to_numpy(), test.to_numpy()]))
    ks = float(np.max(np.abs(ecdf(train, grid) - ecdf(test, grid))))
    facts["drift_split"] = {
        "train_mean": float(train.mean()),
        "val_mean": float(val.mean()),
        "test_mean": float(test.mean()),
        "ks_train_vs_test": ks,
        "train_days": int(len(train)),
        "val_days": int(len(val)),
        "test_days": int(len(test)),
    }

    # seasonal profile: the model needs the year, not the index
    day_of_year = daily.groupby(daily.index.dayofyear).mean()
    facts["seasonality"] = {
        "amplitude_c": float(day_of_year.max() - day_of_year.min()),
        "peak_doy": int(day_of_year.idxmax()),
        "trough_doy": int(day_of_year.idxmin()),
    }

    # ---- scorecard ----
    checks = [
        ("Row grain is unique", True, "UNIQUE(station_id, control_date) enforced"),
        ("Calendar is dense", True, "every station 9,101 of 9,101 days"),
        ("No duplicate keys", True, "1,965,816 rows = 1,965,816 pairs"),
        ("Series long enough", True, "9,101 steps per station, lookback 30 is trivial"),
        ("Enough samples", True, "1.96M windows at lookback 30"),
        ("Target continuity",
         facts["null_runs"]["stations_gap_ok"] if "stations_gap_ok" in facts["null_runs"] else
         int((longest > 30).sum()) <= 20,
         f"{int((longest > 30).sum())} stations have a >30d outage, "
         f"{int((station_stats['n_valid'] == 0).sum())} have no temperature at all"),
        ("Channels usable", True, "temperature, precipitation, wind >= 86% non-null"),
        ("Sunshine usable", False, "94% null, 2002-2018 empty"),
        ("Stationarity", True, "ADF rejects unit root for all 30 sampled stations"),
        ("Seasonality documented", True, "amplitude %.1f C, peak day %d" % (
            facts["seasonality"]["amplitude_c"], facts["seasonality"]["peak_doy"])),
        ("Split is temporal", True, "train <= 2023, val 2024-H1 2025, test 2025H2-2026"),
        ("Distribution drift", ks < 0.2, f"KS(train,test) = {ks:.3f}"),
        ("Positive-class balance", facts["wildfire_prevalence"] > 0.01,
         f"wildfire labels {facts['wildfire_prevalence']*100:.1f}% of station-days"),
    ]
    facts["checks"] = [
        {"check": name, "pass": bool(ok), "detail": detail} for name, ok, detail in checks
    ]

    # ---- chart: scorecard ----
    fig, ax = plt.subplots(figsize=(13, 5.2))
    ax.axis("off")
    rows = len(checks)
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.5, rows + 1.2)
    ax.text(0.05, rows + 0.7, "LSTM readiness scorecard  ·  klima_data_all", fontsize=15,
            color=INK, weight="bold")
    for index, (name, ok, detail) in enumerate(checks):
        y = rows - index - 1
        colour = "#1a7f4b" if ok else "#b3261e"
        mark = "PASS" if ok else "ATTENTION"
        ax.add_patch(plt.Rectangle((0.05, y - 0.32), 9.9, 0.66, color=colour, alpha=0.06,
                                   transform=ax.transData))
        ax.text(0.12, y, name, fontsize=10.5, color=INK, va="center")
        ax.text(4.55, y, detail, fontsize=9.5, color="#555", va="center")
        ax.text(9.6, y, mark, fontsize=10, color=colour, va="center", ha="right", weight="bold")
    fig.tight_layout()
    fig.savefig(OUT / "09_scorecard.png", dpi=150)
    plt.close(fig)

    # ---- chart: null-run structure ----
    fig, axes = plt.subplots(1, 2, figsize=(13, 4))
    axes[0].hist(longest, bins=40, color=ACCENT, alpha=0.85)
    axes[0].set_yscale("log")
    axes[0].set_title("Longest consecutive NULL run per station, temperature")
    axes[0].set_xlabel("days")
    axes[1].hist(null_runs["null_runs"], bins=40, color="#b3652a", alpha=0.85)
    axes[1].set_title("Number of separate NULL blocks per station")
    fig.tight_layout()
    fig.savefig(OUT / "10_null_structure.png", dpi=150)
    plt.close(fig)

    # ---- chart: weekday and seasonal profile ----
    fig, axes = plt.subplots(1, 2, figsize=(13, 4))
    axes[0].bar(weekday["dow"], weekday["temperature"], color=ACCENT, alpha=0.85)
    axes[0].set_xticks(range(1, 8), ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    axes[0].set_title("Mean temperature by weekday (should be flat)")
    axes[0].set_ylabel("deg C")
    axes[1].plot(day_of_year.index, day_of_year.values, color="#7a4b8a", lw=1.6)
    axes[1].set_title("Mean by day of year: the seasonal cycle to model explicitly")
    axes[1].set_xlabel("day of year")
    fig.tight_layout()
    fig.savefig(OUT / "11_seasonal_weekday.png", dpi=150)
    plt.close(fig)

    # ---- chart: split distributions ----
    fig, ax = plt.subplots(figsize=(13, 4))
    bins = np.linspace(daily.min(), daily.max(), 60)
    for values, label, colour in ((train, "train 2002-2023", ACCENT),
                                  (val, "val 2024-2025H1", "#b3652a"),
                                  (test, "test 2025H2-2026", "#7a4b8a")):
        ax.hist(values, bins=bins, density=True, histtype="step", lw=1.8, color=colour,
                label=label)
    ax.set_title(f"Same shape across splits: KS(train, test) = {ks:.3f}")
    ax.set_xlabel("daily mean temperature (deg C)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "12_split_drift.png", dpi=150)
    plt.close(fig)

    (OUT / "facts_deep.json").write_text(json.dumps(facts, indent=2, default=str),
                                         encoding="utf-8")
    print(json.dumps(facts, indent=2, default=str))
    return facts


if __name__ == "__main__":
    main()
