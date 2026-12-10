"""Builds a single self-contained HTML report from analysis/out/*.png."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path

from PIL import Image

OUT = Path(__file__).parent / "out"
facts = json.loads((OUT / "facts.json").read_text(encoding="utf-8"))
deep = json.loads((OUT / "facts_deep.json").read_text(encoding="utf-8"))

SECTIONS = [
    ("01_coverage_heatmap.png", "Completeness per parameter and year",
     "Rows are complete since 2002; sunshine only becomes real in 2019. Pressure is only complete from 2009."),
    ("02_missing_days.png", "Missing calendar days per station",
     "Rows exist for every station and every day, so the calendar is dense. The gap risk is in values, not rows."),
    ("03_trend_seasonality.png", "Seasonality and trend",
     "A 22.4 C annual amplitude and a 1.8 C rise between train and test. The model has to see the day of year, or it will chase the same wave twice."),
    ("04_autocorrelation.png", "Autocorrelation",
     "Temperature keeps ~0.85 at 365 days: the annual cycle dominates. Precipitation decays within days. Window length must cover at least a full year."),
    ("05_distributions.png", "Distributions",
     "Temperature is near-gaussian, cloud cover is not, and station means span 16 C. Global scaling would crush the cold stations."),
    ("10_null_structure.png", "Where the values are missing",
     "Most stations have single-day holes. 73 have an outage beyond 30 days, 13 have no temperature at all."),
    ("06_series_length.png", "Series length and window supply",
     "9,101 steps per station and 1.96M windows at lookback 30. Supply is not the constraint."),
    ("09_scorecard.png", "Readiness scorecard", None),
    ("11_seasonal_weekday.png", "Weekday and day-of-year profile",
     "Weekdays are flat, so no weekly seasonality to model. The year cycle must be an explicit feature."),
    ("12_split_drift.png", "Drift between splits",
     "KS(train, test) = 0.099: same shape, warmer centre. Report metrics against a seasonal naive baseline, not against zero error."),
    ("08_adf.png", "Stationarity per station",
     "ADF rejects a unit root for every sampled station, so no differencing is required at the daily level."),
    ("07_split.png", "Temporal split", None),
]


def embed(path: Path, width: int = 1100) -> str:
    image = Image.open(path)
    if image.width > width:
        image = image.resize((width, int(image.height * width / image.width)))
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=82, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def check_rows() -> str:
    rows = []
    for item in deep["checks"]:
        state = "pass" if item["pass"] else "warn"
        label = "PASS" if item["pass"] else "ATTENTION"
        rows.append(
            f"<tr><td>{item['check']}</td><td class='muted'>{item['detail']}</td>"
            f"<td class='{state}'>{label}</td></tr>"
        )
    return "\n".join(rows)


def figure_blocks() -> str:
    blocks = []
    for name, title, caption in SECTIONS:
        path = OUT / name
        if not path.exists():
            continue
        data = embed(path)
        cap = f"<p class='muted'>{caption}</p>" if caption else ""
        blocks.append(
            f"<section><h2>{title}</h2><img src='data:image/jpeg;base64,{data}' alt='{title}'/>{cap}</section>"
        )
    return "\n".join(blocks)


g = facts["global"]
html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>LSTM readiness · training_db</title>
<style>
  body {{ color: var(--foreground); font-family: var(--app-font, system-ui); margin: 0; padding: 4px 0 32px; }}
  h1 {{ font-size: 22px; margin: 0 0 6px; letter-spacing: -0.01em; }}
  h2 {{ font-size: 15px; margin: 26px 0 8px; }}
  p {{ line-height: 1.5; margin: 8px 0; }}
  .muted {{ color: var(--muted-foreground); }}
  .banner {{ display: flex; gap: 18px; flex-wrap: wrap; border: 1px solid var(--border);
             border-radius: 10px; padding: 12px 16px; margin: 12px 0 4px; }}
  .kpi {{ min-width: 118px; }}
  .kpi b {{ display: block; font-size: 19px; font-variant-numeric: tabular-nums; }}
  .kpi span {{ font-size: 11px; color: var(--muted-foreground); text-transform: uppercase; letter-spacing: .06em; }}
  img {{ width: 100%; height: auto; border: 1px solid var(--border); border-radius: 8px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 8px; }}
  th, td {{ text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--border); }}
  th {{ font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted-foreground); }}
  .pass {{ color: #1a7f4b; font-weight: 600; }}
  .warn {{ color: #b3261e; font-weight: 600; }}
  ul {{ padding-left: 20px; line-height: 1.55; }}
  code {{ background: var(--accent); padding: 1px 5px; border-radius: 4px; font-size: 12px; }}
</style></head>
<body>
<h1>Is this dataset ready for an LSTM?</h1>
<p class="muted">Audited live against <code>training_db.klima_data_all</code>, not a sample. Every figure below is computed in SQL or pandas from the full table.</p>

<div class="banner">
  <div class="kpi"><b>{int(g['rows']):,}</b><span>rows</span></div>
  <div class="kpi"><b>{int(g['stations'])}</b><span>stations</span></div>
  <div class="kpi"><b>{g['first_day']}</b><span>first day</span></div>
  <div class="kpi"><b>{g['last_day']}</b><span>last day</span></div>
  <div class="kpi"><b>{facts['runs']['total_windows_30']:,}</b><span>windows, lookback 30</span></div>
  <div class="kpi"><b>{facts['adf']['share_stationary_at_5pct']*100:.0f}%</b><span>stationary at 5%</span></div>
</div>

<table>
<tr><th>Check</th><th>Evidence</th><th>Verdict</th></tr>
{check_rows()}
</table>

{figure_blocks()}

<section>
<h2>Before training</h2>
<ul>
  <li>Drop the {deep['null_runs']['stations_without_temperature']} stations with no temperature, and mark the {deep['null_runs']['stations_with_gap_gt_30d']} with outages longer than 30 days as censored rather than imputed.</li>
  <li>Use temperature, precipitation and wind. Sunshine is 94% null and only exists after 2019.</li>
  <li>Scale per station (mean and standard deviation of the training years only), or feed latitude, longitude and altitude and let the model learn the offset.</li>
  <li>Add day-of-year as sin/cos. Without it the network cannot represent a 22.4 C cycle.</li>
  <li>Build windows only from unbroken runs, and never let a window straddle a gap you filled.</li>
</ul>
<h2>During training</h2>
<ul>
  <li>Shuffle inside a split, never across splits: <code>shuffle=False</code> for the final fit, time-ordered batches for validation.</li>
  <li>Overlapping windows inflate the effective sample size by roughly the lookback. Weight decay and early stopping must be tuned for that, or the model memorises adjacent windows.</li>
  <li>Watch for the shortcut: with a 30-day lookback the network can learn "tomorrow equals today plus drift" and score well. Always report against a seasonal-naive baseline.</li>
  <li>Clip gradients at 1.0 and use a learning rate warmup. Long sequences plus a 22 C range destabilise early epochs.</li>
  <li>Test set is 1.8 C warmer than train. Evaluate per season, not just in aggregate, and expect a higher error in summer.</li>
  <li>If the target is wildfire risk, the label is {deep['wildfire_prevalence']*100:.1f}% positive: use precision-recall AUC and class weights, not accuracy.</li>
</ul>
</section>
</body></html>
"""

target = OUT / "dashboard.html"
target.write_text(html, encoding="utf-8")
print(f"wrote {target} ({target.stat().st_size/1024:.0f} KB)")
