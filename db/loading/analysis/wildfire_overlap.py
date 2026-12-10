"""How much of each positive window is also present in a control window.

The view drops station and date, so this is only visible by joining serie_id
back to the source tables: positives through wildfires.objid, negatives
through control_date_station_pairs_2.id (+1,100,000).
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
import psycopg

DSN = os.environ.get("DSN", "postgresql://postgres:Test1-@localhost:5432/training_db")
OUT = Path(__file__).parent / "out"
OUT.mkdir(parents=True, exist_ok=True)

SQL = """
WITH vs AS (SELECT DISTINCT class_label, serie_id FROM v_wildfires_mv06_full_14),
pos AS (SELECT vs.serie_id, d.station_id, d.before_date AS day
        FROM wildfire_station_dates d
        JOIN vs ON vs.serie_id = d.objid AND vs.class_label = 1),
neg AS (SELECT vs.serie_id, i.station_id, i.before_control_date AS day
        FROM v_nowildfire_intervals i
        JOIN vs ON vs.serie_id = i.serie_id + 1100000 AND vs.class_label = 0),
pairs AS (SELECT p.serie_id AS pos_id, n.serie_id AS neg_id, count(*) AS shared
          FROM pos p JOIN neg n ON n.station_id = p.station_id AND n.day = p.day
          GROUP BY 1, 2)
SELECT pos_id, max(shared) AS worst
FROM pairs GROUP BY 1
"""


def main() -> dict:
    conn = psycopg.connect(DSN)
    with conn.cursor() as cur:
        cur.execute(SQL)
        rows = cur.fetchall()
    conn.close()

    worst = [int(r[1]) for r in rows]
    total_pos = 4049
    histogram = {d: worst.count(d) for d in range(1, 15)}
    facts = {
        "positive_series": total_pos,
        "with_any_overlap": len(worst),
        "exact_14": histogram[14],
        "at_least_13": sum(v for k, v in histogram.items() if k >= 13),
        "at_least_10": sum(v for k, v in histogram.items() if k >= 10),
        "histogram": {str(k): v for k, v in histogram.items()},
    }

    fig, ax = plt.subplots(figsize=(11, 4.2))
    days = list(range(1, 15))
    values = [histogram[d] for d in days]
    colours = ["#b3261e" if d >= 13 else "#e08a3c" if d >= 10 else "#0f8a9e" for d in days]
    bars = ax.bar(days, values, color=colours, width=0.7)
    for bar, value in zip(bars, values):
        if value:
            ax.text(bar.get_x() + bar.get_width() / 2, value + 15, str(value),
                    ha="center", fontsize=9)
    ax.set_xlabel("days of the positive window that also appear in some control window")
    ax.set_ylabel("positive series")
    ax.set_title(
        f"{facts['exact_14']} positives are identical to a control, "
        f"{facts['at_least_13']} share 13 of 14 days"
    )
    ax.axvline(13.5, color="#b3261e", ls="--", lw=1)
    ax.text(13.6, max(values) * 0.85, "near-duplicate\nwith opposite label",
            fontsize=9, color="#b3261e")
    fig.tight_layout()
    fig.savefig(OUT / "20_wildfire_window_overlap.png", dpi=150)
    plt.close(fig)

    (OUT / "facts_overlap.json").write_text(json.dumps(facts, indent=2), encoding="utf-8")
    print(json.dumps(facts, indent=2))
    return facts


if __name__ == "__main__":
    main()
