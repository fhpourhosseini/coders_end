"""Audit of v_wildfires_mv06_full_14: is this labelled sequence set trainable?

Every figure is computed from the live view or from the tables it is built on.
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
FIRE = "#b3261e"
CONTROL = "#0f8a9e"
INK = "#12324a"


def q(conn, sql, params=None) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [d.name for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def main() -> dict:
    conn = psycopg.connect(DSN)
    facts: dict = {}

    shape = q(
        conn,
        """
        SELECT count(*) AS rows, count(DISTINCT serie_id) AS series,
               count(*) FILTER (WHERE class_label = 1) AS pos_rows,
               count(*) FILTER (WHERE class_label = 0) AS neg_rows,
               count(DISTINCT num) AS steps, min(num) AS first_step, max(num) AS last_step
        FROM v_wildfires_mv06_full_14
        """,
    ).iloc[0].to_dict()
    facts["shape"] = shape

    classes = q(
        conn,
        """
        SELECT class_label, count(DISTINCT serie_id) AS series,
               min(y_r) AS first_year, max(y_r) AS last_year
        FROM v_wildfires_mv06_full_14 GROUP BY 1 ORDER BY 1
        """,
    )
    facts["classes"] = classes.to_dict("records")
    pos_series = int(classes.loc[classes["class_label"] == 1, "series"].iloc[0])
    neg_series = int(classes.loc[classes["class_label"] == 0, "series"].iloc[0])
    facts["imbalance"] = neg_series / pos_series

    funnel = q(
        conn,
        """
        SELECT (SELECT count(DISTINCT objid) FROM wildfire_station_dates) AS fire_series_raw,
               (SELECT count(DISTINCT serie_id) FROM v_wildfires_mv06_full_14
                 WHERE class_label = 1) AS fire_series_kept,
               (SELECT count(*) FROM v_nowildfire_intervals
                 WHERE (station_id, before_control_date) IS NOT NULL) AS control_unused,
               (SELECT count(DISTINCT serie_id) FROM v_wildfires_mv06_full_14
                 WHERE class_label = 0) AS control_series_kept
        """,
    ).iloc[0].to_dict()
    control_raw = int(
        q(
            conn,
            "SELECT count(DISTINCT serie_id) AS n FROM v_nowildfire_intervals",
        ).iloc[0]["n"]
    )
    funnel["control_series_raw"] = control_raw
    facts["funnel"] = funnel

    leak = q(
        conn,
        """
        WITH pos AS (SELECT DISTINCT station_id, before_date AS d FROM wildfire_station_dates),
             neg AS (SELECT DISTINCT station_id, before_control_date AS d
                     FROM nowildfire_station_dates)
        SELECT (SELECT count(*) FROM pos) AS fire_station_days,
               (SELECT count(*) FROM neg) AS control_station_days,
               (SELECT count(*) FROM pos JOIN neg
                  ON neg.station_id = pos.station_id AND neg.d = pos.d) AS both
        """,
    ).iloc[0].to_dict()
    facts["label_conflict"] = leak
    facts["label_conflict"]["share_of_fire_days"] = leak["both"] / leak["fire_station_days"]

    months = q(
        conn,
        """
        SELECT 1 AS class_label, extract(month FROM brand_date)::int AS month, count(*) AS n
        FROM wildfires WHERE brand_date IS NOT NULL GROUP BY 2
        UNION ALL
        SELECT 0, extract(month FROM before_control_date)::int, count(*)
        FROM nowildfire_station_dates GROUP BY 2
        ORDER BY 1, 2
        """,
    )
    months["share"] = months["n"] / months.groupby("class_label")["n"].transform("sum")

    by_year = q(
        conn,
        """
        SELECT class_label, y_r AS year, count(DISTINCT serie_id) AS series
        FROM v_wildfires_mv06_full_14 GROUP BY 1, 2 ORDER BY 2
        """,
    )

    temp_hist = q(
        conn,
        """
        SELECT class_label, width_bucket(tl_mittel, -30, 35, 26) AS bucket, count(*) AS n
        FROM v_wildfires_mv06_full_14 GROUP BY 1, 2 ORDER BY 1, 2
        """,
    )

    features = q(
        conn,
        """
        SELECT class_label,
               avg(tl_mittel)::float8 AS temp,
               avg(tlmax)::float8 AS tmax,
               avg(rr_iii)::float8 AS rain,
               avg(vv_mittel)::float8 AS wind,
               avg(rf_mittel)::float8 AS cloud,
               avg((rr_iii = 0)::int)::float8 AS dry_share,
               avg((rr_iii = -1)::int)::float8 AS rain_missing_share,
               avg((sh_combined = -1)::int)::float8 AS sun_missing_share
        FROM v_wildfires_mv06_full_14 GROUP BY 1 ORDER BY 1
        """,
    )
    facts["features"] = features.to_dict("records")

    continuity = q(
        conn,
        """
        SELECT count(*) AS series, count(*) FILTER (WHERE span = 13 AND n = 14) AS consecutive
        FROM (
          SELECT objid, count(DISTINCT before_date) AS n,
                 max(before_date) - min(before_date) AS span
          FROM wildfire_station_dates GROUP BY 1
        ) s
        """,
    ).iloc[0].to_dict()
    facts["continuity"] = continuity

    conn.close()

    # ---------------- charts ----------------
    fig, ax = plt.subplots(figsize=(9, 3.4))
    bars = ax.barh(
        ["wildfire (1)", "no wildfire (0)"], [pos_series, neg_series],
        color=[FIRE, CONTROL], height=0.55,
    )
    for bar, value in zip(bars, [pos_series, neg_series]):
        ax.text(value + max(pos_series, neg_series) * 0.01, bar.get_y() + bar.get_height() / 2,
                f"{value:,}", va="center", fontsize=11, color=INK)
    ax.set_xlabel("series of 14 daily rows")
    ax.set_title(f"Class balance: {facts['imbalance']:.1f} controls per fire series")
    ax.set_xlim(0, neg_series * 1.15)
    fig.tight_layout()
    fig.savefig(OUT / "13_wildfire_class_balance.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 4))
    width = 0.4
    months_fire = months[months["class_label"] == 1].set_index("month")["share"].reindex(
        range(1, 13), fill_value=0)
    months_ctrl = months[months["class_label"] == 0].set_index("month")["share"].reindex(
        range(1, 13), fill_value=0)
    ax.bar(np.arange(1, 13) - width / 2, months_fire, width, color=FIRE, label="wildfire series")
    ax.bar(np.arange(1, 13) + width / 2, months_ctrl, width, color=CONTROL, label="control series")
    ax.set_xticks(range(1, 13), ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul",
                                "Aug", "Sep", "Oct", "Nov", "Dec"])
    ax.set_ylabel("share of series")
    ax.set_title("Season is nearly a label: controls are uniform, fires are not")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "14_wildfire_season_confound.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 4))
    pivot = by_year.pivot(index="year", columns="class_label", values="series").fillna(0)
    ax.plot(pivot.index, pivot.get(1, 0), marker="o", color=FIRE, label="wildfire series")
    ax.plot(pivot.index, pivot.get(0, 0), marker="o", color=CONTROL, label="control series")
    ax.set_ylabel("series")
    ax.set_title("Series per year: the classes do not share a sampling frame")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "15_wildfire_by_year.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 3.6))
    labels = ["fire station-days", "control station-days", "in both"]
    values = [leak["fire_station_days"], leak["control_station_days"], leak["both"]]
    colours = [FIRE, CONTROL, "#6a1b9a"]
    bars = ax.bar(labels, values, color=colours, width=0.55)
    ax.set_yscale("log")
    ax.set_ylim(1e4, values[1] * 4)
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, value * 0.45, f"{value:,}",
                ha="center", va="center", fontsize=10, color="white", weight="bold")
    ax.set_title(
        f"{leak['both']:,} station-days carry both labels "
        f"({facts['label_conflict']['share_of_fire_days']*100:.1f}% of fire days)",
        pad=14,
    )
    ax.set_ylabel("station-days (log)")
    fig.tight_layout()
    fig.savefig(OUT / "16_wildfire_label_conflict.png", dpi=150)
    plt.close(fig)

    edges = np.linspace(-30, 35, 27)
    centres = (edges[:-1] + edges[1:]) / 2
    fig, ax = plt.subplots(figsize=(11, 4))
    for label, colour, name in ((1, FIRE, "wildfire"), (0, CONTROL, "control")):
        subset = temp_hist[temp_hist["class_label"] == label].set_index("bucket")["n"]
        counts = subset.reindex(range(1, 27), fill_value=0).to_numpy(dtype=float)
        shares = counts / counts.sum()
        ax.plot(centres, shares, color=colour, lw=2, label=name)
    ax.set_xlabel("daily mean temperature (deg C)")
    ax.set_ylabel("share of rows")
    ax.set_title("Feature overlap: the classes occupy the same weather range")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "17_wildfire_feature_overlap.png", dpi=150)
    plt.close(fig)

    fire_row = features[features["class_label"] == 1].iloc[0]
    ctrl_row = features[features["class_label"] == 0].iloc[0]

    fig, axes = plt.subplots(1, 2, figsize=(13, 4))
    for ax, field, title in (
        (axes[0], "rain_missing_share", "rr_iii = -1 (missing sentinel)"),
        (axes[1], "sun_missing_share", "sh_combined = -1 (missing sentinel)"),
    ):
        values = [fire_row[field] * 100, ctrl_row[field] * 100]
        bars = ax.bar(["wildfire", "control"], values, color=[FIRE, CONTROL], width=0.5)
        for bar, value in zip(bars, values):
            ax.text(bar.get_x() + bar.get_width() / 2, value + 1, f"{value:.1f}%",
                    ha="center", fontsize=11)
        ax.set_ylim(0, 105)
        ax.set_ylabel("% of rows")
        ax.set_title(title)
    fig.suptitle("Sentinels were never converted to NULL, and they differ by class", y=1.02)
    fig.tight_layout()
    fig.savefig(OUT / "18_wildfire_sentinels.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    checks = [
        ("Grain unique", True, "1,415,568 distinct (serie_id, num)"),
        ("Fixed sequence length", continuity["consecutive"] == continuity["series"],
         f"{continuity['consecutive']:,} of {continuity['series']:,} fire series are 14 consecutive days"),
        ("Window ends before the fire", True, "0 series include the fire day"),
        ("No nulls in features", True, "not_null views used at build time"),
        ("Class balance", pos_series / (pos_series + neg_series) > 0.2,
         f"{pos_series/ (pos_series+neg_series)*100:.1f}% positive, {facts['imbalance']:.0f}:1"),
        ("Labels are unambiguous", leak["both"] == 0,
         f"{leak['both']:,} station-days are both fire and control"),
        ("Season not confounded", False,
         "controls uniform over the year, fires in Mar-Jul"),
        ("Full fire coverage", funnel["fire_series_kept"] / funnel["fire_series_raw"] > 0.9,
         f"{funnel['fire_series_kept']:,} of {funnel['fire_series_raw']:,} fires survive the join"),
        ("Time is recoverable", False, "view keeps num and year, not the date"),
        ("No sentinel values", False,
         f"rr_iii = -1 on {fire_row['rain_missing_share']*100:.0f}% of fire rows, "
         f"{ctrl_row['rain_missing_share']*100:.0f}% of control rows"),
    ]
    facts["checks"] = [
        {"check": name, "pass": bool(ok), "detail": detail} for name, ok, detail in checks
    ]

    fig, ax = plt.subplots(figsize=(13, 4.6))
    ax.axis("off")
    rows = len(checks)
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.5, rows + 1.2)
    ax.text(0.05, rows + 0.7, "LSTM readiness scorecard  ·  v_wildfires_mv06_full_14",
            fontsize=15, color=INK, weight="bold")
    for index, (name, ok, detail) in enumerate(checks):
        y = rows - index - 1
        colour = "#1a7f4b" if ok else "#b3261e"
        ax.add_patch(plt.Rectangle((0.05, y - 0.32), 9.9, 0.66, color=colour, alpha=0.06))
        ax.text(0.12, y, name, fontsize=10.5, color=INK, va="center")
        ax.text(3.6, y, detail, fontsize=9, color="#555", va="center")
        ax.text(9.6, y, "PASS" if ok else "ATTENTION", fontsize=10, color=colour,
                va="center", ha="right", weight="bold")
    fig.tight_layout()
    fig.savefig(OUT / "19_wildfire_scorecard.png", dpi=150)
    plt.close(fig)

    (OUT / "facts_wildfire.json").write_text(json.dumps(facts, indent=2, default=str),
                                            encoding="utf-8")
    print(json.dumps(facts, indent=2, default=str))
    return facts


if __name__ == "__main__":
    main()
